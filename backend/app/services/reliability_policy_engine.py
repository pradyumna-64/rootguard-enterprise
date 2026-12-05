"""Reliability Policy Engine Service (Sprint F5.14).

Links SLO error budget state transitions to RootGuard actions (advisory alerts, preventive guardrail proposals,
governance escalation) with cryptographic HMAC audit logging and HITL controls.
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.slo import ErrorBudgetEvaluationRecord, ReliabilityPolicyRecord, SLODefinitionRecord
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker

logger = logging.getLogger(__name__)


class ReliabilityPolicyEngine:
    """Service handling reliability policy evaluation, guardrail synthesis integration, and HMAC audit logs."""

    @staticmethod
    def evaluate_policy_triggers(
        db: Session,
        organization_id: UUID,
        eval_record: ErrorBudgetEvaluationRecord,
        slo: SLODefinitionRecord,
    ) -> Optional[ReliabilityPolicyRecord]:
        """Triggered ONLY on state transition (previous_status != budget_status)."""
        new_status = eval_record.budget_status
        prev_status = eval_record.previous_budget_status

        if new_status not in ["AT_RISK", "BREACHING", "EXHAUSTED"]:
            if prev_status in ["BREACHING", "EXHAUSTED"]:
                # Log recovery audit entry
                AuditChainService.create_audit_entry(
                    db=db,
                    organization_id=organization_id,
                    event_type="SLO_STATUS_CHANGED",
                    description=f"SLO '{slo.slo_name}' recovered from {prev_status} to {new_status}. Effective burn rate: {eval_record.effective_burn_rate}x.",
                    actor="RootGuard Reliability Engine",
                )
            return None

        action_type = "ADVISORY_ALERT"
        if new_status == "BREACHING":
            action_type = "RECOMMEND_GUARDRAIL_REVIEW"
        elif new_status == "EXHAUSTED":
            action_type = "ELEVATE_GOVERNANCE_RISK"

        # Check for existing policy proposal for this SLO & status
        existing = (
            db.query(ReliabilityPolicyRecord)
            .filter(
                ReliabilityPolicyRecord.organization_id == organization_id,
                ReliabilityPolicyRecord.slo_id == slo.id,
                ReliabilityPolicyRecord.trigger_budget_status == new_status,
            )
            .first()
        )

        now = datetime.now(timezone.utc)
        if not existing:
            policy = ReliabilityPolicyRecord(
                organization_id=organization_id,
                slo_id=slo.id,
                policy_name=f"Reliability Policy: {slo.slo_name} [{new_status}]",
                trigger_budget_status=new_status,
                action_type=action_type,
                status="PROPOSED",
                created_at=now,
                updated_at=now,
            )
            db.add(policy)
            db.commit()
            db.refresh(policy)
        else:
            policy = existing

        # Log cryptographic HMAC audit entry
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="ERROR_BUDGET_EXHAUSTED" if new_status == "EXHAUSTED" else "BURN_RATE_THRESHOLD_CROSSED",
            description=f"SLO '{slo.slo_name}' transitioned from {prev_status or 'INIT'} to {new_status}. Effective burn: {eval_record.effective_burn_rate}x. Action: {action_type}.",
            actor="RootGuard Reliability Engine",
        )

        # Trigger preventive guardrail recommendation when BREACHING or EXHAUSTED
        if new_status in ["BREACHING", "EXHAUSTED"]:
            try:
                from app.services.guardrail_service import GuardrailService
                # Create a mock incident object shell for synthesis
                class SLOMockIncident:
                    id = f"INC-SLO-{slo.id[:8]}"
                    service_name = slo.service_id or "general-service"

                GuardrailService.synthesize_guardrail_from_incident(
                    db=db,
                    organization_id=organization_id,
                    incident=SLOMockIncident(),  # type: ignore
                )
            except Exception as e:
                logger.warning(f"Failed to synthesize preventive guardrail from SLO policy: {e}")

        # Broadcast SSE event
        try:
            broker = get_distributed_broker()
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(
                    broker.publish_event(
                        RootGuardEventEnvelope(
                            eventType=RootGuardEventType.BURN_RATE_THRESHOLD_CROSSED,
                            entityType="SERVICE",
                            entityId=slo.service_id or "GENERAL",
                            organizationId=str(organization_id),
                            payload={
                                "slo_id": slo.id,
                                "slo_name": slo.slo_name,
                                "previous_status": prev_status,
                                "new_status": new_status,
                                "effective_burn_rate": eval_record.effective_burn_rate,
                                "remaining_budget_percentage": eval_record.remaining_budget_percentage,
                            },
                        )
                    )
                )
            except RuntimeError:
                pass
        except Exception as e:
            logger.warning(f"Failed to publish BURN_RATE_THRESHOLD_CROSSED SSE event: {e}")

        return policy

    @staticmethod
    def submit_policy_decision(
        db: Session,
        policy_id: str,
        organization_id: UUID,
        decision: str,
        reviewer: str = "Alex Chen (Lead SRE)",
        justification: str = "Decision submitted via RootGuard Console.",
    ) -> ReliabilityPolicyRecord:
        """Approve or reject a reliability policy proposal."""
        policy = (
            db.query(ReliabilityPolicyRecord)
            .filter(
                ReliabilityPolicyRecord.id == policy_id,
                ReliabilityPolicyRecord.organization_id == organization_id,
            )
            .first()
        )
        if not policy:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Reliability policy '{policy_id}' not found.",
            )

        new_status = "APPROVED" if decision.upper() == "APPROVE" else "REJECTED"
        policy.status = new_status
        policy.reviewer = reviewer
        policy.justification = justification
        policy.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(policy)

        # Cryptographic Audit Log
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="RELIABILITY_POLICY_DECISION_SUBMITTED",
            description=f"Reliability policy {policy_id} ({policy.policy_name}) was {new_status}. Reviewer: {reviewer}.",
            actor=reviewer,
        )

        return policy
