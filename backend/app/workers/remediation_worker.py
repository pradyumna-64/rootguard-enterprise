"""ARQ Worker entry point executing asynchronous closed-loop remediation execution with stage checkpointing."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.governance import GovernanceApprovalRequest
from app.models.incident import IncidentRecord
from app.models.remediation import RemediationExecutionRecord
from app.services.audit_chain import AuditChainService
from app.services.remediation_executor import RemediationExecutorService

logger = logging.getLogger(__name__)

_active_local_remediation_tasks: set[asyncio.Task[Any]] = set()


def track_local_remediation_task(task: asyncio.Task[Any], execution_id: str) -> asyncio.Task[Any]:
    """Keep a strong reference to scheduled local remediation tasks and log unhandled errors."""
    _active_local_remediation_tasks.add(task)

    def _on_done(done_task: asyncio.Task[Any]) -> None:
        _active_local_remediation_tasks.discard(done_task)
        if done_task.cancelled():
            return
        try:
            exc = done_task.exception()
        except Exception:
            return
        if exc is not None:
            logger.error(
                "Scheduled local remediation execution '%s' raised unhandled error: %s",
                execution_id,
                type(exc).__name__,
            )

    task.add_done_callback(_on_done)
    return task


def _record_worker_blocked_audit_and_commit(
    db: Session,
    organization_id: UUID,
    execution_id_str: str,
    error_msg: str,
    incident_id: Optional[str],
) -> None:
    """Persist FAILED status and audit entry atomically, handling audit failure cleanly."""
    try:
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="REMEDIATION_EXECUTION_BLOCKED",
            description=f"Worker blocked execution {execution_id_str}: {error_msg}",
            actor="RootGuard Remediation Worker",
            incident_id=incident_id,
        )
    except Exception as audit_err:
        logger.error(
            f"Failed to record audit log for blocked execution '{execution_id_str}': {str(audit_err)}",
            exc_info=True,
        )
        db.rollback()
        try:
            fallback_rec = (
                db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == execution_id_str)
                .first()
            )
            if fallback_rec:
                fallback_rec.status = "FAILED"
                fallback_rec.last_error = f"{error_msg} (Audit log failed: {str(audit_err)})"
                fallback_rec.last_heartbeat = datetime.now(timezone.utc)
                db.commit()
        except Exception as persist_err:
            logger.error(
                f"Failed to persist FAILED status for execution '{execution_id_str}': {str(persist_err)}",
                exc_info=True,
            )


async def _start_remediation_heartbeat_loop(execution_id: str, db_factory, interval_sec: int = 30):
    """Background task updating RemediationExecutionRecord.last_heartbeat while EXECUTING/VERIFYING."""
    try:
        while True:
            await asyncio.sleep(interval_sec)
            try:
                hb_db: Session = db_factory()
                try:
                    rec = hb_db.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == execution_id).first()
                    if rec and rec.status in ["EXECUTING", "VERIFYING"]:
                        rec.last_heartbeat = datetime.now(timezone.utc)
                        rec.updated_at = datetime.now(timezone.utc)
                        hb_db.commit()
                finally:
                    hb_db.close()
            except Exception as ex:
                logger.debug(f"Heartbeat update error for remediation execution {execution_id}: {str(ex)}")
    except asyncio.CancelledError:
        pass


async def process_remediation_execution_closed_loop(
    ctx: Dict[str, Any],
    execution_id_str: str,
    org_id_str: str,
    force_health_score: Optional[float] = None,
    db: Optional[Session] = None,
) -> bool:
    """Execute background remediation execution pipeline with stage checkpointing."""
    provided_db = db or (ctx.get("db") if isinstance(ctx, dict) else None)
    db_session: Session = provided_db if provided_db is not None else SessionLocal()
    should_close = provided_db is None
    db = db_session
    heartbeat_task = None
    try:
        org_uuid = UUID(org_id_str)
        rec = (
            db.query(RemediationExecutionRecord)
            .filter(RemediationExecutionRecord.id == execution_id_str)
            .with_for_update()
            .first()
        )
        if not rec:
            logger.error(f"RemediationExecutionRecord '{execution_id_str}' not found in database.")
            return False

        if rec.organization_id != org_uuid:
            logger.error(
                f"RemediationExecutionRecord '{execution_id_str}' organization '{rec.organization_id}' does not match requested organization '{org_uuid}'."
            )
            return False

        # Idempotency check: if execution already completed successfully, do not rerun
        if rec.status == "SUCCESS":
            logger.info(f"RemediationExecutionRecord '{execution_id_str}' is already finalized SUCCESS. Skipping execution.")
            return True

        # Concurrency guard: if execution is already active in another worker, skip duplicate dispatch
        if rec.status in ["EXECUTING", "VERIFYING"]:
            logger.warning(
                f"RemediationExecutionRecord '{execution_id_str}' is already active with status '{rec.status}'. Skipping duplicate execution."
            )
            return False

        if rec.status in ["FAILED", "FAILED_ROLLBACK"]:
            logger.warning(
                f"RemediationExecutionRecord '{execution_id_str}' is in terminal state '{rec.status}'. Cannot execute without retry."
            )
            return False

        # Pre-execution Governance Approval Enforcement (Boundary A: Finding RG-GOV-001)
        if not rec.governance_request_id:
            error_msg = "Execution blocked: Missing associated governance approval request ID."
            logger.error(f"RemediationExecutionRecord '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        gov_req = (
            db.query(GovernanceApprovalRequest)
            .filter(
                GovernanceApprovalRequest.id == rec.governance_request_id,
                GovernanceApprovalRequest.organization_id == org_uuid,
            )
            .with_for_update()
            .first()
        )

        if not gov_req:
            cross_org_gov = (
                db.query(GovernanceApprovalRequest)
                .filter(GovernanceApprovalRequest.id == rec.governance_request_id)
                .first()
            )
            if cross_org_gov:
                error_msg = "Execution blocked: Governance approval request belongs to another organization."
            else:
                error_msg = f"Execution blocked: Associated governance approval request '{rec.governance_request_id}' not found."

            logger.error(f"Worker blocked execution '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        if gov_req.status != "APPROVED":
            error_msg = f"Execution blocked: Associated governance approval request '{gov_req.id}' status is '{gov_req.status}', expected 'APPROVED'."
            logger.error(f"Worker blocked execution '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        # Finding RG-SEC-001 / RG-GOV-001: DUAL_PERSON sign-off level requires unsupported two-person workflow
        if (gov_req.sign_off_level or "").strip().upper() == "DUAL_PERSON":
            error_msg = "Execution blocked: DUAL_PERSON sign-off level requires unsupported two-person workflow."
            logger.error(f"Worker blocked execution '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        # Pre-execution Incident Verification (Finding RG-OBS-001)
        if not rec.incident_id:
            error_msg = "Execution blocked: Missing associated incident ID."
            logger.error(f"RemediationExecutionRecord '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=None,
            )
            return False

        inc = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == rec.incident_id,
                IncidentRecord.organization_id == org_uuid,
            )
            .with_for_update()
            .first()
        )
        if not inc:
            cross_org_inc = (
                db.query(IncidentRecord)
                .filter(IncidentRecord.id == rec.incident_id)
                .first()
            )
            if cross_org_inc:
                error_msg = f"Execution blocked: Incident '{rec.incident_id}' belongs to another organization."
            else:
                error_msg = f"Execution blocked: Referenced incident '{rec.incident_id}' not found in organization '{org_uuid}'."

            logger.error(f"Worker blocked execution '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        if gov_req.incident_id and str(gov_req.incident_id) != str(rec.incident_id):
            error_msg = f"Execution blocked: Governance approval incident '{gov_req.incident_id}' does not match execution incident '{rec.incident_id}'."
            logger.error(f"Worker blocked execution '{execution_id_str}': {error_msg}")
            rec.status = "FAILED"
            rec.last_error = error_msg
            rec.last_heartbeat = datetime.now(timezone.utc)
            _record_worker_blocked_audit_and_commit(
                db=db,
                organization_id=org_uuid,
                execution_id_str=execution_id_str,
                error_msg=error_msg,
                incident_id=rec.incident_id,
            )
            return False

        # Start independent background heartbeat loop
        heartbeat_task = asyncio.create_task(
            _start_remediation_heartbeat_loop(execution_id_str, SessionLocal, interval_sec=30)
        )

        executor = RemediationExecutorService()
        success = await executor.execute_remediation(
            db=db,
            execution_id=execution_id_str,
            organization_id=org_uuid,
            force_health_score=force_health_score,
        )

        return success

    except Exception as e:
        logger.error(f"Error in remediation worker processing execution '{execution_id_str}': {str(e)}", exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass
        try:
            failed_rec = (
                db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == execution_id_str)
                .first()
            )
            if failed_rec:
                failed_rec.retry_count += 1
                # Maintain FAILED rather than claiming a rollback occurred
                failed_rec.status = "FAILED"
                failed_rec.last_error = f"Worker failure: {str(e)}"
                failed_rec.last_heartbeat = datetime.now(timezone.utc)
                db.commit()
        except Exception:
            db.rollback()
        return False
    finally:
        if heartbeat_task and not heartbeat_task.done():
            heartbeat_task.cancel()
        if should_close:
            db.close()


from app.services.task_queue import get_arq_redis_settings


class WorkerSettings:
    functions = [process_remediation_execution_closed_loop]
    redis_settings = get_arq_redis_settings()
