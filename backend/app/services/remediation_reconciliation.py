"""Remediation Verification Reconciliation Service (Stage 1A.2.3).

Connects committed telemetry arrival and bounded deadline expiration sweeps to the
Stage 1A.2.2 `RemediationExecutorService.evaluate_and_finalize_verification()` finalizer
without duplicating verification or locking rules.
"""

from datetime import datetime, timedelta, timezone
import logging
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.incident import IncidentRecord
from app.models.remediation import (
    RemediationExecutionRecord,
    RemediationExecutionStatus,
    is_valid_remediation_transition,
)
from app.models.telemetry import TelemetryEvent
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker
from app.services.post_remediation_verifier import (
    VerificationOutcome,
    _is_target_service_event,
    _to_utc,
)
from app.services.remediation_executor import RemediationExecutorService

logger = logging.getLogger(__name__)

MAX_RECONCILIATION_BATCH_SIZE = 500
_STALLABLE_STATUSES = (
    RemediationExecutionStatus.PENDING.value,
    RemediationExecutionStatus.QUEUED.value,
    RemediationExecutionStatus.EXECUTING.value,
)


def _first_present_utc(*candidates: Optional[datetime]) -> Optional[datetime]:
    """Return the first non-None candidate normalized to timezone-aware UTC."""
    for candidate in candidates:
        if candidate is not None:
            normalized = _to_utc(candidate)
            if normalized is not None:
                return normalized
    return None


def _dialect_timestamp(db: Session, dt_utc: datetime) -> datetime:
    """Match SQLite naive UTC string layout while keeping PostgreSQL timezone-aware UTC."""
    normalized = dt_utc.astimezone(timezone.utc)
    bind = getattr(db, "bind", None)
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "sqlite":
        return normalized.replace(tzinfo=None)
    return normalized


class RemediationReconciliationService:
    """Coordinates telemetry-driven re-evaluation and bounded expired-deadline sweeps."""

    def __init__(self, executor_service: Optional[RemediationExecutorService] = None):
        self.executor = executor_service or RemediationExecutorService()

    @staticmethod
    def _resolve_batch_size(batch_size: Optional[int]) -> int:
        configured = getattr(settings, "REMEDIATION_RECONCILIATION_BATCH_SIZE", 25)
        raw = batch_size if batch_size is not None else configured
        return min(MAX_RECONCILIATION_BATCH_SIZE, max(1, int(raw)))

    async def reconcile_for_telemetry_event(
        self,
        db: Session,
        event: TelemetryEvent,
        organization_id: UUID,
        *,
        batch_size: Optional[int] = None,
        evaluated_at: Optional[datetime] = None,
    ) -> int:
        """Re-evaluate active VERIFYING executions matching the event's organization and service.

        Must be called only after the triggering telemetry transaction has committed.
        """
        limit = self._resolve_batch_size(batch_size)
        candidate_pairs = (
            db.query(RemediationExecutionRecord, IncidentRecord)
            .outerjoin(
                IncidentRecord,
                and_(
                    IncidentRecord.id == RemediationExecutionRecord.incident_id,
                    IncidentRecord.organization_id == RemediationExecutionRecord.organization_id,
                ),
            )
            .filter(
                RemediationExecutionRecord.organization_id == organization_id,
                RemediationExecutionRecord.status == RemediationExecutionStatus.VERIFYING.value,
            )
            .order_by(RemediationExecutionRecord.created_at.asc())
            .limit(limit)
            .all()
        )

        matching_exec_ids = [
            exec_rec.id
            for exec_rec, inc in candidate_pairs
            if inc is not None and _is_target_service_event(event, inc)
        ]

        finalized_count = 0
        for exec_id in matching_exec_ids:
            try:
                decision = await self.executor.evaluate_and_finalize_verification(
                    db=db,
                    execution_id=exec_id,
                    organization_id=organization_id,
                    evaluated_at=evaluated_at,
                )
                if decision.finalized is True:
                    finalized_count += 1
            except Exception as exc:
                logger.warning(
                    "Telemetry verification evaluation failed for execution_id=%s org_id=%s (%s)",
                    exec_id,
                    organization_id,
                    type(exc).__name__,
                )
                try:
                    db.rollback()
                except Exception:
                    pass

        return finalized_count

    async def reconcile_expired_verifications(
        self,
        db: Session,
        *,
        batch_size: Optional[int] = None,
        evaluated_at: Optional[datetime] = None,
    ) -> int:
        """Sweep bounded due VERIFYING executions whose verification deadline has expired."""
        now_utc = _to_utc(evaluated_at) or datetime.now(timezone.utc)
        limit = self._resolve_batch_size(batch_size)
        window_seconds = int(getattr(settings, "REMEDIATION_VERIFICATION_WINDOW_SECONDS", 120))
        legacy_cutoff_utc = now_utc - timedelta(seconds=window_seconds)

        query_now = _dialect_timestamp(db, now_utc)
        query_legacy_cutoff = _dialect_timestamp(db, legacy_cutoff_utc)

        due_rows = (
            db.query(
                RemediationExecutionRecord.id,
                RemediationExecutionRecord.organization_id,
            )
            .filter(
                RemediationExecutionRecord.status == RemediationExecutionStatus.VERIFYING.value,
                or_(
                    RemediationExecutionRecord.verification_deadline_at <= query_now,
                    and_(
                        RemediationExecutionRecord.verification_deadline_at.is_(None),
                        RemediationExecutionRecord.verification_started_at.is_not(None),
                        RemediationExecutionRecord.verification_started_at <= query_legacy_cutoff,
                    ),
                ),
            )
            .order_by(
                RemediationExecutionRecord.verification_deadline_at.asc().nullslast(),
                RemediationExecutionRecord.verification_started_at.asc().nullslast(),
                RemediationExecutionRecord.created_at.asc(),
            )
            .limit(limit)
            .all()
        )

        finalized_count = 0
        for exec_id, org_id in due_rows:
            try:
                decision = await self.executor.evaluate_and_finalize_verification(
                    db=db,
                    execution_id=exec_id,
                    organization_id=org_id,
                    evaluated_at=now_utc,
                )
                if decision.finalized is True:
                    finalized_count += 1
            except Exception as exc:
                logger.warning(
                    "Expired verification reconciliation failed for execution_id=%s org_id=%s (%s)",
                    exec_id,
                    org_id,
                    type(exc).__name__,
                )
                try:
                    db.rollback()
                except Exception:
                    pass

        return finalized_count

    async def reconcile_stalled_executions(
        self,
        db: Session,
        *,
        batch_size: Optional[int] = None,
        evaluated_at: Optional[datetime] = None,
    ) -> int:
        """Sweep bounded stale PENDING, QUEUED, and EXECUTING executions and fail closed atomically."""
        now_utc = _to_utc(evaluated_at) or datetime.now(timezone.utc)
        limit = self._resolve_batch_size(batch_size)
        pending_stale_seconds = int(getattr(settings, "REMEDIATION_PENDING_STALE_SECONDS", 300))
        executing_stale_seconds = int(getattr(settings, "REMEDIATION_EXECUTING_STALE_SECONDS", 300))

        pending_cutoff_utc = now_utc - timedelta(seconds=pending_stale_seconds)
        executing_cutoff_utc = now_utc - timedelta(seconds=executing_stale_seconds)
        query_pending_cutoff = _dialect_timestamp(db, pending_cutoff_utc)
        query_executing_cutoff = _dialect_timestamp(db, executing_cutoff_utc)

        pending_activity = func.coalesce(
            RemediationExecutionRecord.last_heartbeat,
            RemediationExecutionRecord.updated_at,
            RemediationExecutionRecord.created_at,
        )
        executing_activity = func.coalesce(
            RemediationExecutionRecord.last_heartbeat,
            RemediationExecutionRecord.started_at,
            RemediationExecutionRecord.updated_at,
            RemediationExecutionRecord.created_at,
        )

        due_rows = (
            db.query(
                RemediationExecutionRecord.id,
                RemediationExecutionRecord.organization_id,
            )
            .filter(
                or_(
                    and_(
                        RemediationExecutionRecord.status.in_(
                            (
                                RemediationExecutionStatus.PENDING.value,
                                RemediationExecutionStatus.QUEUED.value,
                            )
                        ),
                        pending_activity <= query_pending_cutoff,
                    ),
                    and_(
                        RemediationExecutionRecord.status == RemediationExecutionStatus.EXECUTING.value,
                        executing_activity <= query_executing_cutoff,
                    ),
                )
            )
            .order_by(RemediationExecutionRecord.created_at.asc())
            .limit(limit)
            .all()
        )

        recovered_count = 0
        for exec_id, org_id in due_rows:
            try:
                recovered = await self._recover_single_stalled_execution(
                    db=db,
                    exec_id=exec_id,
                    org_id=org_id,
                    now_utc=now_utc,
                    pending_cutoff_utc=pending_cutoff_utc,
                    executing_cutoff_utc=executing_cutoff_utc,
                    pending_stale_seconds=pending_stale_seconds,
                    executing_stale_seconds=executing_stale_seconds,
                )
                if recovered:
                    recovered_count += 1
            except Exception as exc:
                logger.warning(
                    "Stalled remediation recovery failed for execution_id=%s org_id=%s (%s)",
                    exec_id,
                    org_id,
                    type(exc).__name__,
                )
                try:
                    db.rollback()
                except Exception:
                    pass

        return recovered_count

    async def _recover_single_stalled_execution(
        self,
        *,
        db: Session,
        exec_id: str,
        org_id: UUID,
        now_utc: datetime,
        pending_cutoff_utc: datetime,
        executing_cutoff_utc: datetime,
        pending_stale_seconds: int,
        executing_stale_seconds: int,
    ) -> bool:
        """Lock, revalidate, fail closed, audit atomically, and broadcast SSE for one stalled execution."""
        rec = (
            db.query(RemediationExecutionRecord)
            .filter(
                RemediationExecutionRecord.id == exec_id,
                RemediationExecutionRecord.organization_id == org_id,
            )
            .with_for_update(skip_locked=True)
            .first()
        )
        if not rec:
            db.rollback()
            return False

        db.refresh(rec)
        observed_status = rec.status
        if observed_status not in _STALLABLE_STATUSES or not is_valid_remediation_transition(
            observed_status, RemediationExecutionStatus.FAILED.value
        ):
            db.rollback()
            return False

        if observed_status == RemediationExecutionStatus.EXECUTING.value:
            activity_ts = _first_present_utc(
                rec.last_heartbeat, rec.started_at, rec.updated_at, rec.created_at
            )
            cutoff_utc = executing_cutoff_utc
            threshold_seconds = executing_stale_seconds
        else:
            activity_ts = _first_present_utc(rec.last_heartbeat, rec.updated_at, rec.created_at)
            cutoff_utc = pending_cutoff_utc
            threshold_seconds = pending_stale_seconds

        if activity_ts is None or activity_ts > cutoff_utc:
            db.rollback()
            return False

        # Canonical lock order: RemediationExecutionRecord -> IncidentRecord -> Organization (AuditChainService)
        incident_id = rec.incident_id
        inc: Optional[IncidentRecord] = None
        if incident_id:
            inc = (
                db.query(IncidentRecord)
                .filter(
                    IncidentRecord.id == incident_id,
                    IncidentRecord.organization_id == org_id,
                )
                .with_for_update()
                .first()
            )

        timeout_msg = (
            f"Remediation execution timed out in state '{observed_status}' after exceeding "
            f"{threshold_seconds}s inactivity timeout (last activity: {activity_ts.isoformat()})."
        )
        log_line = (
            f"[{now_utc.isoformat()}] [EXECUTION STALLED / TIMED OUT] {timeout_msg} "
            f"Preserved current_step={rec.current_step}/{rec.total_steps}; marked FAILED for manual recovery."
        )
        updated_logs = f"{rec.execution_logs}\n{log_line}" if rec.execution_logs else log_line

        updated_rows = (
            db.query(RemediationExecutionRecord)
            .filter(
                RemediationExecutionRecord.id == exec_id,
                RemediationExecutionRecord.organization_id == org_id,
                RemediationExecutionRecord.status == observed_status,
            )
            .update(
                {
                    "status": RemediationExecutionStatus.FAILED.value,
                    "completed_at": now_utc,
                    "last_heartbeat": now_utc,
                    "last_error": timeout_msg,
                    "execution_logs": updated_logs,
                    "updated_at": now_utc,
                },
                synchronize_session=False,
            )
        )
        if updated_rows != 1:
            db.rollback()
            return False

        incident_changed = False
        next_inc_status: Optional[str] = None
        if inc and inc.status not in ("RESOLVED", "ESCALATED_MANUAL_INTERVENTION"):
            inc.status = "ESCALATED_MANUAL_INTERVENTION"
            incident_changed = True
            next_inc_status = "ESCALATED_MANUAL_INTERVENTION"

        try:
            audit_entry = AuditChainService.create_audit_entry(
                db=db,
                organization_id=org_id,
                event_type="REMEDIATION_EXECUTION_TIMED_OUT",
                description=(
                    f"Stalled remediation execution {exec_id} in state '{observed_status}' timed out "
                    f"after {threshold_seconds}s inactivity; marked FAILED"
                    + (
                        f" and escalated incident {incident_id} to ESCALATED_MANUAL_INTERVENTION."
                        if incident_changed
                        else "."
                    )
                ),
                actor="RootGuard Remediation Reconciliation Engine",
                incident_id=incident_id,
            )
        except Exception:
            db.rollback()
            raise

        audit_id = str(audit_entry.id)
        audit_event_type = audit_entry.event_type
        audit_actor = audit_entry.actor

        broker = get_distributed_broker()
        try:
            await broker.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED,
                    entityType="AUDIT_LOG",
                    entityId=audit_id,
                    organizationId=str(org_id),
                    payload={
                        "audit_id": audit_id,
                        "incident_id": incident_id,
                        "event_type": audit_event_type,
                        "actor": audit_actor,
                    },
                )
            )
            if incident_changed and incident_id and next_inc_status:
                await broker.publish_event(
                    RootGuardEventEnvelope(
                        eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                        entityType="INCIDENT",
                        entityId=incident_id,
                        organizationId=str(org_id),
                        payload={"incident_id": incident_id, "status": next_inc_status},
                    )
                )
        except Exception as sse_exc:
            logger.warning(
                "Failed to publish stalled remediation SSE event for execution_id=%s (%s)",
                exec_id,
                type(sse_exc).__name__,
            )

        return True


def get_remediation_reconciliation_service() -> RemediationReconciliationService:
    """Factory returning a default RemediationReconciliationService instance."""
    return RemediationReconciliationService()
