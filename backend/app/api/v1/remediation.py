"""Remediation Execution API Router (Sprint F5.12)."""

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any, List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, get_current_user, get_db, get_permitted_organization_ids
from app.models.governance import GovernanceApprovalRequest
from app.models.identity import User
from app.models.incident import IncidentRecord
from app.models.remediation import (
    RemediationExecutionRecord,
    RemediationExecutionStatus,
    is_valid_remediation_transition,
)
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.schemas.remediation import (
    RemediationExecutionResponse,
    RemediationExecutionStateResponse,
    RemediationRetryRequest,
)
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/remediation", tags=["Remediation Execution"])

_RETRYABLE_STATUSES = (
    RemediationExecutionStatus.FAILED.value,
    RemediationExecutionStatus.FAILED_ROLLBACK.value,
)


def _to_execution_response(r: RemediationExecutionRecord) -> RemediationExecutionResponse:
    """Serialize a RemediationExecutionRecord ORM instance into API response format."""
    return RemediationExecutionResponse(
        id=r.id,
        organization_id=str(r.organization_id),
        incident_id=r.incident_id,
        remediation_plan_id=r.remediation_plan_id,
        governance_request_id=r.governance_request_id,
        status=r.status,
        current_step=r.current_step,
        total_steps=r.total_steps,
        step_details=r.step_details,
        execution_logs=r.execution_logs,
        health_verification_status=r.health_verification_status,
        health_score_post=r.health_score_post,
        verification_started_at=r.verification_started_at.isoformat() if r.verification_started_at else None,
        verification_deadline_at=r.verification_deadline_at,
        started_at=r.started_at.isoformat() if r.started_at else None,
        completed_at=r.completed_at.isoformat() if r.completed_at else None,
        last_heartbeat=r.last_heartbeat.isoformat() if r.last_heartbeat else None,
        last_error=r.last_error,
        retry_count=r.retry_count,
        max_retries=r.max_retries,
        created_at=r.created_at.isoformat() if r.created_at else None,
        updated_at=r.updated_at.isoformat() if r.updated_at else None,
    )


def _reset_step_details_for_retry(step_details: Optional[Any]) -> Optional[Any]:
    """Return a fresh copy of step_details with statuses reset to PENDING for full re-execution."""
    if not isinstance(step_details, list):
        return step_details
    reset_steps: List[Any] = []
    for item in step_details:
        if isinstance(item, dict):
            step_copy = dict(item)
            step_copy["status"] = "PENDING"
            step_copy.pop("executed_at", None)
            reset_steps.append(step_copy)
        else:
            reset_steps.append(item)
    return reset_steps


def _compensate_failed_retry_enqueue(
    db: Session,
    *,
    execution_id: str,
    organization_id: UUID,
    incident_id: str,
    prev_status: str,
    prev_retry_count: int,
    new_retry_count: int,
    prev_inc_status: Optional[str],
    new_inc_status: Optional[str],
    actor_email: str,
    que_err: Exception,
) -> tuple[bool, str]:
    """Conditionally revert a committed retry only if still PENDING at the same retry_count.

    Returns `(compensated, reason)`. Never performs an unaudited state reversion if audit
    creation fails: rolls back compensation so database state stays consistent with committed
    `REMEDIATION_EXECUTION_RETRIED` audit history.
    """
    comp_now = datetime.now(timezone.utc)
    locked_exec = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id == organization_id,
        )
        .with_for_update()
        .first()
    )
    if (
        not locked_exec
        or locked_exec.status != RemediationExecutionStatus.PENDING.value
        or locked_exec.retry_count != new_retry_count
    ):
        db.rollback()
        return False, "concurrent_state_change"

    comp_rows = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id == organization_id,
            RemediationExecutionRecord.status == RemediationExecutionStatus.PENDING.value,
            RemediationExecutionRecord.retry_count == new_retry_count,
        )
        .update(
            {
                "status": prev_status,
                "retry_count": prev_retry_count,
                "last_error": f"Retry enqueue unavailable: {que_err}",
                "last_heartbeat": comp_now,
                "updated_at": comp_now,
            },
            synchronize_session=False,
        )
    )
    if comp_rows != 1:
        db.rollback()
        return False, "concurrent_state_change"

    if incident_id and prev_inc_status is not None and new_inc_status is not None:
        locked_inc = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == incident_id,
                IncidentRecord.organization_id == organization_id,
            )
            .with_for_update()
            .first()
        )
        if locked_inc and locked_inc.status == new_inc_status:
            locked_inc.status = prev_inc_status

    try:
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="REMEDIATION_RETRY_ENQUEUE_FAILED",
            description=(
                f"Execution {execution_id} retry enqueue failed ({type(que_err).__name__}); "
                f"reverted status to '{prev_status}'."
            ),
            actor=actor_email,
            incident_id=incident_id,
        )
    except Exception as audit_exc:
        db.rollback()
        logger.warning(
            "Retry compensation audit failed for execution_id=%s (%s); retaining PENDING state",
            execution_id,
            type(audit_exc).__name__,
        )
        return False, f"compensation_audit_failed:{type(audit_exc).__name__}"

    return True, "compensated"


async def _publish_retry_events(
    r: RemediationExecutionRecord,
    incident_status: Optional[str],
    reason_text: str,
) -> None:
    """Broadcast retry and incident status SSE events after DB commit and queue acceptance."""
    try:
        broker = get_distributed_broker()
        await broker.publish_event(
            RootGuardEventEnvelope(
                eventType=RootGuardEventType.REMEDIATION_EXECUTION_RETRIED,
                entityType="REMEDIATION_PLAN",
                entityId=r.remediation_plan_id,
                organizationId=str(r.organization_id),
                payload={
                    "execution_id": r.id,
                    "incident_id": r.incident_id,
                    "status": r.status,
                    "retry_count": r.retry_count,
                    "max_retries": r.max_retries,
                    "reason": reason_text,
                },
            )
        )
        if incident_status is not None and r.incident_id:
            await broker.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                    entityType="INCIDENT",
                    entityId=r.incident_id,
                    organizationId=str(r.organization_id),
                    payload={"incident_id": r.incident_id, "status": incident_status},
                )
            )
    except Exception as exc:
        logger.warning(
            "Failed to publish retry SSE event for execution_id=%s (%s)",
            r.id,
            type(exc).__name__,
        )


@router.get(
    "/execution/by-incident/{incident_id}",
    response_model=RemediationExecutionStateResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Aggregated Remediation Execution State by Incident ID",
)
def get_remediation_execution_state_by_incident(
    incident_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RemediationExecutionStateResponse:
    """Retrieve aggregated execution state for an incident filtered by tenant organization context."""
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = user_org_ids

    from app.models.governance import GovernanceApprovalRequest
    from app.models.incident import IncidentRecord

    exec_rec = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.incident_id == incident_id,
            RemediationExecutionRecord.organization_id.in_(org_ids),
        )
        .order_by(RemediationExecutionRecord.created_at.desc())
        .first()
    )

    gov_req = (
        db.query(GovernanceApprovalRequest)
        .filter(
            GovernanceApprovalRequest.incident_id == incident_id,
            GovernanceApprovalRequest.organization_id.in_(org_ids),
        )
        .order_by(GovernanceApprovalRequest.created_at.desc())
        .first()
    )

    inc_rec = (
        db.query(IncidentRecord)
        .filter(
            IncidentRecord.id == incident_id,
            IncidentRecord.organization_id.in_(org_ids),
        )
        .first()
    )

    return RemediationExecutionStateResponse(
        execution_id=exec_rec.id if exec_rec else None,
        incident_id=incident_id,
        remediation_plan_id=exec_rec.remediation_plan_id if exec_rec else (gov_req.remediation_plan_id if gov_req else None),
        governance_request_id=exec_rec.governance_request_id if exec_rec else (gov_req.id if gov_req else None),
        status=exec_rec.status if exec_rec else ("NONE" if not gov_req else gov_req.status),
        current_step=exec_rec.current_step if exec_rec else 0,
        total_steps=exec_rec.total_steps if exec_rec else 0,
        step_details=exec_rec.step_details if exec_rec else None,
        health_verification_status=exec_rec.health_verification_status if exec_rec else None,
        health_score_post=exec_rec.health_score_post if exec_rec else None,
        incident_status=inc_rec.status if inc_rec else None,
        p99_latency_ms=inc_rec.p99_latency_ms if inc_rec else None,
        error_rate=inc_rec.error_rate if inc_rec else None,
        governance_status=gov_req.status if gov_req else None,
        reviewer=gov_req.reviewer if gov_req else None,
        completed_at=exec_rec.completed_at.isoformat() if exec_rec and exec_rec.completed_at else None,
        retry_count=exec_rec.retry_count if exec_rec else 0,
        max_retries=exec_rec.max_retries if exec_rec else 3,
        last_error=exec_rec.last_error if exec_rec else None,
        started_at=exec_rec.started_at.isoformat() if exec_rec and exec_rec.started_at else None,
        verification_started_at=exec_rec.verification_started_at.isoformat() if exec_rec and exec_rec.verification_started_at else None,
        verification_deadline_at=exec_rec.verification_deadline_at if exec_rec else None,
    )



@router.get(
    "/executions",
    response_model=List[RemediationExecutionResponse],
    status_code=status.HTTP_200_OK,
    summary="List Remediation Executions",
)
def list_remediation_executions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[RemediationExecutionResponse]:
    """Retrieve list of remediation execution records filtered strictly by tenant organization context."""
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = user_org_ids

    records = (
        db.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id.in_(org_ids))
        .order_by(RemediationExecutionRecord.created_at.desc())
        .all()
    )

    return [_to_execution_response(r) for r in records]


@router.get(
    "/executions/{execution_id}",
    response_model=RemediationExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Remediation Execution Detail by ID",
)
def get_remediation_execution_by_id(
    execution_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RemediationExecutionResponse:
    """Retrieve detailed execution status by ID filtered strictly by tenant organization context."""
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = user_org_ids

    r = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id.in_(org_ids),
        )
        .first()
    )

    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Remediation execution '{execution_id}' not found.",
        )

    return _to_execution_response(r)


@router.post(
    "/executions/{execution_id}/retry",
    response_model=RemediationExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retry Failed Remediation Execution",
)
async def retry_remediation_execution(
    execution_id: str,
    req: RemediationRetryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RemediationExecutionResponse:
    """Trigger manual operator retry of a failed remediation execution."""
    if not current_user.memberships and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    permitted_org_ids = get_permitted_organization_ids(current_user, db)

    r = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id.in_(permitted_org_ids),
        )
        .with_for_update()
        .first()
    )

    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Remediation execution '{execution_id}' not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("remediation:execute")(
        organization_id=r.organization_id,
        current_user=current_user,
        db=db,
    )

    db.refresh(r)

    # RG-SEC-001 / RG-GOV-001: Verify associated APPROVED non-DUAL_PERSON governance request in canonical org
    if not r.governance_request_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot retry execution: Missing associated governance approval request.",
        )

    gov_req = (
        db.query(GovernanceApprovalRequest)
        .filter(
            GovernanceApprovalRequest.id == r.governance_request_id,
            GovernanceApprovalRequest.organization_id == r.organization_id,
        )
        .first()
    )
    if gov_req and (gov_req.sign_off_level or "").strip().upper() == "DUAL_PERSON":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot retry execution: Associated governance request requires DUAL_PERSON sign-off which is currently unsupported and blocked.",
        )
    if not gov_req or gov_req.status != "APPROVED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot retry execution: Associated governance request is missing or not APPROVED in this organization.",
        )

    if not is_valid_remediation_transition(r.status, RemediationExecutionStatus.PENDING.value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot retry execution '{execution_id}' with status '{r.status}'. Only failed executions can be retried.",
        )

    if r.retry_count >= r.max_retries:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry execution '{execution_id}': maximum retry attempts ({r.retry_count}/{r.max_retries}) exhausted.",
        )

    from app.core.config import settings
    from app.services.task_queue import QueueUnavailableException, get_task_queue_service
    from app.workers.remediation_worker import (
        process_remediation_execution_closed_loop,
        track_local_remediation_task,
    )

    queue_svc = get_task_queue_service()
    is_async = bool(getattr(settings, "ENABLE_ASYNC_WORKERS", False))

    # Fail closed before DB mutation/commit when async workers are enabled and queue is unavailable.
    if is_async:
        try:
            await queue_svc.verify_queue_ready()
        except QueueUnavailableException as que_err:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(que_err),
                headers={"Retry-After": "5"},
            ) from que_err

    prev_status = r.status
    prev_retry_count = r.retry_count
    new_retry_count = prev_retry_count + 1
    now = datetime.now(timezone.utc)
    reason_text = (req.reason or "Manual operator retry request").strip() or "Manual operator retry request"
    retry_log_line = (
        f"[{now.isoformat()}] [OPERATOR RETRY #{new_retry_count}/{r.max_retries}] "
        f"Retried from '{prev_status}' by '{current_user.email}': {reason_text}"
    )
    updated_logs = f"{r.execution_logs}\n{retry_log_line}" if r.execution_logs else retry_log_line
    reset_steps = _reset_step_details_for_retry(r.step_details)

    updated_rows = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id == r.organization_id,
            RemediationExecutionRecord.status.in_(_RETRYABLE_STATUSES),
            RemediationExecutionRecord.retry_count < RemediationExecutionRecord.max_retries,
        )
        .update(
            {
                "status": RemediationExecutionStatus.PENDING.value,
                "retry_count": new_retry_count,
                "current_step": 0,
                "step_details": reset_steps,
                "execution_logs": updated_logs,
                "health_verification_status": None,
                "health_score_post": None,
                "verification_started_at": None,
                "verification_deadline_at": None,
                "started_at": None,
                "completed_at": None,
                "last_heartbeat": now,
                "last_error": None,
                "updated_at": now,
            },
            synchronize_session=False,
        )
    )
    if updated_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry execution '{execution_id}': execution state or retry budget changed concurrently.",
        )

    inc = (
        db.query(IncidentRecord)
        .filter(
            IncidentRecord.id == r.incident_id,
            IncidentRecord.organization_id == r.organization_id,
        )
        .with_for_update()
        .first()
    )
    prev_inc_status = inc.status if inc else None
    new_inc_status: Optional[str] = None
    if inc and inc.status != "RESOLVED":
        inc.status = "EXECUTING_REMEDIATION"
        if inc.status != prev_inc_status:
            new_inc_status = inc.status

    try:
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=r.organization_id,
            event_type="REMEDIATION_EXECUTION_RETRIED",
            description=(
                f"Execution {execution_id} retried from '{prev_status}' "
                f"(attempt {new_retry_count}/{r.max_retries}). Reason: {reason_text}"
            ),
            actor=current_user.email,
            incident_id=r.incident_id,
        )
    except Exception:
        db.rollback()
        raise

    db.refresh(r)

    if is_async:
        try:
            await queue_svc.enqueue_remediation_execution_job(
                execution_id,
                r.organization_id,
                retry_count=r.retry_count,
            )
        except QueueUnavailableException as que_err:
            compensated, comp_reason = _compensate_failed_retry_enqueue(
                db,
                execution_id=execution_id,
                organization_id=r.organization_id,
                incident_id=r.incident_id,
                prev_status=prev_status,
                prev_retry_count=prev_retry_count,
                new_retry_count=new_retry_count,
                prev_inc_status=prev_inc_status,
                new_inc_status=new_inc_status,
                actor_email=current_user.email,
                que_err=que_err,
            )
            if compensated:
                err_detail = f"{que_err} Retry state was safely reverted to '{prev_status}'."
            elif comp_reason == "concurrent_state_change":
                err_detail = (
                    f"{que_err} Compensation skipped because execution '{execution_id}' "
                    f"already transitioned concurrently."
                )
            else:
                err_detail = (
                    f"{que_err} Compensation could not be audited and was rolled back; "
                    f"execution '{execution_id}' remains in PENDING state pending recovery."
                )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=err_detail,
                headers={"Retry-After": "5"},
            ) from que_err
        await _publish_retry_events(r, new_inc_status, reason_text)
    else:
        await _publish_retry_events(r, new_inc_status, reason_text)
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(
                process_remediation_execution_closed_loop(
                    {}, execution_id, str(r.organization_id)
                )
            )
            track_local_remediation_task(task, execution_id)
        except RuntimeError:
            await process_remediation_execution_closed_loop(
                {}, execution_id, str(r.organization_id)
            )

    return _to_execution_response(r)
