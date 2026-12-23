"""Governance & Policy Audit API Routes (Sprint F5.8)."""

from datetime import datetime, timezone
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

    # RG-SEC-001: Enforce role-based authorization based on request's sign_off_level and exact organization
    verify_governance_decision_authorization(
        current_user=current_user,
        organization_id=db_req.organization_id,
        sign_off_level=db_req.sign_off_level,
        db=db,
    )

    # If decision is already finalized, return deterministic response without double-execution or duplicate audit logs
    if db_req.status in ["APPROVED", "REJECTED"]:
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

    reviewer_identity = req.reviewer or current_user.email
    if "POLICY_ENGINE" in reviewer_identity.upper():
        reviewer_identity = current_user.email

    new_status = "APPROVED" if decision_choice == "APPROVE" else "REJECTED"
    db_req.status = new_status
    db_req.reviewer = reviewer_identity
    db_req.justification = req.justification

    # Update associated Incident status and handle execution enqueueing
    from app.models.incident import IncidentRecord
    from app.models.remediation import RemediationExecutionRecord

    inc = db.query(IncidentRecord).filter(IncidentRecord.id == db_req.incident_id).first()

    exec_record = None
    if decision_choice == "APPROVE":
        if inc:
            inc.status = "EXECUTING_REMEDIATION"

        exec_id = f"REM-EXEC-{db_req.incident_id.replace('INC-', '')}"
        exec_record = db.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == exec_id).first()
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
                status="PENDING",
                current_step=0,
                total_steps=len(dyn_steps),
                step_details=dyn_steps,
            )
            db.add(exec_record)

    else:
        # REJECT path: never execute remediation, transition incident to ESCALATED_MANUAL_INTERVENTION
        if inc:
            inc.status = "ESCALATED_MANUAL_INTERVENTION"

    # Log audit event via AuditChainService
    audit_entry = AuditChainService.create_audit_entry(
        db=db,
        organization_id=db_req.organization_id,
        event_type=f"DECISION_{new_status}",
        description=f"Request {request_id} ({db_req.action_title}) was {new_status}. Justification: {req.justification}",
        actor=req.reviewer or current_user.email,
        incident_id=db_req.incident_id,
    )
    db.refresh(db_req)

    # Publish real-time operational state events
    try:
        import asyncio
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        await pub.publish_event(
            RootGuardEventEnvelope(
                eventType=RootGuardEventType.GOVERNANCE_DECISION_SUBMITTED,
                entityType="GOVERNANCE_REQUEST",
                entityId=request_id,
                organizationId=str(db_req.organization_id),
                payload={
                    "request_id": request_id,
                    "status": new_status,
                    "reviewer": req.reviewer or current_user.email,
                    "justification": req.justification,
                },
            )
        )
        await pub.publish_event(
            RootGuardEventEnvelope(
                eventType=RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED,
                entityType="AUDIT_LOG",
                entityId=str(audit_entry.id),
                organizationId=str(db_req.organization_id),
                payload={
                    "audit_id": str(audit_entry.id),
                    "incident_id": db_req.incident_id,
                    "event_type": audit_entry.event_type,
                    "actor": audit_entry.actor,
                },
            )
        )
        if decision_choice == "APPROVE" and inc:
            await pub.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                    entityType="INCIDENT",
                    entityId=inc.id,
                    organizationId=str(db_req.organization_id),
                    payload={"incident_id": inc.id, "status": "EXECUTING_REMEDIATION"},
                )
            )
        elif decision_choice == "REJECT" and inc:
            await pub.publish_event(
                RootGuardEventEnvelope(
                    eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
                    entityType="INCIDENT",
                    entityId=inc.id,
                    organizationId=str(db_req.organization_id),
                    payload={"incident_id": inc.id, "status": "ESCALATED_MANUAL_INTERVENTION"},
                )
            )
    except Exception:
        pass

    # Trigger background worker execution if APPROVED
    if decision_choice == "APPROVE" and exec_record:
        from app.core.config import settings
        from app.services.task_queue import QueueUnavailableException, get_task_queue_service

        queue_svc = get_task_queue_service()
        is_async = getattr(settings, "ENABLE_ASYNC_WORKERS", False)

        if is_async:
            try:
                await queue_svc.enqueue_remediation_execution_job(
                    exec_record.id, db_req.organization_id
                )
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
                        {}, exec_record.id, str(db_req.organization_id)
                    )
                )
                track_local_remediation_task(task, exec_record.id)
            except RuntimeError:
                await process_remediation_execution_closed_loop(
                    {}, exec_record.id, str(db_req.organization_id)
                )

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

