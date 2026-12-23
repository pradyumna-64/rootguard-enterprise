"""AI Incident Report Generator Service (Sprint 5.4 AI Decision Engine).

Core deterministic, template-driven report synthesis subsystem.
Unifies immutable DecisionContext (Sprint 5.1), ReasoningResult (Sprint 5.2),
and RemediationPlan (Sprint 5.3) into a single, canonical, immutable IncidentReport DTO.

ENFORCED ARCHITECTURAL BOUNDARY:
- 100% Deterministic Assembly (Zero LLM calls, zero generative AI).
- Dual SHA-256 Hashing (Per-section fingerprints + Master report fingerprint).
- Zero Infrastructure Execution (No shell, Kubernetes, Terraform, or cloud calls).
"""

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.schemas.ai import (
    BusinessImpactSection,
    ConfidenceAssessmentSection,
    DecisionContext,
    EvidenceSummarySection,
    ExecutiveSummarySection,
    IncidentOverviewSection,
    IncidentReport,
    ReasoningResult,
    RemediationPlan,
    RemediationPlanSection,
    ReportAudience,
    ReportQuality,
    ReportStatistics,
    ReportStatus,
    RollbackAndRiskSection,
    TechnicalRootCauseSection,
    TimelineSection,
)

logger = logging.getLogger(__name__)


def compute_section_hash(section_model: BaseModel) -> str:
    """Computes a deterministic SHA-256 fingerprint for an individual report section."""
    canonical_bytes = json.dumps(section_model.model_dump(mode="json"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


def compute_overall_report_hash(report_dict: Dict[str, Any]) -> str:
    """Computes master SHA-256 fingerprint over canonical report dictionary (excluding volatile timestamps/duration)."""
    hash_payload = {
        k: v for k, v in report_dict.items()
        if k not in ["report_hash", "assembly_duration_ms"]
    }
    canonical_bytes = json.dumps(hash_payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


class IncidentReportGeneratorService:
    """Core Incident Report Generator (Sprint 5.4).
    
    EXPLICITLY ENFORCES ARCHITECTURAL BOUNDARIES:
    - 100% Deterministic Synthesis (report_generation_strategy="ASSEMBLY_ONLY", deterministic=True).
    - Zero LLM Invocations & Zero Generative AI.
    - Zero Infrastructure Execution.
    """

    GENERATOR_VERSION = "5.4.0"
    REPORT_VERSION = "1.0.0"

    PROVENANCE_MAP = {
        "executive_summary": "DecisionContext.incident_overview + ReasoningResult.primary_root_cause + RemediationPlan.immediate_actions",
        "incident_overview": "DecisionContext.incident_overview",
        "technical_root_cause": "ReasoningResult.primary_root_cause + ReasoningResult.secondary_hypotheses",
        "business_impact": "DecisionContext.impact_blast_radius + DecisionContext.business_risk",
        "timeline": "DecisionContext.diagnostic_evidence.timeline_summary",
        "evidence_summary": "DecisionContext.diagnostic_evidence + ReasoningResult.primary_root_cause.supporting_evidence",
        "confidence_assessment": "ReasoningResult.confidence_breakdown + RemediationPlan.overall_plan_confidence",
        "remediation_plan": "RemediationPlan.immediate_actions + short_term_actions + long_term_actions",
        "rollback_and_risk": "RemediationPlan.rollback_strategy + RemediationPlan.risk_assessment",
    }

    def generate_report(
        self,
        decision_context: DecisionContext,
        reasoning_result: ReasoningResult,
        remediation_plan: RemediationPlan,
        audience: ReportAudience = ReportAudience.ENGINEER,
        status: ReportStatus = ReportStatus.FINAL,
    ) -> IncidentReport:
        """Main entry point executing deterministic 10-section report synthesis."""
        start_time = time.perf_counter()

        # 1. Quality Evaluation & Missing Sections Detection
        missing_sections: List[str] = list(decision_context.quality_assessment.missing_sections)
        report_quality = ReportQuality.COMPLETE
        if decision_context.quality_assessment.missing_contexts:
            if "business_flow" in decision_context.quality_assessment.missing_contexts:
                report_quality = ReportQuality.PARTIAL
            if len(decision_context.quality_assessment.missing_contexts) > 1:
                report_quality = ReportQuality.DEGRADED

        # 2. Executive Summary Section
        headline = (
            f"Incident on {decision_context.service_topology.service_name}: "
            f"{reasoning_result.primary_root_cause.title} ({reasoning_result.primary_root_cause.fault_category.value})"
        )
        rec_action = (
            remediation_plan.immediate_actions[0].title
            if remediation_plan.immediate_actions
            else "Follow diagnostic guidelines."
        )

        exec_summary = ExecutiveSummarySection(
            title=f"Executive Incident Brief: {decision_context.incident_overview.incident_title}",
            headline=headline,
            impact_level=decision_context.business_risk.business_risk_level,
            root_cause_summary=reasoning_result.primary_root_cause.explanation,
            recommended_action_summary=rec_action,
            total_estimated_recovery_minutes=remediation_plan.estimated_total_duration_minutes,
            executive_risk_level=remediation_plan.risk_assessment.overall_plan_risk.value,
        )

        # 3. Incident Overview Section
        inc_overview = IncidentOverviewSection(
            incident_id=decision_context.incident_overview.incident_id,
            organization_id=decision_context.incident_overview.organization_id,
            environment_id=decision_context.incident_overview.environment_id,
            service_id=decision_context.incident_overview.service_id,
            service_name=decision_context.incident_overview.service_name,
            incident_title=decision_context.incident_overview.incident_title,
            incident_type=decision_context.incident_overview.incident_type,
            incident_severity=decision_context.incident_overview.incident_severity,
            incident_priority=decision_context.incident_overview.incident_priority,
            incident_status=decision_context.incident_overview.incident_status,
            recommended_owner=decision_context.incident_overview.recommended_owner,
            generated_at=decision_context.incident_overview.generated_at,
        )

        # 4. Technical Root Cause Section
        sec_hypo_dicts = [h.model_dump(mode="json") for h in reasoning_result.secondary_hypotheses]
        contrib_dicts = [c.model_dump(mode="json") for c in reasoning_result.contributing_factors]

        tech_root_cause = TechnicalRootCauseSection(
            primary_hypothesis_title=reasoning_result.primary_root_cause.title,
            primary_explanation=reasoning_result.primary_root_cause.explanation,
            primary_confidence=reasoning_result.primary_root_cause.confidence,
            fault_category=reasoning_result.primary_root_cause.fault_category,
            affected_component=reasoning_result.primary_root_cause.affected_component,
            reasoning_summary=reasoning_result.primary_root_cause.reasoning_summary,
            secondary_hypotheses=sec_hypo_dicts,
            contributing_factors=contrib_dicts,
        )

        # 5. Business Impact Section
        biz_impact = BusinessImpactSection(
            impact_severity=decision_context.impact_blast_radius.impact_severity,
            blast_radius_scope=decision_context.impact_blast_radius.blast_radius_scope,
            blast_radius_score=decision_context.impact_blast_radius.blast_radius_score,
            business_risk_score=decision_context.business_risk.business_risk_score,
            business_risk_level=decision_context.business_risk.business_risk_level,
            affected_business_capabilities=list(decision_context.business_risk.affected_business_capabilities),
            impacted_services=list(decision_context.impact_blast_radius.impacted_downstream_service_names),
            customer_impact_level=decision_context.business_risk.customer_impact_level,
            operational_impact_level=decision_context.business_risk.operational_impact_level,
        )

        # 6. Timeline Section
        timeline_events = decision_context.diagnostic_evidence.timeline_summary
        timeline_sec = TimelineSection(
            total_events_count=len(timeline_events),
            events=timeline_events,
        )

        # 7. Evidence Summary Section
        cited_evidence_dicts = [
            e.model_dump(mode="json")
            for e in reasoning_result.primary_root_cause.supporting_evidence
        ]
        evidence_sec = EvidenceSummarySection(
            evidence_integrity_verified=decision_context.diagnostic_evidence.integrity_verified,
            evidence_integrity_hash=decision_context.diagnostic_evidence.evidence_integrity_hash,
            logs_summary_count=len(decision_context.diagnostic_evidence.logs_summary),
            traces_summary_count=len(decision_context.diagnostic_evidence.traces_summary),
            cited_evidence=cited_evidence_dicts,
            active_sla_violations=list(decision_context.health_sla.active_violations),
        )

        # 8. Confidence Assessment Section
        conf_sec = ConfidenceAssessmentSection(
            context_completeness_score=decision_context.metadata.completeness_score,
            reasoning_confidence_score=reasoning_result.confidence_score,
            groundedness_score=reasoning_result.hallucination_assessment.groundedness_score,
            playbook_match_confidence=remediation_plan.playbook_confidence,
            overall_plan_confidence=remediation_plan.overall_plan_confidence,
            verification_status=reasoning_result.hallucination_assessment.verification_status,
        )

        # 9. Remediation Plan Section
        imm_actions = [a.model_dump(mode="json") for a in remediation_plan.immediate_actions]
        st_actions = [a.model_dump(mode="json") for a in remediation_plan.short_term_actions]
        lt_actions = [a.model_dump(mode="json") for a in remediation_plan.long_term_actions]

        remed_sec = RemediationPlanSection(
            matched_playbook=remediation_plan.matched_playbook,
            playbook_version=remediation_plan.playbook_version,
            plan_generation_strategy=remediation_plan.plan_generation_strategy,
            total_actions_count=remediation_plan.total_actions,
            immediate_actions_count=remediation_plan.immediate_actions_count,
            short_term_actions_count=remediation_plan.short_term_actions_count,
            long_term_actions_count=remediation_plan.long_term_actions_count,
            estimated_total_duration_minutes=remediation_plan.estimated_total_duration_minutes,
            immediate_actions=imm_actions,
            short_term_actions=st_actions,
            long_term_actions=lt_actions,
        )

        # 10. Rollback And Risk Section
        rollback_sec = RollbackAndRiskSection(
            strategy_name=remediation_plan.rollback_strategy.strategy_name,
            overall_plan_risk=remediation_plan.risk_assessment.overall_plan_risk.value,
            highest_risk_action_id=remediation_plan.risk_assessment.highest_risk_action_id,
            estimated_rollback_duration_minutes=remediation_plan.rollback_strategy.estimated_rollback_duration_minutes,
            data_safety_impact=remediation_plan.rollback_strategy.data_safety_impact,
            trigger_conditions=list(remediation_plan.rollback_strategy.trigger_conditions),
            rollback_steps=list(remediation_plan.rollback_strategy.rollback_steps),
        )

        # Compute Per-Section SHA-256 Hashes
        section_hashes = {
            "executive_summary": compute_section_hash(exec_summary),
            "incident_overview": compute_section_hash(inc_overview),
            "technical_root_cause": compute_section_hash(tech_root_cause),
            "business_impact": compute_section_hash(biz_impact),
            "timeline": compute_section_hash(timeline_sec),
            "evidence_summary": compute_section_hash(evidence_sec),
            "confidence_assessment": compute_section_hash(conf_sec),
            "remediation_plan": compute_section_hash(remed_sec),
            "rollback_and_risk": compute_section_hash(rollback_sec),
        }

        # Initial Report Assembly for Size Calculation
        report_id = uuid4()
        now_utc = datetime.now(timezone.utc)

        # Temporary Report DTO payload to measure size & master hash
        draft_payload = {
            "report_id": str(report_id),
            "incident_id": str(decision_context.incident_overview.incident_id),
            "service_id": str(decision_context.incident_overview.service_id),
            "context_hash": decision_context.metadata.context_hash,
            "reasoning_id": str(reasoning_result.reasoning_id),
            "plan_id": str(remediation_plan.plan_id),
            "report_version": self.REPORT_VERSION,
            "generator_version": self.GENERATOR_VERSION,
            "generated_at": now_utc.isoformat(),
            "report_generation_strategy": "ASSEMBLY_ONLY",
            "deterministic": True,
            "audience": audience.value,
            "report_status": status.value,
            "report_quality": report_quality.value,
            "missing_sections": missing_sections,
            "supported_export_formats": ["JSON", "PDF", "Markdown"],
            "section_hashes": section_hashes,
            "source_provenance": self.PROVENANCE_MAP,
            "executive_summary": exec_summary.model_dump(mode="json"),
            "incident_overview": inc_overview.model_dump(mode="json"),
            "technical_root_cause": tech_root_cause.model_dump(mode="json"),
            "business_impact": biz_impact.model_dump(mode="json"),
            "timeline": timeline_sec.model_dump(mode="json"),
            "evidence_summary": evidence_sec.model_dump(mode="json"),
            "confidence_assessment": conf_sec.model_dump(mode="json"),
            "remediation_plan": remed_sec.model_dump(mode="json"),
            "rollback_and_risk": rollback_sec.model_dump(mode="json"),
            "is_reproducible": True,
        }

        serialized_bytes = len(json.dumps(draft_payload, sort_keys=True).encode("utf-8"))
        end_time = time.perf_counter()
        assembly_duration_ms = round((end_time - start_time) * 1000.0, 3)

        statistics = ReportStatistics(
            section_count=10,
            report_size_bytes=serialized_bytes,
            citation_count=len(reasoning_result.primary_root_cause.supporting_evidence),
            action_count=remediation_plan.total_actions,
            timeline_event_count=len(timeline_events),
            generation_duration_ms=assembly_duration_ms,
        )

        draft_payload["statistics"] = statistics.model_dump(mode="json")
        master_report_hash = compute_overall_report_hash(draft_payload)

        # Assemble Final Immutable IncidentReport DTO
        report = IncidentReport(
            report_id=report_id,
            incident_id=decision_context.incident_overview.incident_id,
            service_id=decision_context.incident_overview.service_id,
            context_hash=decision_context.metadata.context_hash,
            reasoning_id=reasoning_result.reasoning_id,
            plan_id=remediation_plan.plan_id,
            report_version=self.REPORT_VERSION,
            generator_version=self.GENERATOR_VERSION,
            generated_at=now_utc,
            report_generation_strategy="ASSEMBLY_ONLY",
            deterministic=True,
            audience=audience,
            report_status=status,
            report_quality=report_quality,
            missing_sections=missing_sections,
            supported_export_formats=["JSON", "PDF", "Markdown"],
            report_hash=master_report_hash,
            section_hashes=section_hashes,
            source_provenance=self.PROVENANCE_MAP,
            statistics=statistics,
            executive_summary=exec_summary,
            incident_overview=inc_overview,
            technical_root_cause=tech_root_cause,
            business_impact=biz_impact,
            timeline=timeline_sec,
            evidence_summary=evidence_sec,
            confidence_assessment=conf_sec,
            remediation_plan=remed_sec,
            rollback_and_risk=rollback_sec,
            assembly_duration_ms=assembly_duration_ms,
            is_reproducible=True,
            export_metadata=None,
            pdf_render_hash=None,
            audit_trail=None,
        )

        return report
