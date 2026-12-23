"""Telemetry Collector, Validator, and Normalizer Services."""

from datetime import datetime, timezone
from typing import Dict, Optional, Tuple, Any
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.telemetry import DeadLetterTelemetry, TelemetryEvent, TelemetrySource
from app.repositories.telemetry import (
    DeadLetterRepository,
    TelemetryEventRepository,
    TelemetrySourceRepository,
)
from app.repositories.project_management import ServiceRepository, BusinessFlowRepository
from app.schemas.telemetry import TelemetryIngestRequest, TelemetryIngestResponse


class TelemetryValidatorService:
    """Hygiene Gatekeeper enforcing validation rules prior to telemetry normalization."""

    def __init__(self, db: Session):
        self.db = db
        self.event_repo = TelemetryEventRepository(db)

    def validate(
        self, req: TelemetryIngestRequest, org_id: UUID
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """Validate request payload.

        Returns (is_valid, validation_rule_code, rejection_reason).
        """
        # 1. Malformed Payload Check
        if not req.source_id:
            return (
                False,
                "MALFORMED_PAYLOAD",
                "Payload missing mandatory 'source_id' reference.",
            )

        # 2. Unsupported Telemetry Type Check
        valid_types = {"METRIC", "TRACE", "LOG", "SYNTHETIC"}
        if not req.event_type or req.event_type.upper() not in valid_types:
            return (
                False,
                "UNSUPPORTED_TELEMETRY_TYPE",
                f"Unsupported event_type '{req.event_type}'. Must be one of METRIC, TRACE, LOG, SYNTHETIC.",
            )

        # 3. Invalid Timestamp Check (Future > 30s or Older than 1h)
        ts = req.timestamp or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)

        now = datetime.now(timezone.utc)
        time_diff = (now - ts).total_seconds()

        if time_diff < -30:
            return (
                False,
                "INVALID_TIMESTAMP",
                f"Timestamp '{ts.isoformat()}' is set in the future (>30s ahead of server time).",
            )
        if time_diff > 3600:
            return (
                False,
                "INVALID_TIMESTAMP",
                f"Timestamp '{ts.isoformat()}' is older than max 1-hour retention window.",
            )

        # 4. Negative Latency / Metrics Check
        if req.latency_ms is not None and req.latency_ms < 0:
            return (
                False,
                "NEGATIVE_LATENCY",
                f"Invalid negative latency_ms value ({req.latency_ms}). Latency must be >= 0.",
            )
        if req.error_count is not None and req.error_count < 0:
            return (
                False,
                "NEGATIVE_LATENCY",
                f"Invalid negative error_count ({req.error_count}). Count must be >= 0.",
            )
        if req.request_count is not None and req.request_count < 0:
            return (
                False,
                "NEGATIVE_LATENCY",
                f"Invalid negative request_count ({req.request_count}). Count must be >= 0.",
            )

        # 5. Duplicate Event Detection Check
        if self.event_repo.check_duplicate(
            organization_id=org_id,
            trace_id=req.trace_id,
            span_id=req.span_id,
            service_id=req.service_id,
            metric_name=req.metric_name,
            timestamp=ts,
        ):
            return (
                False,
                "DUPLICATE_EVENT",
                f"Duplicate event signature detected (trace_id='{req.trace_id}', span_id='{req.span_id}').",
            )

        # 6. Service ID & Existence Check
        if not req.service_id:
            return (
                False,
                "MISSING_SERVICE_ID",
                "Telemetry event missing mandatory 'service_id' mapping.",
            )

        service_repo = ServiceRepository(self.db)
        svc = service_repo.get_by_id(req.service_id)
        if not svc:
            return (
                False,
                "UNKNOWN_SERVICE",
                f"Service '{req.service_id}' not found in database.",
            )

        # Service Ownership Check (RG-TEN-002)
        service_org_id = service_repo.get_organization_id_for_service(req.service_id)
        if service_org_id is None or str(service_org_id) != str(org_id):
            return (
                False,
                "TENANT_OWNERSHIP_MISMATCH",
                f"Service '{req.service_id}' does not belong to organization '{org_id}'.",
            )

        # 7. Business Flow ID Resolution & Validation
        flow_repo = BusinessFlowRepository(self.db)
        if req.business_flow_id:
            flow = flow_repo.get_by_id(req.business_flow_id)
            if not flow:
                return (
                    False,
                    "INVALID_BUSINESS_FLOW",
                    f"Business flow '{req.business_flow_id}' not found in database.",
                )
            flow_org_id = flow_repo.get_organization_id_for_business_flow(req.business_flow_id)
            if flow_org_id is None or str(flow_org_id) != str(org_id):
                return (
                    False,
                    "TENANT_OWNERSHIP_MISMATCH",
                    f"Business flow '{req.business_flow_id}' does not belong to organization '{org_id}'.",
                )
            if flow.environment_id != svc.environment_id:
                return (
                    False,
                    "CROSS_ENVIRONMENT_BUSINESS_FLOW",
                    f"Business flow '{req.business_flow_id}' belongs to environment '{flow.environment_id}', not service environment '{svc.environment_id}'.",
                )
        else:
            if svc and svc.environment_id:
                flows = flow_repo.list_by_environment(svc.environment_id)
                if flows:
                    req.business_flow_id = flows[0].id

            if not req.business_flow_id:
                return (
                    False,
                    "MISSING_BUSINESS_FLOW_ID",
                    "Telemetry event missing mandatory 'business_flow_id' mapping.",
                )

        return (True, None, None)


class TelemetryNormalizerService:
    """Standardizes validated telemetry events into canonical storage entities."""

    def __init__(self, db: Session):
        self.db = db
        self.event_repo = TelemetryEventRepository(db)

    def normalize_and_store(
        self, req: TelemetryIngestRequest, org_id: UUID
    ) -> TelemetryEvent:
        ts = req.timestamp or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)

        event = TelemetryEvent(
            organization_id=org_id,
            source_id=req.source_id,
            service_id=req.service_id,
            business_flow_id=req.business_flow_id,
            event_type=req.event_type.upper(),
            metric_name=req.metric_name,
            metric_value=req.metric_value,
            unit=req.unit or "ms",
            latency_ms=req.latency_ms,
            error_count=req.error_count or (1 if req.status_code and req.status_code >= 400 else 0),
            request_count=req.request_count or 1,
            status_code=req.status_code or 200,
            trace_id=req.trace_id,
            span_id=req.span_id,
            payload_json=req.payload_json or {},
            timestamp=ts,
        )
        return self.event_repo.create(event)


class TelemetryCollectorService:
    """Inbound Edge Collector orchestrating Validation, DLQ Routing, and Normalization."""

    def __init__(self, db: Session):
        self.db = db
        self.source_repo = TelemetrySourceRepository(db)
        self.dlq_repo = DeadLetterRepository(db)
        self.validator = TelemetryValidatorService(db)
        self.normalizer = TelemetryNormalizerService(db)

    async def ingest(
        self,
        req: TelemetryIngestRequest,
        organization_id: UUID,
        request_id: Optional[str] = None,
    ) -> TelemetryIngestResponse:
        # Verify TelemetrySource exists
        source = self.source_repo.get_by_id(req.source_id)
        if not source:
            # Route to DLQ
            dlq_record = DeadLetterTelemetry(
                organization_id=organization_id,
                source_id=req.source_id,
                raw_payload_json=req.model_dump(mode="json"),
                rejection_reason=f"Invalid or non-existent telemetry source_id '{req.source_id}'.",
                validation_rule_code="MALFORMED_PAYLOAD",
            )
            created_dlq = self.dlq_repo.create(dlq_record)
            return TelemetryIngestResponse(
                status="REJECTED_DLQ",
                dead_letter_id=created_dlq.id,
                message="Telemetry rejected: Telemetry source not found. Routed to Dead Letter Queue.",
                validation_rule_code="MALFORMED_PAYLOAD",
            )

        if not source.is_active:
            dlq_record = DeadLetterTelemetry(
                organization_id=organization_id,
                source_id=req.source_id,
                raw_payload_json=req.model_dump(mode="json"),
                rejection_reason=f"Telemetry source '{source.name}' is disabled.",
                validation_rule_code="MALFORMED_PAYLOAD",
            )
            created_dlq = self.dlq_repo.create(dlq_record)
            return TelemetryIngestResponse(
                status="REJECTED_DLQ",
                dead_letter_id=created_dlq.id,
                message="Telemetry rejected: Telemetry source is inactive.",
                validation_rule_code="MALFORMED_PAYLOAD",
            )

        # Telemetry Source Ownership Check (RG-TEN-002)
        if str(source.organization_id) != str(organization_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Telemetry source '{req.source_id}' does not belong to organization '{organization_id}'.",
            )

        # Validate Ingest Payload
        is_valid, rule_code, reason = self.validator.validate(req, organization_id)
        if not is_valid:
            if rule_code == "TENANT_OWNERSHIP_MISMATCH":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=reason or "Tenant ownership validation failure.",
                )
            if rule_code in ("INVALID_BUSINESS_FLOW", "CROSS_ENVIRONMENT_BUSINESS_FLOW"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=reason or "Business flow validation failure.",
                )

            dlq_record = DeadLetterTelemetry(
                organization_id=organization_id,
                source_id=req.source_id,
                raw_payload_json=req.model_dump(mode="json"),
                rejection_reason=reason or "Validation rule failure.",
                validation_rule_code=rule_code or "UNKNOWN",
            )
            created_dlq = self.dlq_repo.create(dlq_record)
            return TelemetryIngestResponse(
                status="REJECTED_DLQ",
                dead_letter_id=created_dlq.id,
                message=f"Telemetry rejected: {reason}",
                validation_rule_code=rule_code,
            )

        # Normalize and Persist Event
        event = self.normalizer.normalize_and_store(req, organization_id)
        event_id = event.id

        # Sprint F5.13 Simulated Advisory Guardrail Evaluator
        try:
            from app.services.guardrail_service import GuardrailService
            GuardrailService.evaluate_telemetry_event_advisory(
                db=self.db,
                organization_id=organization_id,
                telemetry_event=event,
            )
        except Exception:
            pass

        # Sprint F5.11 Asynchronous Task Enqueue
        import logging
        from app.models.telemetry_job import TelemetryJobRecord
        from app.services.task_queue import (
            QueueUnavailableException,
            get_task_queue_service,
        )
        from app.core.config import settings
        from app.workers.telemetry_worker import process_telemetry_closed_loop

        logger = logging.getLogger(__name__)

        job_rec = TelemetryJobRecord(
            event_id=event_id,
            organization_id=organization_id,
            status="QUEUED",
            stage="HEALTH_CHECK",
        )
        self.db.add(job_rec)
        self.db.commit()

        queue_svc = get_task_queue_service()
        is_async_enabled = getattr(settings, "ENABLE_ASYNC_WORKERS", False)

        if is_async_enabled:
            try:
                queued = await queue_svc.enqueue_telemetry_job(
                    event_id,
                    organization_id,
                    req.latency_ms,
                    req.status_code,
                    req.error_count,
                    trace_id=req.trace_id,
                    request_id=request_id,
                )
                if not queued:
                    raise QueueUnavailableException(
                        "Telemetry queue did not confirm job acceptance."
                    )
            except QueueUnavailableException:
                # Roll back / remove unaccepted event & job so subsequent retries with the same
                # trace_id/span_id are never falsely rejected as DUPLICATE_EVENT -> DLQ.
                try:
                    self.db.rollback()
                    unaccepted_job = (
                        self.db.query(TelemetryJobRecord)
                        .filter(TelemetryJobRecord.id == job_rec.id)
                        .first()
                    )
                    if unaccepted_job is not None:
                        self.db.delete(unaccepted_job)
                    unaccepted_event = (
                        self.db.query(TelemetryEvent)
                        .filter(TelemetryEvent.id == event_id)
                        .first()
                    )
                    if unaccepted_event is not None:
                        self.db.delete(unaccepted_event)
                    self.db.commit()
                except Exception as cleanup_err:
                    self.db.rollback()
                    logger.error(
                        "Failed to clean up unaccepted telemetry event_id=%s after queue failure: %s",
                        event_id,
                        type(cleanup_err).__name__,
                    )
                raise
        else:
            # Local Dev / Test Fallback: execute worker synchronously and fail explicitly on error
            try:
                processed_ok = await process_telemetry_closed_loop(
                    {},
                    str(event_id),
                    str(organization_id),
                    req.latency_ms,
                    req.status_code,
                    req.error_count,
                    db=self.db,
                )
            except Exception as sync_err:
                try:
                    self.db.rollback()
                except Exception:
                    pass
                logger.error(
                    "Synchronous fallback telemetry processing raised exception for event_id=%s trace_id=%s: %s",
                    event_id,
                    req.trace_id,
                    type(sync_err).__name__,
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Telemetry processing failed during synchronous execution.",
                ) from sync_err

            if not processed_ok:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Telemetry processing failed during synchronous execution.",
                )

        return TelemetryIngestResponse(
            status="ACCEPTED",
            event_id=event_id,
            message="Telemetry event successfully validated, normalized, and queued for closed-loop processing.",
            trace_id=req.trace_id,
            request_id=request_id,
        )
