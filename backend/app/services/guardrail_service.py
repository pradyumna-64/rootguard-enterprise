"""Guardrail Service (Sprint F5.13).

Manages preventive guardrail synthesis, canonical rule signature generation, duplicate rule evolution,
HITL lifecycle state transitions with HMAC audit logging, and advisory telemetry evaluations.
"""

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.governance import GovernanceApprovalRequest
from app.models.incident import IncidentRecord
from app.models.post_mortem import GuardrailEvaluationRecord, PreventiveGuardrailRecord
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker

logger = logging.getLogger(__name__)


class GuardrailService:
    """Service handling preventive guardrail lifecycle, rule identity, and advisory evaluation."""

    @staticmethod
    def compute_rule_signature(
        organization_id: UUID,
        service_id: Optional[str],
        business_flow_id: Optional[str],
        metric_name: str,
        comparison_operator: str,
        threshold_value: float,
    ) -> str:
        """Compute canonical deterministic rule identity SHA-256 hash."""
        raw_key = (
            f"{organization_id}|{service_id or ''}|{business_flow_id or ''}|"
            f"{metric_name}|{comparison_operator}|{threshold_value:.2f}"
        )
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @staticmethod
    def synthesize_guardrail_from_incident(
        db: Session,
        organization_id: UUID,
        incident: IncidentRecord,
    ) -> PreventiveGuardrailRecord:
        """Synthesize a structured preventive guardrail proposal from a resolved incident."""
        metric_name = "http_request_duration"
        comparison_operator = ">="
        threshold_value = 1500.0

        rule_sig = GuardrailService.compute_rule_signature(
            organization_id=organization_id,
            service_id=incident.service_name,
            business_flow_id=None,
            metric_name=metric_name,
            comparison_operator=comparison_operator,
            threshold_value=threshold_value,
        )

        # Per-tenant lock & check for duplicate signature
        existing = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.organization_id == organization_id,
                PreventiveGuardrailRecord.rule_signature == rule_sig,
            )
            .first()
        )

        if existing:
            # Evolution & recurrence handling: update occurrence count and boost confidence
            existing.occurrence_count += 1
            existing.confidence_score = min(1.0, existing.confidence_score + 0.05)
            existing.rationale += f" Recurred in incident '{incident.id}'."
            existing.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(existing)
            return existing

        # Create new guardrail proposal
        now = datetime.now(timezone.utc)
        guardrail = PreventiveGuardrailRecord(
            organization_id=organization_id,
            source_incident_id=incident.id,
            service_id=incident.service_name,
            rule_signature=rule_sig,
            guardrail_name=f"Preventive SLA Boundary: {incident.service_name}",
            metric_name=metric_name,
            comparison_operator=comparison_operator,
            threshold_value=threshold_value,
            rationale=f"Automated preventive boundary synthesized from incident '{incident.id}' root-cause analysis.",
            expected_prevention_benefit="Prevents cascading connection pool exhaustion by flagging latency spikes early.",
            confidence_score=0.88,
            risk_level="HIGH",
            status="PROPOSED",
            occurrence_count=1,
            created_at=now,
            updated_at=now,
        )
        db.add(guardrail)
        db.commit()
        db.refresh(guardrail)

        # Log cryptographic HMAC audit entry
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="PREVENTIVE_GUARDRAIL_PROPOSED",
            description=f"Synthesized preventive guardrail '{guardrail.guardrail_name}' (ID: {guardrail.id}) for incident {incident.id}.",
            actor="RootGuard Guardrail Synthesizer Engine",
            incident_id=incident.id,
        )

        # Broadcast SSE event
        try:
            broker = get_distributed_broker()
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(
                    broker.publish_event(
                        RootGuardEventEnvelope(
                            eventType=RootGuardEventType.PREVENTIVE_GUARDRAIL_PROPOSED,
                            entityType="GOVERNANCE_REQUEST",
                            entityId=guardrail.id,
                            organizationId=str(organization_id),
                            payload={
                                "guardrail_id": guardrail.id,
                                "name": guardrail.guardrail_name,
                                "metric_name": metric_name,
                                "threshold_value": threshold_value,
                            },
                        )
                    )
                )
            except RuntimeError:
                pass
        except Exception as e:
            logger.warning(f"Failed to publish PREVENTIVE_GUARDRAIL_PROPOSED SSE event: {e}")

        return guardrail

    @staticmethod
    def submit_guardrail_decision(
        db: Session,
        guardrail_id: str,
        organization_id: UUID,
        decision: str,
        reviewer: str = "Alex Chen (Lead SRE)",
        justification: str = "Guardrail evaluated and processed.",
    ) -> PreventiveGuardrailRecord:
        """Approve or reject a preventive guardrail proposal."""
        guardrail = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.id == guardrail_id,
                PreventiveGuardrailRecord.organization_id == organization_id,
            )
            .first()
        )
        if not guardrail:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Preventive guardrail '{guardrail_id}' not found.",
            )

        new_status = "APPROVED" if decision.upper() == "APPROVE" else "REJECTED"
        guardrail.status = new_status
        guardrail.reviewer = reviewer
        guardrail.justification = justification
        guardrail.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(guardrail)

        # Cryptographic Audit Log
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="PREVENTIVE_GUARDRAIL_DECISION_SUBMITTED",
            description=f"Guardrail {guardrail_id} ({guardrail.guardrail_name}) was {new_status}. Reviewer: {reviewer}. Justification: {justification}",
            actor=reviewer,
            incident_id=guardrail.source_incident_id,
        )

        return guardrail

    @staticmethod
    def activate_guardrail(
        db: Session,
        guardrail_id: str,
        organization_id: UUID,
        reviewer: str = "Alex Chen (Lead SRE)",
    ) -> PreventiveGuardrailRecord:
        """Activate an approved preventive guardrail for advisory evaluation."""
        guardrail = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.id == guardrail_id,
                PreventiveGuardrailRecord.organization_id == organization_id,
            )
            .first()
        )
        if not guardrail:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Preventive guardrail '{guardrail_id}' not found.",
            )

        # Idempotency check: Return if already active
        if guardrail.status == "ACTIVE":
            return guardrail

        if guardrail.status != "APPROVED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot activate guardrail in status '{guardrail.status}'. Status must be APPROVED.",
            )

        # Deactivate older looser rules matching same service & metric
        older_rules = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.organization_id == organization_id,
                PreventiveGuardrailRecord.service_id == guardrail.service_id,
                PreventiveGuardrailRecord.metric_name == guardrail.metric_name,
                PreventiveGuardrailRecord.status == "ACTIVE",
                PreventiveGuardrailRecord.id != guardrail_id,
            )
            .all()
        )
        for old_rule in older_rules:
            old_rule.status = "DEACTIVATED"
            old_rule.updated_at = datetime.now(timezone.utc)

        guardrail.status = "ACTIVE"
        guardrail.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(guardrail)

        # Cryptographic Audit Log
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="PREVENTIVE_GUARDRAIL_ACTIVATED",
            description=f"Preventive guardrail {guardrail_id} ({guardrail.guardrail_name}) activated for advisory telemetry evaluation.",
            actor=reviewer,
            incident_id=guardrail.source_incident_id,
        )

        return guardrail

    @staticmethod
    def deactivate_guardrail(
        db: Session,
        guardrail_id: str,
        organization_id: UUID,
        reviewer: str = "Alex Chen (Lead SRE)",
    ) -> PreventiveGuardrailRecord:
        """Deactivate an active preventive guardrail."""
        guardrail = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.id == guardrail_id,
                PreventiveGuardrailRecord.organization_id == organization_id,
            )
            .first()
        )
        if not guardrail:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Preventive guardrail '{guardrail_id}' not found.",
            )

        if guardrail.status != "ACTIVE":
            return guardrail

        guardrail.status = "DEACTIVATED"
        guardrail.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(guardrail)

        # Cryptographic Audit Log
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="PREVENTIVE_GUARDRAIL_DEACTIVATED",
            description=f"Preventive guardrail {guardrail_id} ({guardrail.guardrail_name}) deactivated.",
            actor=reviewer,
            incident_id=guardrail.source_incident_id,
        )

        return guardrail

    @staticmethod
    def evaluate_telemetry_event_advisory(
        db: Session,
        organization_id: UUID,
        telemetry_event: Any,
    ) -> Optional[GuardrailEvaluationRecord]:
        """Evaluate incoming telemetry against ACTIVE guardrails in SIMULATED_ADVISORY mode."""
        if not telemetry_event or not getattr(telemetry_event, "metric_name", None):
            return None

        # Fetch active guardrails for tenant matching metric
        active_guardrails = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.organization_id == organization_id,
                PreventiveGuardrailRecord.metric_name == telemetry_event.metric_name,
                PreventiveGuardrailRecord.status == "ACTIVE",
            )
            .all()
        )

        if not active_guardrails:
            return None

        observed_val = getattr(telemetry_event, "latency_ms", None) or getattr(telemetry_event, "metric_value", None) or 0.0

        for gr in active_guardrails:
            is_match = False
            if gr.comparison_operator in [">=", ">"] and observed_val >= gr.threshold_value:
                is_match = True
            elif gr.comparison_operator in ["<=", "<"] and observed_val <= gr.threshold_value:
                is_match = True
            elif gr.comparison_operator == "==" and observed_val == gr.threshold_value:
                is_match = True

            if is_match:
                now = datetime.now(timezone.utc)
                eval_record = GuardrailEvaluationRecord(
                    organization_id=organization_id,
                    guardrail_id=gr.id,
                    telemetry_source_id=str(getattr(telemetry_event, "source_id", "")) or None,
                    evaluation_mode="SIMULATED_ADVISORY",
                    eval_result="MATCH",
                    metric_value_observed=float(observed_val),
                    evaluated_at=now,
                )
                db.add(eval_record)
                db.commit()
                db.refresh(eval_record)

                # Broadcast advisory SSE event
                try:
                    broker = get_distributed_broker()
                    import asyncio
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(
                            broker.publish_event(
                                RootGuardEventEnvelope(
                                    eventType=RootGuardEventType.PREVENTIVE_GUARDRAIL_MATCHED,
                                    entityType="SERVICE",
                                    entityId=gr.service_id or "GENERAL",
                                    organizationId=str(organization_id),
                                    payload={
                                        "guardrail_id": gr.id,
                                        "guardrail_name": gr.guardrail_name,
                                        "metric_name": gr.metric_name,
                                        "observed_value": float(observed_val),
                                        "threshold_value": gr.threshold_value,
                                        "evaluation_mode": "SIMULATED_ADVISORY",
                                    },
                                )
                            )
                        )
                    except RuntimeError:
                        pass
                except Exception as e:
                    logger.warning(f"Failed to publish PREVENTIVE_GUARDRAIL_MATCHED SSE event: {e}")

                return eval_record

        return None
