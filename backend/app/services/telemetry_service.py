"""Telemetry Collector, Validator, and Normalizer Services."""

from datetime import datetime, timezone
from typing import Dict, Optional, Tuple, Any
from uuid import UUID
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

        # 7. Business Flow ID Resolution
        if not req.business_flow_id:
            if svc and svc.environment_id:
                flow_repo = BusinessFlowRepository(self.db)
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

    def ingest(
        self, req: TelemetryIngestRequest, organization_id: UUID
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

        # Validate Ingest Payload
        is_valid, rule_code, reason = self.validator.validate(req, organization_id)
        if not is_valid:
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
        return TelemetryIngestResponse(
            status="ACCEPTED",
            event_id=event.id,
            message="Telemetry event successfully validated, normalized, and ingested.",
        )
