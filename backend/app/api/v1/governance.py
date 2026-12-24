"""Governance & Policy Audit API Routes (Sprint F5.8)."""

import asyncio
from datetime import datetime, timezone
import logging
from typing import List, Optional, Set
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import enforce_not_demo_viewer, get_current_user, get_db
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import OrganizationMember, Role, User
from app.schemas.governance import (
    ApprovalRequestResponse,
    AuditChainVerificationResponse,
    AuditEventResponse,
    GovernanceDecisionRequest,
)
from app.services.audit_chain import AuditChainService
from app.workers.remediation_worker import (
    process_remediation_execution_closed_loop,
    track_local_remediation_task,
)

router = APIRouter(prefix="/governance", tags=["Policy & Governance"])
logger = logging.getLogger(__name__)


def _to_approval_response(db_req: GovernanceApprovalRequest) -> ApprovalRequestResponse:
    """Serialize a GovernanceApprovalRequest row cleanly for API responses."""
    return ApprovalRequestResponse(
        id=db_req.id,
        incident_id=db_req.incident_id,
        service_name=db_req.service_name,
        remediation_plan_id=db_req.remediation_plan_id,
        action_title=db_req.action_title,
        risk_level=db_req.risk_level,
        sign_off_level=db_req.sign_off_level,
        status=db_req.status,
        reviewer=db_req.reviewer,
        justification=db_req.justification,
        created_at=db_req.created_at.isoformat() if db_req.created_at else None,
    )


def _compensate_failed_approval_enqueue(
    db: Session,
    *,
    request_id: str,
    organization_id: UUID,
    execution_id: str,
    incident_id: str,
    prev_req_status: str,
    prev_req_reviewer: Optional[str],
    prev_req_justification: Optional[str],
    prev_inc_status: Optional[str],
    new_inc_status: Optional[str],
    actor_email: str,
    que_err: Exception,
) -> tuple[bool, str]:
    """Conditionally compensate a committed approval when async job enqueue fails.

    Reverts the request to its prior status, moves the unstarted PENDING execution to
    FAILED without deleting history, restores IncidentRecord state if unchanged, and
    records an atomic audit entry. Never commits an unaudited reversion.
    """
    from app.models.incident import IncidentRecord
    from app.models.remediation import RemediationExecutionRecord, RemediationExecutionStatus

    comp_now = datetime.now(timezone.utc)
    locked_req = (
        db.query(GovernanceApprovalRequest)
        .filter(
            GovernanceApprovalRequest.id == request_id,
            GovernanceApprovalRequest.organization_id == organization_id,
        )
        .with_for_update()
        .first()
    )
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
        not locked_req
        or locked_req.status != "APPROVED"
        or not locked_exec
        or locked_exec.status != RemediationExecutionStatus.PENDING.value
        or locked_exec.governance_request_id != request_id
    ):
        db.rollback()
        return False, "concurrent_state_change"

    comp_gov_rows = (
        db.query(GovernanceApprovalRequest)
        .filter(
            GovernanceApprovalRequest.id == request_id,
            GovernanceApprovalRequest.organization_id == organization_id,
            GovernanceApprovalRequest.status == "APPROVED",
        )
        .update(
            {
                "status": prev_req_status,
                "reviewer": prev_req_reviewer,
                "justification": prev_req_justification,
                "updated_at": comp_now,
            },
            synchronize_session=False,
        )
    )
    comp_exec_rows = (
        db.query(RemediationExecutionRecord)
        .filter(
            RemediationExecutionRecord.id == execution_id,
            RemediationExecutionRecord.organization_id == organization_id,
            RemediationExecutionRecord.status == RemediationExecutionStatus.PENDING.value,
            RemediationExecutionRecord.governance_request_id == request_id,
        )
        .update(
            {
                "status": RemediationExecutionStatus.FAILED.value,
                "last_error": f"Approval enqueue unavailable: {que_err}",
                "last_heartbeat": comp_now,
                "updated_at": comp_now,
            },
            synchronize_session=False,
        )
    )
    if comp_gov_rows != 1 or comp_exec_rows != 1:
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
            event_type="REMEDIATION_APPROVAL_ENQUEUE_FAILED",
            description=(
                f"Request {request_id} execution {execution_id} enqueue failed ({type(que_err).__name__}); "
                f"reverted request to '{prev_req_status}' and marked execution FAILED."
            ),
            actor=actor_email,
            incident_id=incident_id,
        )
    except Exception as audit_exc:
        db.rollback()
        logger.warning(
            "Approval enqueue compensation audit failed for request_id=%s execution_id=%s (%s); retaining committed state",
            request_id,
            execution_id,
            type(audit_exc).__name__,
        )
        return False, f"compensation_audit_failed:{type(audit_exc).__name__}"

    return True, "compensated"


async def _publish_governance_decision_events(
    *,
    request_id: str,
    organization_id: UUID,
    new_status: str,
    reviewer: str,
    justification: Optional[str],
    audit_entry: GovernanceAuditLog,
    incident_id: Optional[str],
    incident_status: Optional[str],
) -> None:
    """Broadcast governance decision, audit, and incident status SSE events cleanly."""
    try:
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        await pub.publish_event(
            RootGuardEventEnvelope(
                eventType=RootGuardEventType.GOVERNANCE_DECISION_SUBMITTED,
                entityType="GOVERNANCE_REQUEST",
                entityId=request_id,
                organizationId=str(organization_id),
                payload={
                    "request_id": request_id,
                    "status": new_status,
                    "reviewer": reviewer,
                    "justification": justification,
                },
            )
        )
        await pub.publish_event(
            RootGuardEventEnvelope(
                eventType=RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED,
                entityType="AUDIT_LOG",
                entityId=str(audit_entry.id),
                organizationId=str(organization_id),
                payload={
                    "audit_id": str(audit_entry.id),
                    "incident_id": incident_id,
                    "event_type": audit_entry.event_type,
                    "actor": audit_entry.actor,
                },
            )
        )
        if incident_id and incident_status:
            await pub.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                    entityType="INCIDENT",
                    entityId=incident_id,
                    organizationId=str(organization_id),
                    payload={"incident_id": incident_id, "status": incident_status},
                )
            )
    except Exception as exc:
        logger.warning(
            "Failed to publish governance decision SSE event for request_id=%s (%s)",
            request_id,
            type(exc).__name__,
        )


# Authorization mapping of sign-off levels to roles permitted to execute decisions
SIGN_OFF_ROLE_AUTHORIZATIONS: dict[str, set[str]] = {
    # Team lead level (Low risk)
    "TEAM_LEAD": {"team_lead", "sre_lead", "senior_sre", "sre_manager", "director", "executive", "vp", "owner", "org_admin", "admin"},
    # Senior / Lead SRE level
    "SENIOR_SRE": {"senior_sre", "sre_lead", "sre_manager", "director", "executive", "vp", "owner", "org_admin", "admin"},
    "SRE_LEAD": {"sre_lead", "senior_sre", "sre_manager", "director", "executive", "vp", "owner", "org_admin", "admin"},
    # SRE Manager level (Medium risk, Default)
    "SRE_MANAGER": {"sre_manager", "director", "executive", "vp", "owner", "org_admin", "admin"},
    # Director level (High risk, blast radius >= 60%)
    "DIRECTOR": {"director", "executive", "vp", "owner", "org_admin", "admin"},
    # Executive / VP level (Critical risk, blast radius >= 80%)
    "EXECUTIVE": {"executive", "vp", "vp_engineering", "vp_sign_off", "owner", "org_admin", "admin"},
    "VP_SIGN_OFF": {"executive", "vp", "vp_engineering", "vp_sign_off", "owner", "org_admin", "admin"},
    # Security Ops lead level (strictly independent SecOps roles)
    "SECOPS_LEAD": {"secops_lead", "security_lead"},
    # Dual person sign-off (multi-person approval unsupported; single-person execution blocked)
    "DUAL_PERSON": set(),
    # Automated / Pre-approved (policy engine approval exclusively; human decisions not permitted)
    "NONE": set(),
    "AUTOMATED": set(),
}

ELEVATED_ADMIN_ROLES: set[str] = {"owner", "org_admin", "admin"}


def verify_governance_decision_authorization(
    current_user: User,
    organization_id: UUID,
    sign_off_level: str,
    db: Session,
) -> None:
    """Enforce role-based authorization for governance decision based on request's sign_off_level."""
    norm_sign_off = (sign_off_level or "SRE_MANAGER").strip().upper()

    # RG-SEC-001 / RG-GOV-001: DUAL_PERSON is strictly blocked across all users
    # No single-person administrator or superuser bypass is permitted.
    if norm_sign_off == "DUAL_PERSON":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Not authorized: DUAL_PERSON sign-off level requires multi-person approval "
                "which is currently unsupported. Single-person approval is prohibited and execution is blocked."
            ),
        )

    # RG-SEC-001 / RG-GOV-001: NONE and AUTOMATED are exclusively controlled by the policy engine.
    # Human decisions (approve or reject) are not permitted regardless of user role, tenant admin, or superuser status.
    if norm_sign_off in ["NONE", "AUTOMATED"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Not authorized: NONE and AUTOMATED governance requests are exclusively "
                "controlled by the policy engine. Human decisions are not permitted."
            ),
        )

    enforce_not_demo_viewer(
        current_user,
        db,
        detail="Not authorized: Demo viewer accounts are strictly read-only.",
    )

    # Superuser handling: platform superusers can bypass standard sign-offs (break-glass),
    # but are strictly subject to independent SecOps authorization (SECOPS_LEAD requires active SecOps role in org).
    if current_user.is_superuser and norm_sign_off != "SECOPS_LEAD":
        return

    # Deterministically resolve membership in the EXACT organization of the request
    member = (
        db.query(OrganizationMember)
        .options(joinedload(OrganizationMember.role))
        .filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == current_user.id,
        )
        .first()
    )

    if not member or not member.role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized: User has no active role in the organization associated with this governance request.",
        )

    if member.role.organization_id is not None and member.role.organization_id != organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized: Role is not valid for the organization associated with this governance request.",
        )

    role_code = (member.role.code or "").strip().lower()

    # Universal tenant admin roles (bypasses standard hierarchy, but NOT independent SECOPS_LEAD)
    if role_code in ELEVATED_ADMIN_ROLES and norm_sign_off != "SECOPS_LEAD":
        return

    # Check authorized roles for the specified sign_off_level
    authorized_roles = SIGN_OFF_ROLE_AUTHORIZATIONS.get(norm_sign_off)
    if authorized_roles is not None:
        if role_code in authorized_roles:
            return
    else:
        # Fallback for custom sign-off levels: direct code match
        if role_code == norm_sign_off.lower():
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            f"Not authorized: User role '{member.role.name or member.role.code}' has insufficient authority "
            f"for governance request requiring '{norm_sign_off}' sign-off."
        ),
    )


@router.get(
    "/requests",
    response_model=List[ApprovalRequestResponse],
    status_code=status.HTTP_200_OK,
    summary="List HITL Approval Requests",
)
def list_approval_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApprovalRequestResponse]:
    """Retrieve list of pending and historical HITL approval requests filtered by organization."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = [m.organization_id for m in current_user.memberships]

    db_reqs = db.query(GovernanceApprovalRequest).filter(
        GovernanceApprovalRequest.organization_id.in_(org_ids)
    ).all()

    return [
        ApprovalRequestResponse(
            id=r.id,
            incident_id=r.incident_id,
            service_name=r.service_name or (
                "payment-gateway" if r.incident_id == "INC-9041" else "my-checkout-service"
            ),
            remediation_plan_id=r.remediation_plan_id,
            action_title=r.action_title,
            risk_level=r.risk_level,
            sign_off_level=r.sign_off_level,
            status=r.status,
            reviewer=r.reviewer,
            justification=r.justification,
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in db_reqs
    ]


@router.post(
    "/requests/{request_id}/decision",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Approval or Rejection Decision for HITL Request",
)
async def submit_governance_decision(
    request_id: str,
    req: GovernanceDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApprovalRequestResponse:
    """Submit an explicit APPROVE or REJECT decision with SELECT FOR UPDATE transaction locking."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = [m.organization_id for m in current_user.memberships]

    decision_choice = req.decision.upper()
    if decision_choice not in ["APPROVE", "REJECT"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Decision must be either 'APPROVE' or 'REJECT'.",
        )

    # SELECT FOR UPDATE transaction locking for mutually exclusive decision state transition
    db_req = (
        db.query(GovernanceApprovalRequest)
        .with_for_update()
        .filter(
            GovernanceApprovalRequest.id == request_id,
            GovernanceApprovalRequest.organization_id.in_(org_ids),
        )
        .first()
    )

    if not db_req:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval request '{request_id}' not found.",
        )

    # Capture scalar identifiers before any rollback so post-rollback queries never trigger expired ORM reloads
    req_org_id = db_req.organization_id

    # RG-SEC-001: Enforce role-based authorization based on request's sign_off_level and exact organization
    verify_governance_decision_authorization(
        current_user=current_user,
        organization_id=req_org_id,
        sign_off_level=db_req.sign_off_level,
        db=db,
    )

    # If decision is already finalized, serialize response before rolling back so expired attributes are never reloaded
    if db_req.status in ["APPROVED", "REJECTED"]:
        finalized_response = _to_approval_response(db_req)
        db.rollback()
        return finalized_response

    from app.core.config import settings
    from app.models.incident import IncidentRecord
    from app.models.remediation import RemediationExecutionRecord, RemediationExecutionStatus
    from app.services.task_queue import QueueUnavailableException, get_task_queue_service

    queue_svc = get_task_queue_service()
    is_async = bool(getattr(settings, "ENABLE_ASYNC_WORKERS", False))

    # Fail closed before DB mutation/commit when async workers are enabled and queue is unavailable.
    if decision_choice == "APPROVE" and is_async:
        try:
            await queue_svc.verify_queue_ready()
        except QueueUnavailableException as que_err:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(que_err),
                headers={"Retry-After": "5"},
            ) from que_err

    reviewer_identity = req.reviewer or current_user.email
    if "POLICY_ENGINE" in reviewer_identity.upper():
        reviewer_identity = current_user.email

    new_status = "APPROVED" if decision_choice == "APPROVE" else "REJECTED"
    prev_req_status = db_req.status
    prev_req_reviewer = db_req.reviewer
    prev_req_justification = db_req.justification
    now = datetime.now(timezone.utc)

    # Acquire downstream locks in deterministic global order (Execution -> Incident) before mutating state
    exec_record: Optional[RemediationExecutionRecord] = None
    should_dispatch_execution = False
    if decision_choice == "APPROVE":
        exec_id = f"REM-EXEC-{db_req.incident_id.replace('INC-', '')}"
        exec_record = (
            db.query(RemediationExecutionRecord)
            .filter(
                RemediationExecutionRecord.id == exec_id,
                RemediationExecutionRecord.organization_id == req_org_id,
            )
            .with_for_update()
            .first()
        )
        if not exec_record:
            foreign_collision = (
                db.query(RemediationExecutionRecord.id)
                .filter(
                    RemediationExecutionRecord.id == exec_id,
                    RemediationExecutionRecord.organization_id != req_org_id,
                )
                .first()
            )
            if foreign_collision:
                exec_id = f"{exec_id}-{request_id.replace('REQ-APP-', '')[:6]}"
                exec_record = (
                    db.query(RemediationExecutionRecord)
                    .filter(
                        RemediationExecutionRecord.id == exec_id,
                        RemediationExecutionRecord.organization_id == req_org_id,
                    )
                    .with_for_update()
                    .first()
                )

    inc = (
        db.query(IncidentRecord)
        .filter(
            IncidentRecord.id == db_req.incident_id,
            IncidentRecord.organization_id == req_org_id,
        )
        .with_for_update()
        .first()
    )
    prev_inc_status = inc.status if inc else None
    new_inc_status: Optional[str] = None

    # Conditional transition prevents duplicate creation/enqueue under concurrent requests (PostgreSQL & SQLite)
    updated_gov_rows = (
        db.query(GovernanceApprovalRequest)
        .filter(
            GovernanceApprovalRequest.id == request_id,
            GovernanceApprovalRequest.organization_id == req_org_id,
            GovernanceApprovalRequest.status.notin_(["APPROVED", "REJECTED"]),
        )
        .update(
            {
                "status": new_status,
                "reviewer": reviewer_identity,
                "justification": req.justification,
                "updated_at": now,
            },
            synchronize_session=False,
        )
    )
    if updated_gov_rows != 1:
        db.rollback()
        latest_req = (
            db.query(GovernanceApprovalRequest)
            .filter(
                GovernanceApprovalRequest.id == request_id,
                GovernanceApprovalRequest.organization_id == req_org_id,
            )
            .first()
        )
        if latest_req and latest_req.status in ["APPROVED", "REJECTED"]:
            return _to_approval_response(latest_req)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request '{request_id}' state changed concurrently.",
        )

    if decision_choice == "APPROVE":
        if inc:
            inc.status = "EXECUTING_REMEDIATION"
            if prev_inc_status != "EXECUTING_REMEDIATION":
                new_inc_status = "EXECUTING_REMEDIATION"

        if not exec_record:
            target_svc = db_req.service_name or (inc.service_name if inc else "my-checkout-service")

            # Derive execution steps matching the approved remediation plan
            if db_req.incident_id == "INC-9041":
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
                        "name": f"Enable Ingress Rate Limiting on {target_svc}",
                        "action": "RATE_LIMIT",
                        "target": f"{target_svc}-ingress",
                        "simulated_command": f"kubectl apply -f rate-limit-policy-{target_svc}.yaml",
                    },
                    {
                        "step_number": 2,
                        "name": f"Flush Edge CDN & Micro-Cache for {target_svc}",
                        "action": "FLUSH_CACHE",
                        "target": f"{target_svc}-cdn-edge",
                        "simulated_command": f"curl -X POST https://api.cdn.provider.com/v1/purge -d '{{\"service\": \"{target_svc}\"}}'",
                    },
                    {
                        "step_number": 3,
                        "name": f"Scale Out Pod Replicas for {target_svc} (+50%)",
                        "action": "SCALE_OUT",
                        "target": f"{target_svc}-deployment",
                        "simulated_command": f"kubectl scale deployment/{target_svc} --replicas=12 -n production",
                    },
                ]

            exec_record = RemediationExecutionRecord(
                id=exec_id,
                organization_id=db_req.organization_id,
                incident_id=db_req.incident_id,
                remediation_plan_id=db_req.remediation_plan_id,
                governance_request_id=db_req.id,
                status=RemediationExecutionStatus.PENDING.value,
                current_step=0,
                total_steps=len(dyn_steps),
                step_details=dyn_steps,
                last_heartbeat=now,
            )
            db.add(exec_record)
            should_dispatch_execution = True
        elif (
            exec_record.governance_request_id == db_req.id
            and exec_record.status == RemediationExecutionStatus.FAILED.value
            and exec_record.started_at is None
            and exec_record.current_step == 0
            and (exec_record.last_error or "").startswith("Approval enqueue unavailable:")
        ):
            exec_record.status = RemediationExecutionStatus.PENDING.value
            exec_record.last_error = None
            exec_record.last_heartbeat = now
            exec_record.updated_at = now
            should_dispatch_execution = True
        elif exec_record.status in [
            RemediationExecutionStatus.PENDING.value,
            RemediationExecutionStatus.QUEUED.value,
        ]:
            should_dispatch_execution = True

    else:
        # REJECT path: never execute remediation, transition incident to ESCALATED_MANUAL_INTERVENTION
        if inc:
            inc.status = "ESCALATED_MANUAL_INTERVENTION"
            new_inc_status = "ESCALATED_MANUAL_INTERVENTION"

    # Log audit event via AuditChainService (commits approval, execution, incident, and audit atomically)
    try:
        audit_entry = AuditChainService.create_audit_entry(
            db=db,
            organization_id=db_req.organization_id,
            event_type=f"DECISION_{new_status}",
            description=f"Request {request_id} ({db_req.action_title}) was {new_status}. Justification: {req.justification}",
            actor=reviewer_identity,
            incident_id=db_req.incident_id,
        )
    except Exception:
        db.rollback()
        raise

    db.refresh(db_req)

    sse_inc_status = new_inc_status or (
        "EXECUTING_REMEDIATION"
        if decision_choice == "APPROVE" and inc
        else ("ESCALATED_MANUAL_INTERVENTION" if decision_choice == "REJECT" and inc else None)
    )

    if decision_choice == "APPROVE" and exec_record and should_dispatch_execution:
        if is_async:
            try:
                await queue_svc.enqueue_remediation_execution_job(
                    exec_record.id,
                    db_req.organization_id,
                    retry_count=exec_record.retry_count,
                )
            except QueueUnavailableException as que_err:
                compensated, comp_reason = _compensate_failed_approval_enqueue(
                    db,
                    request_id=request_id,
                    organization_id=db_req.organization_id,
                    execution_id=exec_record.id,
                    incident_id=db_req.incident_id,
                    prev_req_status=prev_req_status,
                    prev_req_reviewer=prev_req_reviewer,
                    prev_req_justification=prev_req_justification,
                    prev_inc_status=prev_inc_status,
                    new_inc_status=new_inc_status,
                    actor_email=reviewer_identity,
                    que_err=que_err,
                )
                if compensated:
                    err_detail = (
                        f"{que_err} Approval request was reverted to '{prev_req_status}' "
                        f"and execution '{exec_record.id}' marked FAILED."
                    )
                elif comp_reason == "concurrent_state_change":
                    err_detail = (
                        f"{que_err} Compensation skipped because request '{request_id}' or "
                        f"execution '{exec_record.id}' already transitioned concurrently."
                    )
                else:
                    err_detail = (
                        f"{que_err} Compensation could not be audited and was rolled back; "
                        f"execution '{exec_record.id}' remains in PENDING state pending recovery."
                    )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=err_detail,
                    headers={"Retry-After": "5"},
                ) from que_err

            await _publish_governance_decision_events(
                request_id=request_id,
                organization_id=db_req.organization_id,
                new_status=new_status,
                reviewer=reviewer_identity,
                justification=req.justification,
                audit_entry=audit_entry,
                incident_id=inc.id if inc else None,
                incident_status=sse_inc_status,
            )
        else:
            await _publish_governance_decision_events(
                request_id=request_id,
                organization_id=db_req.organization_id,
                new_status=new_status,
                reviewer=reviewer_identity,
                justification=req.justification,
                audit_entry=audit_entry,
                incident_id=inc.id if inc else None,
                incident_status=sse_inc_status,
            )
            try:
                loop = asyncio.get_running_loop()
                task = loop.create_task(
                    process_remediation_execution_closed_loop(
                        {}, exec_record.id, str(db_req.organization_id)
                    )
                )
                track_local_remediation_task(task, exec_record.id)
            except RuntimeError:
                await process_remediation_execution_closed_loop(
                    {}, exec_record.id, str(db_req.organization_id)
                )
    else:
        await _publish_governance_decision_events(
            request_id=request_id,
            organization_id=db_req.organization_id,
            new_status=new_status,
            reviewer=reviewer_identity,
            justification=req.justification,
            audit_entry=audit_entry,
            incident_id=inc.id if inc else None,
            incident_status=sse_inc_status,
        )

    return _to_approval_response(db_req)


@router.get(
    "/audit-logs",
    response_model=List[AuditEventResponse],
    status_code=status.HTTP_200_OK,
    summary="List Append-Only Audit Trail Events",
)
def list_audit_events(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AuditEventResponse]:
    """Retrieve append-only audit event log filtered strictly by organization context."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = [m.organization_id for m in current_user.memberships]

    db_events = (
        db.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id.in_(org_ids))
        .order_by(GovernanceAuditLog.timestamp.desc())
        .all()
    )

    return [
        AuditEventResponse(
            id=e.id,
            event_type=e.event_type,
            incident_id=e.incident_id,
            actor=e.actor,
            description=e.description,
            hmac_signature=e.hmac_signature,
            previous_hmac_signature=e.previous_hmac_signature,
            is_legacy=e.is_legacy,
            chain_sequence=e.chain_sequence,
            timestamp=e.timestamp.isoformat() if e.timestamp else None,
        )
        for e in db_events
    ]


@router.post(
    "/audit-logs/verify",
    response_model=AuditChainVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify Governance Audit Log Chain Integrity",
)
def verify_audit_logs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuditChainVerificationResponse:
    """Cryptographically verify the audit log chain for the authenticated user's organization."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    # Organization context derived ONLY from authenticated membership
    primary_org_id = current_user.memberships[0].organization_id
    return AuditChainService.verify_organization_chain(db=db, organization_id=primary_org_id)

