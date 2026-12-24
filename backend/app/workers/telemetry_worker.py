"""ARQ Worker entry point executing asynchronous closed-loop telemetry automation with stage checkpointing."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import uuid
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.governance import GovernanceApprovalRequest
from app.models.incident import IncidentRecord
from app.models.telemetry import TelemetryEvent
from app.models.telemetry_job import TelemetryJobRecord
from app.repositories.project_management import BusinessFlowRepository, ServiceRepository
from app.repositories.telemetry import TelemetryEventRepository, TelemetrySourceRepository
from app.schemas.ai import LLMProviderType
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.services.ai_reasoning_engine import AIReasoningEngineService
from app.services.audit_chain import AuditChainService
from app.services.business_flow_mapper import BusinessFlowMapperService
from app.services.business_risk_engine import BusinessRiskEngineService
from app.services.context_builder import ContextBuilderService
from app.services.distributed_event_broker import get_distributed_broker
from app.services.impact_analyzer import ImpactAnalyzerService
from app.services.incident_generator import IncidentGeneratorService
from app.services.remediation_planner import RemediationPlannerService
from app.services.remediation_reconciliation import get_remediation_reconciliation_service
from app.services.service_health_engine import ServiceHealthEngineService

logger = logging.getLogger(__name__)


def is_incident_dedup_conflict(ie: IntegrityError) -> bool:
    """Return True ONLY if the IntegrityError was caused by uq_active_incident_per_service.

    Re-raises unrelated integrity errors (foreign keys, NOT NULL violations, check constraints,
    primary key collisions, or unrelated unique constraints).
    """
    orig = getattr(ie, "orig", None)
    if orig is not None:
        # 1. PostgreSQL (psycopg2) check via dialect metadata
        diag = getattr(orig, "diag", None)
        pgcode = getattr(orig, "pgcode", None)
        if pgcode is not None:
            # PostgreSQL code 23505 is UNIQUE_VIOLATION
            if pgcode == "23505" and diag is not None:
                constraint = getattr(diag, "constraint_name", None)
                if constraint == "uq_active_incident_per_service":
                    return True
            return False

        # 2. SQLite (sqlite3) compatibility fallback for test harness
        sqlite_name = getattr(orig, "sqlite_errorname", "")
        err_msg = str(orig)
        if sqlite_name in ("SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT"):
            if (
                "incidents.organization_id, incidents.service_id" in err_msg
                or "uq_active_incident_per_service" in str(ie)
            ):
                return True
            return False

    err_str = str(ie).lower()
    return "uq_active_incident_per_service" in err_str


def is_governance_pk_conflict(ie: IntegrityError) -> bool:
    """Return True ONLY if the IntegrityError was caused by governance_approval_requests primary key conflict."""
    orig = getattr(ie, "orig", None)
    if orig is not None:
        # 1. PostgreSQL (psycopg2) check via dialect metadata
        diag = getattr(orig, "diag", None)
        pgcode = getattr(orig, "pgcode", None)
        if pgcode is not None:
            if pgcode == "23505" and diag is not None:
                constraint = getattr(diag, "constraint_name", None)
                if constraint == "governance_approval_requests_pkey":
                    return True
            return False

        # 2. SQLite (sqlite3) compatibility fallback for test harness
        sqlite_name = getattr(orig, "sqlite_errorname", "")
        err_msg = str(orig)
        if sqlite_name in ("SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT"):
            if "governance_approval_requests.id" in err_msg or "primary key" in err_msg.lower():
                return True
            return False

    err_str = str(ie).lower()
    return "governance_approval_requests_pkey" in err_str or "governance_approval_requests.id" in err_str


async def _run_post_telemetry_verification_hook(
    db: Session,
    event: Optional[TelemetryEvent],
    organization_id: UUID,
) -> None:
    """Trigger verification for active VERIFYING executions strictly after telemetry job commit."""
    if event is None:
        return
    try:
        reconciler = get_remediation_reconciliation_service()
        await reconciler.reconcile_for_telemetry_event(
            db=db,
            event=event,
            organization_id=organization_id,
        )
    except Exception as exc:
        logger.warning(
            "Post-telemetry remediation verification hook failed for event_id=%s org_id=%s (%s)",
            getattr(event, "id", None),
            organization_id,
            type(exc).__name__,
        )
        try:
            db.rollback()
        except Exception:
            pass


async def _start_heartbeat_loop(job_id: UUID, db_factory, interval_sec: int = 30):
    """Background task updating TelemetryJobRecord.last_heartbeat every 30s while PROCESSING."""
    try:
        while True:
            await asyncio.sleep(interval_sec)
            try:
                hb_db: Session = db_factory()
                try:
                    j = hb_db.query(TelemetryJobRecord).filter(TelemetryJobRecord.id == job_id).first()
                    if j and j.status == "PROCESSING":
                        j.last_heartbeat = datetime.now(timezone.utc)
                        j.updated_at = datetime.now(timezone.utc)
                        hb_db.commit()
                finally:
                    hb_db.close()
            except Exception as ex:
                logger.debug(f"Heartbeat update error for job {job_id}: {str(ex)}")
    except asyncio.CancelledError:
        pass


async def process_telemetry_closed_loop(
    ctx: Dict[str, Any],
    event_id_str: str,
    org_id_str: str,
    latency_ms: Optional[float] = None,
    status_code: Optional[int] = None,
    error_count: Optional[int] = None,
    db: Optional[Session] = None,
) -> bool:
    """Execute background closed-loop pipeline with stage checkpointing and 4-layer idempotency."""
    provided_db = db or (ctx.get("db") if isinstance(ctx, dict) else None)
    db_session: Session = provided_db if provided_db is not None else SessionLocal()
    should_close = provided_db is None
    db = db_session
    heartbeat_task = None
    try:
        try:
            event_uuid = UUID(str(event_id_str))
            org_uuid = UUID(str(org_id_str))
        except (ValueError, TypeError, AttributeError) as id_err:
            logger.warning(
                f"Worker received invalid event_id '{event_id_str}' or org_id '{org_id_str}': {id_err}"
            )
            return False

        # 1. Fetch Job Record & Verify Job Organization
        job = db.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_uuid).first()
        if job and job.organization_id != org_uuid:
            logger.warning(
                f"TENANT_OWNERSHIP_MISMATCH: Job '{job.id}' organization '{job.organization_id}' "
                f"does not match requested organization '{org_uuid}'."
            )
            db.rollback()
            job = db.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_uuid).first()
            if job:
                job.status = "FAILED"
                job.last_error = (
                    f"TENANT_OWNERSHIP_MISMATCH: Job organization '{job.organization_id}' "
                    f"does not match requested organization '{org_uuid}'."
                )
                job.completed_at = datetime.now(timezone.utc)
                job.last_heartbeat = datetime.now(timezone.utc)
                db.commit()
            try:
                AuditChainService.create_audit_entry(
                    db=db,
                    organization_id=org_uuid,
                    event_type="TENANT_VALIDATION_FAILED",
                    description="Worker rejected telemetry job: Job organization mismatch.",
                    actor="SYSTEM_WORKER",
                )
            except Exception:
                pass
            return False

        if job and job.status == "COMPLETED":
            logger.info(
                "TelemetryJobRecord '%s' for event '%s' already COMPLETED; skipping duplicate processing.",
                job.id,
                event_uuid,
            )
            return True

        if not job:
            job = TelemetryJobRecord(
                event_id=event_uuid,
                organization_id=org_uuid,
                status="PROCESSING",
                stage="HEALTH_CHECK",
                started_at=datetime.now(timezone.utc),
                last_heartbeat=datetime.now(timezone.utc),
            )
            db.add(job)
            db.commit()
            db.refresh(job)
        else:
            job.status = "PROCESSING"
            job.started_at = datetime.now(timezone.utc)
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

        # Start independent background heartbeat loop
        heartbeat_task = asyncio.create_task(_start_heartbeat_loop(job.id, SessionLocal, interval_sec=30))

        def _reject_job_tenant_mismatch(reason: str, audit_desc: str) -> bool:
            logger.warning(reason)
            db.rollback()
            current_job = db.query(TelemetryJobRecord).filter(TelemetryJobRecord.id == job.id).first()
            if current_job:
                current_job.status = "FAILED"
                current_job.last_error = reason
                current_job.completed_at = datetime.now(timezone.utc)
                current_job.last_heartbeat = datetime.now(timezone.utc)
                db.commit()
            try:
                AuditChainService.create_audit_entry(
                    db=db,
                    organization_id=org_uuid,
                    event_type="TENANT_VALIDATION_FAILED",
                    description=audit_desc,
                    actor="SYSTEM_WORKER",
                )
            except Exception as e:
                logger.error(f"Audit log creation error: {e}", exc_info=True)
            return False

        # 2. Worker-side Tenant Ownership Validation
        # 2a. Retrieve event strictly scoped to event_uuid AND org_uuid
        event_repo = TelemetryEventRepository(db)
        event = event_repo.get_by_id_and_org(event_uuid, org_uuid)
        if not event:
            persisted = db.query(TelemetryEvent).filter(TelemetryEvent.id == event_uuid).first()
            if persisted:
                reason = (
                    f"TENANT_OWNERSHIP_MISMATCH: TelemetryEvent '{event_uuid}' belongs to organization "
                    f"'{persisted.organization_id}', not '{org_uuid}'."
                )
                audit_desc = "Worker rejected telemetry job: Event belongs to another organization."
            else:
                reason = f"TENANT_OWNERSHIP_MISMATCH: TelemetryEvent '{event_uuid}' not found in organization '{org_uuid}'."
                audit_desc = "Worker rejected telemetry job: Event not found in organization."
            return _reject_job_tenant_mismatch(reason, audit_desc)

        # 2b. Canonical Service Ownership Validation: Service -> Environment -> Project -> Organization
        if not event.service_id:
            reason = f"TENANT_OWNERSHIP_MISMATCH: TelemetryEvent '{event_uuid}' has no associated service_id."
            audit_desc = "Worker rejected telemetry job: TelemetryEvent has no associated service_id."
            return _reject_job_tenant_mismatch(reason, audit_desc)

        service_repo = ServiceRepository(db)
        svc = service_repo.get_by_id(event.service_id)
        if not svc:
            reason = f"TENANT_OWNERSHIP_MISMATCH: Service '{event.service_id}' referenced by TelemetryEvent '{event_uuid}' not found."
            audit_desc = "Worker rejected telemetry job: Referenced service not found."
            return _reject_job_tenant_mismatch(reason, audit_desc)

        svc_org_id = service_repo.get_organization_id_for_service(event.service_id)
        if svc_org_id is None or svc_org_id != org_uuid:
            reason = (
                f"TENANT_OWNERSHIP_MISMATCH: Service '{event.service_id}' belongs to organization "
                f"'{svc_org_id}', but job organization is '{org_uuid}'."
            )
            audit_desc = "Worker rejected telemetry job: Service does not belong to target organization."
            return _reject_job_tenant_mismatch(reason, audit_desc)

        # 2c. Source Ownership Validation
        if event.source_id:
            source_repo = TelemetrySourceRepository(db)
            source = source_repo.get_by_id(event.source_id)
            if not source or source.organization_id != org_uuid:
                reason = (
                    f"TENANT_OWNERSHIP_MISMATCH: TelemetrySource '{event.source_id}' "
                    f"does not belong to organization '{org_uuid}'."
                )
                audit_desc = "Worker rejected telemetry job: TelemetrySource does not belong to target organization."
                return _reject_job_tenant_mismatch(reason, audit_desc)

        # 2d. Business Flow Ownership and Environment Validation
        if event.business_flow_id:
            flow_repo = BusinessFlowRepository(db)
            flow = flow_repo.get_by_id(event.business_flow_id)
            if not flow:
                reason = f"TENANT_OWNERSHIP_MISMATCH: BusinessFlow '{event.business_flow_id}' not found."
                audit_desc = "Worker rejected telemetry job: BusinessFlow not found."
                return _reject_job_tenant_mismatch(reason, audit_desc)

            flow_org_id = flow_repo.get_organization_id_for_business_flow(event.business_flow_id)
            if flow_org_id is None or flow_org_id != org_uuid:
                reason = (
                    f"TENANT_OWNERSHIP_MISMATCH: BusinessFlow '{event.business_flow_id}' belongs to organization "
                    f"'{flow_org_id}', but job organization is '{org_uuid}'."
                )
                audit_desc = "Worker rejected telemetry job: BusinessFlow does not belong to target organization."
                return _reject_job_tenant_mismatch(reason, audit_desc)

            if flow.environment_id != svc.environment_id:
                reason = (
                    f"CROSS_ENVIRONMENT_BUSINESS_FLOW: BusinessFlow '{flow.id}' environment "
                    f"'{flow.environment_id}' does not match Service '{svc.id}' environment '{svc.environment_id}'."
                )
                audit_desc = "Worker rejected telemetry job: BusinessFlow environment does not match Service environment."
                return _reject_job_tenant_mismatch(reason, audit_desc)

        incident_ctx = None

        # 2. Stage 1: Service Health Evaluation & Incident Generation
        if not job.incident_id:
            job.stage = "HEALTH_CHECK"
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            mapper_svc = BusinessFlowMapperService()
            flow_ctx = mapper_svc.map_event(db, event)

            health_svc = ServiceHealthEngineService(db)
            health_ctx = health_svc.evaluate_service_health(
                flow_context=flow_ctx,
                latency_ms=latency_ms or event.latency_ms,
                status_code=status_code or event.status_code,
                is_error=(event.status_code and event.status_code >= 400) or (event.error_count and event.error_count > 0),
            )

            status_val = (
                health_ctx.health_status.value
                if hasattr(health_ctx.health_status, "value")
                else str(health_ctx.health_status).replace("ServiceHealthStatus.", "")
            )

            if health_ctx.health_score < 80.0 or status_val in ["DEGRADED", "CRITICAL"]:
                job.stage = "INCIDENT_GEN"
                job.last_heartbeat = datetime.now(timezone.utc)
                db.commit()

                impact_svc = ImpactAnalyzerService()
                impact_ctx, _ = impact_svc.analyze_impact(db, flow_ctx, health_ctx)

                risk_svc = BusinessRiskEngineService()
                risk_ctx, _ = risk_svc.evaluate_business_risk(db, flow_ctx, health_ctx, impact_ctx)

                gen_svc = IncidentGeneratorService()
                created, reason, dedupe, incident_ctx = gen_svc.generate_incident(
                    db=db,
                    flow_context=flow_ctx,
                    health_context=health_ctx,
                    impact_context=impact_ctx,
                    risk_context=risk_ctx,
                )

                # Dynamically derive error rate and latency measurements from sliding window
                has_measured_error_rate = health_ctx is not None and health_ctx.error_rate_pct is not None
                if has_measured_error_rate:
                    persisted_error_rate = float(health_ctx.error_rate_pct)
                    persisted_provenance = "MEASURED_SLIDING_WINDOW"
                else:
                    is_error_event = ((event.status_code and event.status_code >= 400) or (event.error_count and event.error_count > 0))
                    persisted_error_rate = 100.0 if is_error_event else 0.0
                    persisted_provenance = "FALLBACK_SINGLE_EVENT"

                persisted_latency = (
                    float(health_ctx.latency_p95_ms)
                    if (health_ctx and health_ctx.latency_p95_ms is not None and health_ctx.latency_p95_ms > 0)
                    else float(latency_ms or event.latency_ms or 0.0)
                )

                if created and incident_ctx:
                    if dedupe == "REOPENED_EXISTING_INCIDENT":
                        reopen_inc = (
                            db.query(IncidentRecord)
                            .filter(
                                IncidentRecord.organization_id == flow_ctx.organization_id,
                                IncidentRecord.service_id == flow_ctx.service_id,
                                IncidentRecord.status == "RESOLVED",
                            )
                            .order_by(IncidentRecord.created_at.desc())
                            .first()
                        )
                        if reopen_inc:
                            reopen_inc.status = "INVESTIGATING"
                            reopen_inc.error_rate = persisted_error_rate
                            reopen_inc.error_rate_provenance = persisted_provenance
                            reopen_inc.p99_latency_ms = persisted_latency
                            reopen_inc.dedup_enforced = True
                            job.incident_id = reopen_inc.id
                            job.last_heartbeat = datetime.now(timezone.utc)
                            try:
                                db.commit()
                            except IntegrityError as ie:
                                db.rollback()
                                if not is_incident_dedup_conflict(ie):
                                    raise ie
                                winning_inc = (
                                    db.query(IncidentRecord)
                                    .filter(
                                        IncidentRecord.organization_id == flow_ctx.organization_id,
                                        IncidentRecord.service_id == flow_ctx.service_id,
                                        IncidentRecord.status.in_(["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]),
                                    )
                                    .order_by(IncidentRecord.created_at.desc(), IncidentRecord.id.desc())
                                    .first()
                                )
                                if winning_inc:
                                    logger.info(
                                        f"Conflict reopening incident on {flow_ctx.organization_id}/{flow_ctx.service_id}. "
                                        f"Associating job {job.id} with winning active incident {winning_inc.id}."
                                    )
                                    job.incident_id = winning_inc.id
                                    job.last_heartbeat = datetime.now(timezone.utc)
                                    db.commit()
                                else:
                                    raise ie
                    else:
                        # High entropy incident ID format (16 hex chars = 64 bits of entropy)
                        date_str = datetime.now(timezone.utc).strftime('%Y%m%d')
                        inc_id_str = f"INC-{date_str}-{uuid.uuid4().hex[:16].upper()}"
                        target_org_id = org_uuid
                        db_inc = IncidentRecord(
                            id=inc_id_str,
                            organization_id=target_org_id,
                            service_id=flow_ctx.service_id,
                            title=incident_ctx.incident_title,
                            service_name=flow_ctx.service_name,
                            severity=str(incident_ctx.incident_severity),
                            status="OPEN",
                            p99_latency_ms=persisted_latency,
                            error_rate=persisted_error_rate,
                            error_rate_provenance=persisted_provenance,
                            dedup_enforced=True,
                        )
                        db.add(db_inc)
                        job.incident_id = inc_id_str
                        job.last_heartbeat = datetime.now(timezone.utc)
                        try:
                            db.commit()
                        except IntegrityError as ie:
                            db.rollback()
                            if not is_incident_dedup_conflict(ie):
                                raise ie
                            winning_inc = (
                                db.query(IncidentRecord)
                                .filter(
                                    IncidentRecord.organization_id == target_org_id,
                                    IncidentRecord.service_id == flow_ctx.service_id,
                                    IncidentRecord.status.in_(["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]),
                                )
                                .order_by(IncidentRecord.created_at.desc(), IncidentRecord.id.desc())
                                .first()
                            )
                            if winning_inc:
                                logger.info(
                                    f"Concurrent incident creation conflict detected on {target_org_id}/{flow_ctx.service_id}. "
                                    f"Losing transaction rolled back; associating job {job.id} with winning incident {winning_inc.id}."
                                )
                                job.incident_id = winning_inc.id
                                job.last_heartbeat = datetime.now(timezone.utc)
                                db.commit()
                            else:
                                raise ie

                        if job.incident_id == inc_id_str:
                            broker = get_distributed_broker()
                            await broker.publish_event(
                                RootGuardEventEnvelope(
                                    eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                                    entityType="INCIDENT",
                                    entityId=inc_id_str,
                                    organizationId=str(org_uuid),
                                    payload={"incident_id": inc_id_str, "status": "OPEN"},
                                )
                            )
                elif dedupe == "SUPPRESSED_ACTIVE_INCIDENT_EXISTS":
                    # Associate job with the active incident to correlate telemetry/evidence
                    active_inc = (
                        db.query(IncidentRecord)
                        .filter(
                            IncidentRecord.organization_id == flow_ctx.organization_id,
                            IncidentRecord.service_id == flow_ctx.service_id,
                            IncidentRecord.status.in_(["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]),
                        )
                        .order_by(IncidentRecord.created_at.desc(), IncidentRecord.id.desc())
                        .first()
                    )
                    if active_inc:
                        job.incident_id = active_inc.id
                        job.last_heartbeat = datetime.now(timezone.utc)
                        db.commit()
                        logger.info(f"Associated telemetry job with active incident '{active_inc.id}'.")

        # 3. Stage 2: AI Root Cause Analysis (RCA)
        if job.incident_id and not job.rca_session_id:
            from app.models.governance import GovernanceApprovalRequest
            existing_gov = db.query(GovernanceApprovalRequest).filter(
                GovernanceApprovalRequest.incident_id == job.incident_id
            ).first()
            if existing_gov:
                # Active incident already progressed through RCA/governance; complete job without duplicating
                job.stage = "GOVERNANCE_REQ"
                job.governance_request_id = existing_gov.id
                job.status = "COMPLETED"
                job.completed_at = datetime.now(timezone.utc)
                job.last_heartbeat = datetime.now(timezone.utc)
                db.commit()
                await _run_post_telemetry_verification_hook(db, event, org_uuid)
                return True

            job.stage = "RCA_ANALYSIS"
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            inc_id_str = job.incident_id

            # Retrieve real evidence snapshot from DB if available
            import hashlib
            from app.models.evidence import IncidentEvidence
            from app.services.evidence_summarizer import EvidenceSummarizerService
            evidence_sum = None
            try:
                try:
                    inc_uuid_str = str(UUID(inc_id_str))
                except Exception:
                    inc_uuid_str = str(UUID(bytes=hashlib.md5(inc_id_str.encode("utf-8")).digest()))
                
                ev_model = db.query(IncidentEvidence).filter(
                    IncidentEvidence.incident_id == inc_uuid_str
                ).first()
                if ev_model:
                    summarizer_svc = EvidenceSummarizerService(db_session=db)
                    evidence_sum, _, _, _ = summarizer_svc.summarize_evidence(ev_model)
            except Exception as ev_err:
                logger.warning(f"Failed loading IncidentEvidence for incident {inc_id_str}: {ev_err}")
                evidence_sum = None

            builder_svc = ContextBuilderService()
            decision_ctx = builder_svc.assemble_context(incident_ctx=incident_ctx, evidence_sum=evidence_sum)

            # Configuration-driven LLM Provider selection
            provider_str = str(getattr(settings, "LLM_PROVIDER", "MOCK_FALLBACK")).upper()
            try:
                provider_enum = LLMProviderType[provider_str]
            except KeyError:
                provider_enum = LLMProviderType.MOCK_FALLBACK

            reasoning_svc = AIReasoningEngineService(
                provider_type=provider_enum,
                model_name=getattr(settings, "LLM_MODEL_NAME", "gemini-2.0-flash"),
                api_key=getattr(settings, "GEMINI_API_KEY", None),
            )
            reasoning_result = reasoning_svc.analyze_root_cause(decision_ctx)

            session_id = f"rca-session-{inc_id_str.replace('INC-', '')}"
            job.rca_session_id = session_id
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            broker = get_distributed_broker()
            await broker.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.RCA_ANALYSIS_COMPLETED,
                    entityType="RCA_SESSION",
                    entityId=session_id,
                    organizationId=str(org_uuid),
                    payload={
                        "session_id": session_id,
                        "incident_id": inc_id_str,
                        "confidence_score": reasoning_result.confidence_score,
                        "primary_root_cause_title": reasoning_result.primary_root_cause.title,
                        "is_mock": getattr(reasoning_result, "is_mock", True),
                    },
                )
            )

        # 4. Stage 3: Remediation Playbook Planning
        if job.incident_id and job.rca_session_id and not job.remediation_plan_id:
            job.stage = "REMEDIATION_PLAN"
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            inc_id_str = job.incident_id

            from app.models.evidence import IncidentEvidence
            from app.services.evidence_summarizer import EvidenceSummarizerService
            evidence_sum = None
            try:
                try:
                    inc_uuid_str = str(UUID(inc_id_str))
                except Exception:
                    inc_uuid_str = str(UUID(bytes=hashlib.md5(inc_id_str.encode("utf-8")).digest()))

                ev_model = db.query(IncidentEvidence).filter(
                    IncidentEvidence.incident_id == inc_uuid_str
                ).first()
                if ev_model:
                    summarizer_svc = EvidenceSummarizerService(db_session=db)
                    evidence_sum, _, _, _ = summarizer_svc.summarize_evidence(ev_model)
            except Exception:
                evidence_sum = None

            builder_svc = ContextBuilderService()
            decision_ctx = builder_svc.assemble_context(incident_ctx=incident_ctx, evidence_sum=evidence_sum)

            provider_str = str(getattr(settings, "LLM_PROVIDER", "MOCK_FALLBACK")).upper()
            try:
                provider_enum = LLMProviderType[provider_str]
            except KeyError:
                provider_enum = LLMProviderType.MOCK_FALLBACK

            reasoning_svc = AIReasoningEngineService(
                provider_type=provider_enum,
                model_name=getattr(settings, "LLM_MODEL_NAME", "gemini-2.0-flash"),
                api_key=getattr(settings, "GEMINI_API_KEY", None),
            )
            reasoning_result = reasoning_svc.analyze_root_cause(decision_ctx)

            planner_svc = RemediationPlannerService()
            plan = planner_svc.generate_remediation_plan(
                reasoning_result=reasoning_result,
                decision_context=decision_ctx,
            )
            plan_id = f"rem-plan-{inc_id_str.replace('INC-', '')}"
            job.remediation_plan_id = plan_id
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            broker = get_distributed_broker()
            await broker.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.REMEDIATION_ACTION_UPDATED,
                    entityType="REMEDIATION_PLAN",
                    entityId=plan_id,
                    organizationId=str(org_uuid),
                    payload={
                        "plan_id": plan_id,
                        "incident_id": inc_id_str,
                        "execution_mode": "SIMULATED",
                        "total_actions": len(plan.immediate_actions),
                    },
                )
            )

        # 5. Stage 4: Governance Approval Request Creation (PENDING)
        if job.incident_id and job.remediation_plan_id and not job.governance_request_id:
            job.stage = "GOVERNANCE_REQ"
            job.last_heartbeat = datetime.now(timezone.utc)
            db.commit()

            inc_id_str = job.incident_id
            plan_id = job.remediation_plan_id
            gov_req_id = f"REQ-APP-{inc_id_str.replace('INC-', '')}"

            existing_gov = db.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == gov_req_id).first()
            if not existing_gov:
                gov_org_id = org_uuid
                target_svc_name = "my-checkout-service"
                if 'flow_ctx' in locals() and flow_ctx and getattr(flow_ctx, "service_name", None):
                    target_svc_name = flow_ctx.service_name
                elif 'db_inc' in locals() and db_inc and getattr(db_inc, "service_name", None):
                    target_svc_name = db_inc.service_name
                elif job.incident_id:
                    inc_rec = db.query(IncidentRecord).filter(IncidentRecord.id == job.incident_id).first()
                    if inc_rec:
                        target_svc_name = inc_rec.service_name

                gov_action_title = f"Enable Ingress Rate Limiting on {target_svc_name}" if (event and event.latency_ms and event.latency_ms > 500.0) else f"Recycle Service Resources for {target_svc_name}"

                evaluated_sign_off = "SENIOR_SRE"
                evaluated_risk = "HIGH"
                if 'plan' in locals() and plan:
                    if getattr(plan, "immediate_actions", None) and len(plan.immediate_actions) > 0:
                        first_act = plan.immediate_actions[0]
                        if getattr(first_act, "approval_level", None):
                            evaluated_sign_off = first_act.approval_level.value if hasattr(first_act.approval_level, "value") else str(first_act.approval_level)
                        if getattr(first_act, "risk_level", None):
                            evaluated_risk = first_act.risk_level.value if hasattr(first_act.risk_level, "value") else str(first_act.risk_level)
                    elif getattr(plan, "execution_mode", None):
                        em_val = plan.execution_mode.value if hasattr(plan.execution_mode, "value") else str(plan.execution_mode)
                        if em_val == "AUTOMATED":
                            evaluated_sign_off = "AUTOMATED"

                norm_sign_off = (evaluated_sign_off or "SENIOR_SRE").strip().upper()
                is_auto_approved = norm_sign_off in ["NONE", "AUTOMATED"]

                if is_auto_approved:
                    gov_status = "APPROVED"
                    gov_reviewer = "ROOTGUARD_POLICY_ENGINE (AUTOMATED)"
                    gov_justification = (
                        f"Evaluated sign-off level: {norm_sign_off}. "
                        "Policy decision: Automatic policy-engine approval. "
                        "Action qualifies for automated execution under verified policy threshold."
                    )
                else:
                    gov_status = "PENDING"
                    gov_reviewer = None
                    gov_justification = None

                db_gov = GovernanceApprovalRequest(
                    id=gov_req_id,
                    organization_id=gov_org_id,
                    incident_id=inc_id_str,
                    service_name=target_svc_name,
                    remediation_plan_id=plan_id,
                    action_title=gov_action_title,
                    risk_level=evaluated_risk,
                    sign_off_level=norm_sign_off,
                    status=gov_status,
                    reviewer=gov_reviewer,
                    justification=gov_justification,
                )
                db.add(db_gov)

                exec_record = None
                if is_auto_approved:
                    from app.models.remediation import RemediationExecutionRecord

                    exec_id = f"REM-EXEC-{inc_id_str.replace('INC-', '')}"
                    exec_record = db.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == exec_id).first()
                    if not exec_record:
                        if inc_id_str == "INC-9041":
                            dyn_steps = [
                                {
                                    "step_number": 1,
                                    "name": "Adjust Connection Pool Allocation",
                                    "action": "SCALE_POOL_SIZE",
                                    "target": "payment-gateway-db-pool",
                                    "simulated_command": "simulated_scale_db_pool --max-connections=50",
                                },
                                {
                                    "step_number": 2,
                                    "name": "Flush Stale Redis Client Sessions",
                                    "action": "FLUSH_CACHE",
                                    "target": "session-store-cache",
                                    "simulated_command": "simulated_cache_flush --pattern 'sess:stale:*'",
                                },
                                {
                                    "step_number": 3,
                                    "name": "Graceful Recycle of Worker Pods",
                                    "action": "RESTART_WORKERS",
                                    "target": "payment-gateway-workers",
                                    "simulated_command": "simulated_rolling_restart --deployment=payment-gateway",
                                },
                            ]
                        else:
                            dyn_steps = [
                                {
                                    "step_number": 1,
                                    "name": f"Enable Ingress Rate Limiting on {target_svc_name}",
                                    "action": "RATE_LIMIT",
                                    "target": f"{target_svc_name}-ingress",
                                    "simulated_command": f"kubectl apply -f rate-limit-policy-{target_svc_name}.yaml",
                                },
                                {
                                    "step_number": 2,
                                    "name": f"Flush Edge CDN & Micro-Cache for {target_svc_name}",
                                    "action": "FLUSH_CACHE",
                                    "target": f"{target_svc_name}-cdn-edge",
                                    "simulated_command": f"curl -X POST https://api.cdn.provider.com/v1/purge -d '{{\"service\": \"{target_svc_name}\"}}'",
                                },
                                {
                                    "step_number": 3,
                                    "name": f"Scale Out Pod Replicas for {target_svc_name} (+50%)",
                                    "action": "SCALE_OUT",
                                    "target": f"{target_svc_name}-deployment",
                                    "simulated_command": f"kubectl scale deployment/{target_svc_name} --replicas=12 -n production",
                                },
                            ]

                        exec_record = RemediationExecutionRecord(
                            id=exec_id,
                            organization_id=gov_org_id,
                            incident_id=inc_id_str,
                            remediation_plan_id=plan_id,
                            governance_request_id=gov_req_id,
                            status="PENDING",
                            current_step=0,
                            total_steps=len(dyn_steps),
                            step_details=dyn_steps,
                        )
                        db.add(exec_record)

                    if 'db_inc' in locals() and db_inc:
                        db_inc.status = "EXECUTING_REMEDIATION"
                    elif job.incident_id:
                        inc_rec = db.query(IncidentRecord).filter(IncidentRecord.id == job.incident_id).first()
                        if inc_rec:
                            inc_rec.status = "EXECUTING_REMEDIATION"

                    # Commit governance request, execution record and append-only audit log atomically
                    audit_entry = AuditChainService.create_audit_entry(
                        db=db,
                        organization_id=gov_org_id,
                        event_type="DECISION_APPROVED",
                        description=f"Request {gov_req_id} ({gov_action_title}) was automatically approved by policy engine. Justification: {gov_justification}",
                        actor=gov_reviewer,
                        incident_id=inc_id_str,
                    )

            job.governance_request_id = gov_req_id
            job.last_heartbeat = datetime.now(timezone.utc)
            try:
                db.commit()
            except IntegrityError as ie:
                db.rollback()
                if not is_governance_pk_conflict(ie):
                    raise ie
                existing_gov = db.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == gov_req_id).first()
                if existing_gov and existing_gov.incident_id == inc_id_str:
                    logger.info(
                        f"Governance conflict recovered for incident '{inc_id_str}'. "
                        f"Associating job {job.id} with existing governance request '{existing_gov.id}'."
                    )
                    job.governance_request_id = existing_gov.id
                    job.last_heartbeat = datetime.now(timezone.utc)
                    db.commit()
                else:
                    raise ie

            # Dispatch worker if auto-approved, strictly after database commit
            if 'is_auto_approved' in locals() and is_auto_approved and 'exec_record' in locals() and exec_record:
                try:
                    from app.services.task_queue import TaskQueueService
                    from app.workers.remediation_worker import (
                        process_remediation_execution_closed_loop,
                        track_local_remediation_task,
                    )

                    queue_svc = TaskQueueService()
                    is_async = getattr(settings, "ENABLE_ASYNC_WORKERS", False)

                    if is_async:
                        await queue_svc.enqueue_remediation_execution_job(exec_record.id, gov_org_id)
                    else:
                        try:
                            loop = asyncio.get_running_loop()
                            task = loop.create_task(
                                process_remediation_execution_closed_loop(
                                    {}, exec_record.id, str(gov_org_id)
                                )
                            )
                            track_local_remediation_task(task, exec_record.id)
                        except RuntimeError:
                            await process_remediation_execution_closed_loop(
                                {}, exec_record.id, str(gov_org_id)
                            )
                except Exception as dispatch_err:
                    logger.error(
                        f"Failed to dispatch remediation worker for auto-approved request '{gov_req_id}': {str(dispatch_err)}",
                        exc_info=True,
                    )

        # Job Completed Successfully
        job.status = "COMPLETED"
        job.completed_at = datetime.now(timezone.utc)
        job.last_heartbeat = datetime.now(timezone.utc)
        db.commit()
        await _run_post_telemetry_verification_hook(db, event, org_uuid)
        return True

    except Exception as e:
        logger.error(f"Error in telemetry worker processing job '{event_id_str}': {str(e)}", exc_info=True)
        retry_defer_seconds: Optional[int] = None
        if 'job' in locals() and job:
            try:
                db.rollback()
            except Exception:
                pass
            job.retry_count += 1
            if job.retry_count >= job.max_retries:
                job.status = "FAILED"
            else:
                job.status = "RETRYING"
                retry_defer_seconds = min(60, 5 * (2 ** max(0, job.retry_count - 1)))
            job.last_error = str(e)
            job.last_heartbeat = datetime.now(timezone.utc)
            try:
                db.commit()
            except Exception:
                db.rollback()
        if retry_defer_seconds is not None and isinstance(ctx, dict) and ctx.get("job_try") is not None:
            try:
                from arq import Retry
                raise Retry(defer=retry_defer_seconds)
            except ImportError:
                pass
        return False
    finally:
        if heartbeat_task and not heartbeat_task.done():
            heartbeat_task.cancel()
        if should_close:
            db.close()


from app.services.task_queue import get_arq_redis_settings


class WorkerSettings:
    functions = [process_telemetry_closed_loop]
    redis_settings = get_arq_redis_settings()
