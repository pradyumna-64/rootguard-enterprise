"""Remediation Verification Reconciliation Service (Stage 1A.2.3).

Connects committed telemetry arrival and bounded deadline expiration sweeps to the
Stage 1A.2.2 `RemediationExecutorService.evaluate_and_finalize_verification()` finalizer
without duplicating verification or locking rules.
"""

from datetime import datetime, timedelta, timezone
import logging
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.incident import IncidentRecord
from app.models.remediation import RemediationExecutionRecord, RemediationExecutionStatus
from app.models.telemetry import TelemetryEvent
from app.services.post_remediation_verifier import (
    VerificationOutcome,
    _is_target_service_event,
    _to_utc,
)
from app.services.remediation_executor import RemediationExecutorService

logger = logging.getLogger(__name__)

MAX_RECONCILIATION_BATCH_SIZE = 500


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


def get_remediation_reconciliation_service() -> RemediationReconciliationService:
    """Factory returning a default RemediationReconciliationService instance."""
    return RemediationReconciliationService()
