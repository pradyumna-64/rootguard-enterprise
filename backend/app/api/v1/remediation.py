"""Remediation Execution API Router (Sprint F5.12)."""

import asyncio
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, get_current_user, get_db, get_permitted_organization_ids
from app.models.identity import User
from app.models.remediation import RemediationExecutionRecord
from app.schemas.remediation import (
    RemediationExecutionResponse,
    RemediationExecutionStateResponse,
    RemediationRetryRequest,
)

router = APIRouter(prefix="/remediation", tags=["Remediation Execution"])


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

    return [
        RemediationExecutionResponse(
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
        for r in records
    ]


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

    if r.status not in ["FAILED_ROLLBACK", "FAILED"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot retry execution '{execution_id}' with status '{r.status}'. Only failed executions can be retried.",
        )

    from app.models.governance import GovernanceApprovalRequest

    # RG-SEC-001 / RG-GOV-001: Resolve associated governance request using exact tenant and execution relationship
    if r.governance_request_id:
        gov_req = (
            db.query(GovernanceApprovalRequest)
            .filter(
                GovernanceApprovalRequest.id == r.governance_request_id,
                GovernanceApprovalRequest.organization_id.in_(permitted_org_ids),
            )
            .first()
        )
        if gov_req and (gov_req.sign_off_level or "").strip().upper() == "DUAL_PERSON":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot retry execution: Associated governance request requires DUAL_PERSON sign-off which is currently unsupported and blocked.",
            )

    r.status = "PENDING"
    r.retry_count += 1
    r.last_error = None
    db.commit()
    db.refresh(r)

    # Trigger worker execution asynchronously
    from app.core.config import settings
    from app.services.task_queue import QueueUnavailableException, get_task_queue_service
    from app.workers.remediation_worker import (
        process_remediation_execution_closed_loop,
        track_local_remediation_task,
    )

    queue_svc = get_task_queue_service()
    is_async = getattr(settings, "ENABLE_ASYNC_WORKERS", False)

    if is_async:
        try:
            await queue_svc.enqueue_remediation_execution_job(execution_id, r.organization_id)
        except QueueUnavailableException as que_err:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(que_err),
                headers={"Retry-After": "5"},
            ) from que_err
    else:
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
