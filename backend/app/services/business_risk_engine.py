"""Business Risk Engine Service (Sprint 4.2.4).

Terminal processing stage of the Business Flow Intelligence Engine (BFIE).
Calculates deterministic BusinessRiskScore (0.0 to 100.0), maps business capabilities,
assigns business priorities (P1-P4), determines escalation tiers, and tracks risk trends.
"""

import logging
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.project_management import Service
from app.repositories.project_management import ServiceRepository
from app.schemas.telemetry import (
    BusinessFlowContext,
    BusinessRiskContext,
    BusinessRiskLevel,
    ImpactContext,
    RecommendedEscalationLevel,
    RiskContributor,
    RiskScoreBreakdown,
    RiskTrend,
    ServiceHealthContext,
)

logger = logging.getLogger(__name__)


# Default capability registry mapping lowercased service names to strategic business capabilities
DEFAULT_CAPABILITY_MAP: Dict[str, List[str]] = {
    "checkout": ["Customer Checkout", "Order Processing", "Revenue Generation"],
    "payment": ["Payment Authorization", "Financial Transactions", "Revenue Settlement"],
    "customer": ["User Authentication", "Customer Profile Management", "User Access Control"],
    "inventory": ["Stock Allocation", "Warehouse Order Fulfillment", "Supply Chain Operations"],
    "notification": ["Customer Order Alerts", "Transactional Email Dispatch"],
    "api gateway": ["API Traffic Routing", "System Ingress Security", "Customer Access Portal"],
    "frontend": ["Customer UI Web App", "Storefront Navigation", "User Experience"],
}


class BusinessRiskEngineService:
    """Core Business Risk Engine Service for deterministic enterprise risk evaluation."""

    # Thread-safe in-memory ring buffer for 5-minute historical risk score tracking
    # Dict[service_id, deque[(timestamp_epoch, risk_score)]]
    _risk_history: Dict[UUID, deque] = {}
    _history_lock = threading.RLock()
    HISTORY_WINDOW_SECONDS: float = 300.0  # 5 minutes

    def __init__(self):
        pass

    @classmethod
    def clear_history(cls) -> None:
        """Clear historical risk score accumulators (used in testing & reset)."""
        with cls._history_lock:
            cls._risk_history.clear()

    def evaluate_business_risk(
        self,
        db: Session,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
        impact_context: ImpactContext,
    ) -> Tuple[BusinessRiskContext, RiskScoreBreakdown]:
        """Evaluate business risk score, classification, capability impact, and escalation tier."""

        now_dt = datetime.now(timezone.utc)
        now_epoch = time.time()
        eval_id = uuid.uuid4()

        # 1. Resolve Business Capabilities (3-tier hierarchy + fallback)
        affected_capabilities = self._resolve_business_capabilities(db, flow_context, impact_context)

        # If HEALTHY, emit zero-risk context immediately
        if impact_context.blast_radius_score == 0.0 or health_context.health_score >= 99.9:
            return self._build_zero_risk_context(
                eval_id, flow_context, health_context, impact_context, affected_capabilities, now_dt
            )

        # 2. Risk Score Multiplier Calculation
        crit_weight = self._get_criticality_weight(flow_context.node_criticality)
        entry_factor = 1.30 if impact_context.entry_point_impacted else 1.00

        n_flows = max(1, len(impact_context.affected_flow_ids))
        multi_flow_factor = 1.00 + 0.20 * (min(5, n_flows) - 1)

        sla_penalty_factor = 1.00
        if health_context.sla_status == "VIOLATED":
            sla_penalty_factor = 1.25
        elif health_context.sla_status == "WARNING":
            sla_penalty_factor = 1.10

        # Raw & Clipped Risk Score Formula
        raw_risk_score = (
            impact_context.blast_radius_score
            * crit_weight
            * entry_factor
            * multi_flow_factor
            * sla_penalty_factor
        )
        final_risk_score = max(0.0, min(100.0, raw_risk_score))

        # 3. Risk Level & Priority Assignment
        risk_level, business_priority = self._classify_risk_and_priority(final_risk_score)

        # 4. Customer & Operational Impact Levels
        cust_impact, op_impact = self._determine_impact_levels(
            final_risk_score, impact_context.entry_point_impacted
        )

        # 5. Escalation Tier Determination with Priority Overrides
        escalation_level = self._determine_escalation(
            final_risk_score,
            impact_context.entry_point_impacted,
            health_context.health_status,
            health_context.sla_status,
            flow_context.node_criticality,
        )

        # 6. Structured Risk Contributors
        contributors = self._build_risk_contributors(
            impact_context.blast_radius_score,
            crit_weight,
            entry_factor,
            multi_flow_factor,
            sla_penalty_factor,
            impact_context.entry_point_impacted,
        )

        # 7. Snapshot & Trend Evaluation
        risk_trend, risk_delta_5m = self._update_and_calculate_trend(
            flow_context.service_id, final_risk_score, now_epoch
        )

        breakdown = RiskScoreBreakdown(
            blast_radius_score=impact_context.blast_radius_score,
            criticality_weight=crit_weight,
            entry_point_factor=entry_factor,
            multi_flow_factor=multi_flow_factor,
            sla_penalty_factor=sla_penalty_factor,
            raw_unclipped_risk_score=round(raw_risk_score, 2),
            final_clipped_risk_score=round(final_risk_score, 2),
        )

        risk_ctx = BusinessRiskContext(
            evaluation_id=eval_id,
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            health_status=health_context.health_status,
            health_score=health_context.health_score,
            impact_severity=impact_context.impact_severity.value if hasattr(impact_context.impact_severity, "value") else str(impact_context.impact_severity),
            blast_radius_score=impact_context.blast_radius_score,
            business_risk_score=round(final_risk_score, 2),
            business_risk_level=risk_level,
            business_priority=business_priority,
            affected_business_capabilities=affected_capabilities,
            customer_impact_level=cust_impact,
            operational_impact_level=op_impact,
            risk_contributors=contributors,
            recommended_escalation_level=escalation_level,
            risk_trend=risk_trend,
            risk_delta_5m=round(risk_delta_5m, 2),
            evaluated_at=now_dt,
        )

        return risk_ctx, breakdown

    def _resolve_business_capabilities(
        self,
        db: Session,
        flow_context: BusinessFlowContext,
        impact_context: ImpactContext,
    ) -> List[str]:
        """Resolve business capabilities via 3-tier hierarchy + fallback."""
        capabilities: List[str] = []

        # Tier 1: Check node metadata in graph_layout_json (via flow_context if passed)
        # Tier 2: Check Service entity in database
        svc_repo = ServiceRepository(db)
        svc: Optional[Service] = svc_repo.get_by_id(flow_context.service_id)
        if svc and getattr(svc, "capabilities", None):
            caps_raw = getattr(svc, "capabilities")
            if isinstance(caps_raw, list):
                capabilities.extend([str(c) for c in caps_raw if str(c) not in capabilities])

        # Tier 3: Default capability map lookup by service name keywords
        svc_name_lower = flow_context.service_name.lower()
        for key, cap_list in DEFAULT_CAPABILITY_MAP.items():
            if key in svc_name_lower:
                for c in cap_list:
                    if c not in capabilities:
                        capabilities.append(c)

        # Also check downstream impacted service names for multi-service cascade capabilities
        for d_name in impact_context.impacted_downstream_service_names:
            d_lower = d_name.lower()
            for key, cap_list in DEFAULT_CAPABILITY_MAP.items():
                if key in d_lower:
                    for c in cap_list:
                        if c not in capabilities:
                            capabilities.append(c)

        # Tier 4: Fallback if capabilities list remains empty
        if not capabilities:
            capabilities.append(f"{flow_context.service_name} Operations")

        # Rank capabilities deterministically by strategic domain hierarchy
        return self._rank_capabilities(capabilities)

    def _rank_capabilities(self, capabilities: List[str]) -> List[str]:
        """Rank capabilities deterministically by strategic revenue & transaction importance."""
        def score_cap(cap: str) -> int:
            cap_l = cap.lower()
            if any(k in cap_l for k in ["revenue", "financial", "payment", "transaction"]):
                return 10
            elif any(k in cap_l for k in ["checkout", "order", "auth", "profile"]):
                return 8
            elif any(k in cap_l for k in ["api", "ingress", "gateway", "access"]):
                return 6
            elif any(k in cap_l for k in ["stock", "inventory", "fulfillment", "supply"]):
                return 4
            return 2

        return sorted(capabilities, key=score_cap, reverse=True)

    def _get_criticality_weight(self, criticality: str) -> float:
        crit = (criticality or "MEDIUM").upper()
        if crit == "MISSION_CRITICAL":
            return 1.30
        elif crit == "HIGH":
            return 1.10
        elif crit == "MEDIUM":
            return 0.90
        elif crit == "LOW":
            return 0.70
        return 1.00

    def _classify_risk_and_priority(self, score: float) -> Tuple[BusinessRiskLevel, str]:
        if score == 0.0:
            return BusinessRiskLevel.NONE, "P4"
        elif score > 80.0:
            return BusinessRiskLevel.CRITICAL, "P1"
        elif score > 55.0:
            return BusinessRiskLevel.HIGH, "P2"
        elif score > 25.0:
            return BusinessRiskLevel.MEDIUM, "P3"
        else:
            return BusinessRiskLevel.LOW, "P4"

    def _determine_impact_levels(self, score: float, entry_impacted: bool) -> Tuple[str, str]:
        if score == 0.0:
            return "NONE", "LOCALIZED"
        elif score > 80.0 or (entry_impacted and score > 50.0):
            return "SEVERE", "CRITICAL"
        elif score > 55.0 or entry_impacted:
            return "MAJOR", "DISRUPTED"
        elif score > 25.0:
            return "MODERATE", "DEGRADED"
        else:
            return "MINOR", "LOCALIZED"

    def _determine_escalation(
        self,
        score: float,
        entry_impacted: bool,
        health_status: str,
        sla_status: str,
        criticality: str,
    ) -> RecommendedEscalationLevel:
        """Determine escalation level with priority overrides."""
        # Baseline threshold level
        if score == 0.0:
            level = RecommendedEscalationLevel.NONE
        elif score > 85.0 and entry_impacted:
            level = RecommendedEscalationLevel.EXECUTIVE
        elif score > 60.0:
            level = RecommendedEscalationLevel.DIRECTOR
        elif score > 30.0:
            level = RecommendedEscalationLevel.MANAGER
        else:
            level = RecommendedEscalationLevel.TEAM

        # Override 1: Entry Point Disruption + CRITICAL Health -> Floor at DIRECTOR
        if entry_impacted and health_status == "CRITICAL" and level in [RecommendedEscalationLevel.NONE, RecommendedEscalationLevel.TEAM, RecommendedEscalationLevel.MANAGER]:
            level = RecommendedEscalationLevel.DIRECTOR

        # Override 2: SLA Violated + MISSION_CRITICAL -> Floor at MANAGER
        if sla_status == "VIOLATED" and criticality == "MISSION_CRITICAL" and level in [RecommendedEscalationLevel.NONE, RecommendedEscalationLevel.TEAM]:
            level = RecommendedEscalationLevel.MANAGER

        return level

    def _build_risk_contributors(
        self,
        blast_score: float,
        crit_weight: float,
        entry_factor: float,
        multi_factor: float,
        sla_factor: float,
        entry_impacted: bool,
    ) -> List[RiskContributor]:
        contributors = [
            RiskContributor(
                factor="BLAST_RADIUS",
                weight=1.00,
                contribution_score=round(blast_score, 2),
                description=f"Operational blast radius magnitude: {blast_score:.1f}",
            ),
            RiskContributor(
                factor="SERVICE_CRITICALITY",
                weight=crit_weight,
                contribution_score=round(blast_score * (crit_weight - 1.0), 2),
                description=f"Node criticality weight multiplier: {crit_weight:.2f}x",
            ),
        ]
        if entry_impacted:
            contributors.append(
                RiskContributor(
                    factor="ENTRY_POINT_DISRUPTION",
                    weight=entry_factor,
                    contribution_score=round(blast_score * 0.30, 2),
                    description="Service disruption directly affects customer ingress entry point (+30%)",
                )
            )
        if multi_factor > 1.0:
            contributors.append(
                RiskContributor(
                    factor="MULTI_FLOW_EXPOSURE",
                    weight=multi_factor,
                    contribution_score=round(blast_score * (multi_factor - 1.0), 2),
                    description=f"Microservice shared across multiple active Business Flows ({multi_factor:.2f}x)",
                )
            )
        if sla_factor > 1.0:
            contributors.append(
                RiskContributor(
                    factor="SLA_VIOLATION_PENALTY",
                    weight=sla_factor,
                    contribution_score=round(blast_score * (sla_factor - 1.0), 2),
                    description=f"Active SLA violation penalty factor ({sla_factor:.2f}x)",
                )
            )
        return contributors

    def _update_and_calculate_trend(
        self, service_id: UUID, current_score: float, now_epoch: float
    ) -> Tuple[RiskTrend, float]:
        """Update 5-minute historical ring buffer and calculate risk trend."""
        with self._history_lock:
            if service_id not in self._risk_history:
                self._risk_history[service_id] = deque()

            buf = self._risk_history[service_id]
            # Evict expired samples older than HISTORY_WINDOW_SECONDS
            while buf and (now_epoch - buf[0][0]) > self.HISTORY_WINDOW_SECONDS:
                buf.popleft()

            # Oldest score in 5m window (or current score if empty)
            old_score = buf[0][1] if buf else current_score
            buf.append((now_epoch, current_score))

            delta_5m = current_score - old_score
            if delta_5m > 5.0:
                trend = RiskTrend.INCREASING
            elif delta_5m < -5.0:
                trend = RiskTrend.DECREASING
            else:
                trend = RiskTrend.STABLE

            return trend, delta_5m

    def _build_zero_risk_context(
        self,
        eval_id: UUID,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
        impact_context: ImpactContext,
        capabilities: List[str],
        evaluated_at: datetime,
    ) -> Tuple[BusinessRiskContext, RiskScoreBreakdown]:
        risk_ctx = BusinessRiskContext(
            evaluation_id=eval_id,
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            health_status=health_context.health_status,
            health_score=health_context.health_score,
            impact_severity=impact_context.impact_severity.value if hasattr(impact_context.impact_severity, "value") else str(impact_context.impact_severity),
            blast_radius_score=0.0,
            business_risk_score=0.0,
            business_risk_level=BusinessRiskLevel.NONE,
            business_priority="P4",
            affected_business_capabilities=capabilities,
            customer_impact_level="NONE",
            operational_impact_level="LOCALIZED",
            risk_contributors=[],
            recommended_escalation_level=RecommendedEscalationLevel.NONE,
            risk_trend=RiskTrend.STABLE,
            risk_delta_5m=0.0,
            evaluated_at=evaluated_at,
        )
        breakdown = RiskScoreBreakdown(
            blast_radius_score=0.0,
            criticality_weight=1.0,
            entry_point_factor=1.0,
            multi_flow_factor=1.0,
            sla_penalty_factor=1.0,
            raw_unclipped_risk_score=0.0,
            final_clipped_risk_score=0.0,
        )
        return risk_ctx, breakdown
