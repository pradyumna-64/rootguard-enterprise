"""Intelligence Correlation Service (Sprint F5.15).

Calculates deterministic bounded tenant reliability health scores, performs cycle-safe topology blast-radius analysis,
manages cross-domain entity correlations, enforces snapshot pruning, and triggers transition-based SSE emissions with HMAC audit logs.
"""

import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set, Tuple
from uuid import UUID
from sqlalchemy.orm import Session

from app.models.governance import GovernanceApprovalRequest
from app.models.incident import IncidentRecord
from app.models.intelligence import CrossDomainCorrelationRecord, ReliabilityScoreSnapshotRecord
from app.models.post_mortem import PreventiveGuardrailRecord
from app.models.project_management import BusinessFlow, Environment, Project, ServiceConnection
from app.models.slo import ErrorBudgetEvaluationRecord, SLODefinitionRecord
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.schemas.intelligence import (
    BlastRadiusEvaluationResponse,
    ReliabilityScoreOverviewResponse,
)
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker

logger = logging.getLogger(__name__)


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class IntelligenceCorrelationService:
    """Service providing composite reliability calculations, cross-domain correlations, and cycle-safe topology analysis."""

    @staticmethod
    def _compute_composite_reliability_metrics(
        db: Session,
        organization_id: UUID,
    ) -> Tuple[datetime, Dict[str, float | int]]:
        """Read-only deterministic computation of composite tenant reliability metrics."""
        now = datetime.now(timezone.utc)

        # 1. Fetch latest SLO evaluations per active SLO for tenant
        slos = (
            db.query(SLODefinitionRecord)
            .filter(
                SLODefinitionRecord.organization_id == organization_id,
                SLODefinitionRecord.status == "ACTIVE",
            )
            .all()
        )

        healthy_cnt = 0
        at_risk_cnt = 0
        breaching_cnt = 0
        exhausted_cnt = 0

        for slo in slos:
            latest_eval = (
                db.query(ErrorBudgetEvaluationRecord)
                .filter(
                    ErrorBudgetEvaluationRecord.slo_id == slo.id,
                    ErrorBudgetEvaluationRecord.organization_id == organization_id,
                )
                .order_by(ErrorBudgetEvaluationRecord.evaluated_at.desc())
                .first()
            )
            if latest_eval:
                st = latest_eval.budget_status
                if st == "HEALTHY":
                    healthy_cnt += 1
                elif st == "AT_RISK":
                    at_risk_cnt += 1
                elif st == "BREACHING":
                    breaching_cnt += 1
                elif st == "EXHAUSTED":
                    exhausted_cnt += 1

        # 2. Fetch active incidents (unresolved)
        active_incidents = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.organization_id == organization_id,
                IncidentRecord.status != "RESOLVED",
            )
            .all()
        )
        active_incident_count = len(active_incidents)

        minor_inc = 0
        major_inc = 0
        critical_inc = 0
        for inc in active_incidents:
            sev = (inc.severity or "MINOR").upper()
            if sev in ["CRITICAL", "HIGH"]:
                critical_inc += 1
            elif sev == "MAJOR":
                major_inc += 1
            else:
                minor_inc += 1

        # 3. Fetch active guardrails & pending governance
        active_guardrail_count = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.organization_id == organization_id,
                PreventiveGuardrailRecord.status == "ACTIVE",
            )
            .count()
        )

        pending_governance_count = (
            db.query(GovernanceApprovalRequest)
            .filter(
                GovernanceApprovalRequest.organization_id == organization_id,
                GovernanceApprovalRequest.status == "PENDING",
            )
            .count()
        )

        # 4. Deterministic Bounded Score Math
        w_slo = (15.0 * at_risk_cnt) + (30.0 * breaching_cnt) + (50.0 * exhausted_cnt)
        w_inc = (10.0 * minor_inc) + (25.0 * major_inc) + (45.0 * critical_inc)
        b_gr = min(15.0, 3.0 * active_guardrail_count)

        raw_score = 100.0 - w_slo - w_inc + b_gr
        composite_score = max(0.0, min(100.0, round(raw_score, 2)))

        return now, {
            "composite_score": composite_score,
            "healthy_slo_count": healthy_cnt,
            "at_risk_slo_count": at_risk_cnt,
            "breaching_slo_count": breaching_cnt,
            "exhausted_slo_count": exhausted_cnt,
            "active_incident_count": active_incident_count,
            "pending_governance_count": pending_governance_count,
            "active_guardrail_count": active_guardrail_count,
        }

    @staticmethod
    def get_composite_reliability_overview_readonly(
        db: Session,
        organization_id: UUID,
    ) -> ReliabilityScoreOverviewResponse:
        """Return persisted snapshot if available, else compute overview strictly read-only without DB/audit/SSE writes."""
        latest_snap = (
            db.query(ReliabilityScoreSnapshotRecord)
            .filter(ReliabilityScoreSnapshotRecord.organization_id == organization_id)
            .order_by(ReliabilityScoreSnapshotRecord.evaluated_at.desc())
            .first()
        )
        if latest_snap is not None:
            return ReliabilityScoreOverviewResponse(
                organization_id=str(latest_snap.organization_id),
                composite_score=latest_snap.composite_score,
                healthy_slo_count=latest_snap.healthy_slo_count,
                at_risk_slo_count=latest_snap.at_risk_slo_count,
                breaching_slo_count=latest_snap.breaching_slo_count,
                exhausted_slo_count=latest_snap.exhausted_slo_count,
                active_incident_count=latest_snap.active_incident_count,
                pending_governance_count=latest_snap.pending_governance_count,
                active_guardrail_count=latest_snap.active_guardrail_count,
                evaluated_at=latest_snap.evaluated_at.isoformat() if latest_snap.evaluated_at else "",
            )

        now, metrics = IntelligenceCorrelationService._compute_composite_reliability_metrics(
            db=db,
            organization_id=organization_id,
        )
        return ReliabilityScoreOverviewResponse(
            organization_id=str(organization_id),
            composite_score=float(metrics["composite_score"]),
            healthy_slo_count=int(metrics["healthy_slo_count"]),
            at_risk_slo_count=int(metrics["at_risk_slo_count"]),
            breaching_slo_count=int(metrics["breaching_slo_count"]),
            exhausted_slo_count=int(metrics["exhausted_slo_count"]),
            active_incident_count=int(metrics["active_incident_count"]),
            pending_governance_count=int(metrics["pending_governance_count"]),
            active_guardrail_count=int(metrics["active_guardrail_count"]),
            evaluated_at=now.isoformat(),
        )

    @staticmethod
    def calculate_composite_reliability_score(
        db: Session,
        organization_id: UUID,
    ) -> ReliabilityScoreSnapshotRecord:
        """Calculate deterministic composite tenant reliability score bounded to [0.0, 100.0]."""
        now, metrics = IntelligenceCorrelationService._compute_composite_reliability_metrics(
            db=db,
            organization_id=organization_id,
        )
        composite_score = float(metrics["composite_score"])
        healthy_cnt = int(metrics["healthy_slo_count"])
        at_risk_cnt = int(metrics["at_risk_slo_count"])
        breaching_cnt = int(metrics["breaching_slo_count"])
        exhausted_cnt = int(metrics["exhausted_slo_count"])
        active_incident_count = int(metrics["active_incident_count"])
        pending_governance_count = int(metrics["pending_governance_count"])
        active_guardrail_count = int(metrics["active_guardrail_count"])

        # 5. Snapshot Pruning & Deduplication Check (5-min window or >= 1.0 point change)
        latest_snap = (
            db.query(ReliabilityScoreSnapshotRecord)
            .filter(ReliabilityScoreSnapshotRecord.organization_id == organization_id)
            .order_by(ReliabilityScoreSnapshotRecord.evaluated_at.desc())
            .first()
        )

        should_create = True
        if latest_snap:
            eval_time = _to_utc(latest_snap.evaluated_at)
            time_diff = now - eval_time if eval_time else timedelta(days=1)
            score_diff = abs(latest_snap.composite_score - composite_score)
            if time_diff < timedelta(minutes=5) and score_diff < 1.0:
                should_create = False

        if not should_create and latest_snap:
            return latest_snap

        snapshot = ReliabilityScoreSnapshotRecord(
            organization_id=organization_id,
            composite_score=composite_score,
            healthy_slo_count=healthy_cnt,
            at_risk_slo_count=at_risk_cnt,
            breaching_slo_count=breaching_cnt,
            exhausted_slo_count=exhausted_cnt,
            active_incident_count=active_incident_count,
            pending_governance_count=pending_governance_count,
            active_guardrail_count=active_guardrail_count,
            evaluated_at=now,
        )
        db.add(snapshot)
        db.commit()
        db.refresh(snapshot)

        # 6. Cryptographic Audit Log & Transition SSE Event
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="RELIABILITY_SCORE_UPDATED",
            description=f"Evaluated tenant reliability score: {composite_score}/100.0 (SLOs: {healthy_cnt} H, {breaching_cnt} B, {exhausted_cnt} E).",
            actor="RootGuard Reliability Engine",
        )

        try:
            broker = get_distributed_broker()
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(
                    broker.publish_event(
                        RootGuardEventEnvelope(
                            eventType=RootGuardEventType.RELIABILITY_SCORE_UPDATED,
                            entityType="ORGANIZATION",
                            entityId=str(organization_id),
                            organizationId=str(organization_id),
                            payload={
                                "composite_score": composite_score,
                                "active_incident_count": active_incident_count,
                                "active_guardrail_count": active_guardrail_count,
                            },
                        )
                    )
                )
            except RuntimeError:
                pass
        except Exception as e:
            logger.warning(f"Failed to publish RELIABILITY_SCORE_UPDATED SSE event: {e}")

        return snapshot

    @staticmethod
    def detect_cross_domain_correlations(
        db: Session,
        organization_id: UUID,
    ) -> List[CrossDomainCorrelationRecord]:
        """Detect and idempotently record links between breaching SLOs, incidents, and guardrails."""
        correlations: List[CrossDomainCorrelationRecord] = []

        # Find breaching/exhausted SLOs
        breaching_evals = (
            db.query(ErrorBudgetEvaluationRecord)
            .filter(
                ErrorBudgetEvaluationRecord.organization_id == organization_id,
                ErrorBudgetEvaluationRecord.budget_status.in_(["BREACHING", "EXHAUSTED"]),
            )
            .all()
        )

        # Find active incidents
        active_incidents = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.organization_id == organization_id,
                IncidentRecord.status != "RESOLVED",
            )
            .all()
        )

        # Find active guardrails
        active_guardrails = (
            db.query(PreventiveGuardrailRecord)
            .filter(
                PreventiveGuardrailRecord.organization_id == organization_id,
                PreventiveGuardrailRecord.status == "ACTIVE",
            )
            .all()
        )

        now = datetime.now(timezone.utc)
        for e in breaching_evals:
            for inc in active_incidents:
                # Correlation matching logic (e.g. matching service or organization scope)
                existing = (
                    db.query(CrossDomainCorrelationRecord)
                    .filter(
                        CrossDomainCorrelationRecord.organization_id == organization_id,
                        CrossDomainCorrelationRecord.slo_id == e.slo_id,
                        CrossDomainCorrelationRecord.incident_id == inc.id,
                        CrossDomainCorrelationRecord.correlation_type == "SLO_INCIDENT_LINK",
                    )
                    .first()
                )
                if not existing:
                    cdc = CrossDomainCorrelationRecord(
                        organization_id=organization_id,
                        slo_id=e.slo_id,
                        incident_id=inc.id,
                        correlation_type="SLO_INCIDENT_LINK",
                        confidence_score=0.95,
                        created_at=now,
                    )
                    db.add(cdc)
                    try:
                        db.commit()
                        db.refresh(cdc)
                        correlations.append(cdc)
                    except Exception:
                        db.rollback()

            for gr in active_guardrails:
                existing = (
                    db.query(CrossDomainCorrelationRecord)
                    .filter(
                        CrossDomainCorrelationRecord.organization_id == organization_id,
                        CrossDomainCorrelationRecord.slo_id == e.slo_id,
                        CrossDomainCorrelationRecord.guardrail_id == gr.id,
                        CrossDomainCorrelationRecord.correlation_type == "SLO_GUARDRAIL_DEFENSE",
                    )
                    .first()
                )
                if not existing:
                    cdc = CrossDomainCorrelationRecord(
                        organization_id=organization_id,
                        slo_id=e.slo_id,
                        guardrail_id=gr.id,
                        correlation_type="SLO_GUARDRAIL_DEFENSE",
                        confidence_score=0.90,
                        created_at=now,
                    )
                    db.add(cdc)
                    try:
                        db.commit()
                        db.refresh(cdc)
                        correlations.append(cdc)
                    except Exception:
                        db.rollback()

        return IntelligenceCorrelationService.list_persisted_correlations(
            db=db,
            organization_id=organization_id,
        )

    @staticmethod
    def list_persisted_correlations(
        db: Session,
        organization_id: UUID,
    ) -> List[CrossDomainCorrelationRecord]:
        """Retrieve already-persisted cross-domain correlations for an organization without creating rows."""
        return (
            db.query(CrossDomainCorrelationRecord)
            .filter(CrossDomainCorrelationRecord.organization_id == organization_id)
            .all()
        )

    @staticmethod
    def evaluate_blast_radius(
        db: Session,
        organization_id: UUID,
    ) -> BlastRadiusEvaluationResponse:
        """Cycle-safe BFS topology traversal calculating downstream impact index for active incidents/SLOs."""
        active_incidents = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.organization_id == organization_id,
                IncidentRecord.status != "RESOLVED",
            )
            .all()
        )

        affected_services: Set[str] = set()
        seed_nodes: Set[str] = set()
        for inc in active_incidents:
            service_id_val = getattr(inc, "service_id", None)
            service_name_val = getattr(inc, "service_name", None)
            if service_name_val:
                affected_services.add(str(service_name_val))
            elif service_id_val:
                affected_services.add(str(service_id_val))

            if service_id_val:
                seed_nodes.add(str(service_id_val))
            elif service_name_val:
                seed_nodes.add(str(service_name_val))

        if not affected_services:
            affected_services.add("general-service")
            seed_nodes.add("general-service")

        # Fetch topology connections strictly scoped to the authorized organization via BusinessFlow -> Environment -> Project
        connections = (
            db.query(ServiceConnection)
            .join(BusinessFlow, ServiceConnection.business_flow_id == BusinessFlow.id)
            .join(Environment, BusinessFlow.environment_id == Environment.id)
            .join(Project, Environment.project_id == Project.id)
            .filter(Project.organization_id == organization_id)
            .all()
        )

        # Adjacency list: source_service_id -> target_service_id
        adj: Dict[str, List[str]] = {}
        for conn in connections:
            adj.setdefault(str(conn.source_service_id), []).append(str(conn.target_service_id))

        # Cycle-safe BFS
        direct_downstream: Set[str] = set()
        indirect_downstream: Set[str] = set()

        visited_nodes: Set[str] = set()
        queue = deque([(svc, 0) for svc in seed_nodes])

        while queue:
            curr_svc, depth = queue.popleft()
            if curr_svc in visited_nodes:
                continue
            visited_nodes.add(curr_svc)

            if depth == 1:
                direct_downstream.add(curr_svc)
            elif depth > 1:
                indirect_downstream.add(curr_svc)

            for neighbor in adj.get(curr_svc, []):
                if neighbor not in visited_nodes:
                    queue.append((neighbor, depth + 1))

        blast_index = round(len(direct_downstream) + (0.5 * len(indirect_downstream)), 2)

        return BlastRadiusEvaluationResponse(
            organization_id=str(organization_id),
            affected_services=list(affected_services),
            direct_downstream_count=len(direct_downstream),
            indirect_downstream_count=len(indirect_downstream),
            blast_radius_index=blast_index,
            evaluated_at=datetime.now(timezone.utc).isoformat(),
        )
