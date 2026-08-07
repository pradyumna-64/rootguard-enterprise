"""Context Builder Service (Sprint 5.1 AI Decision Engine).

Deterministic, single-pass data fusion engine that ingests upstream domain contexts
and packages them into a canonical, immutable DecisionContext DTO.
"""

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from app.schemas.ai import (
    BusinessRiskOverview,
    CompletenessStatus,
    ContextMetadata,
    ContextQualityAssessment,
    ContextValidationStatus,
    DecisionContext,
    DiagnosticEvidenceOverview,
    HealthSLAOverview,
    ImpactBlastRadiusOverview,
    IncidentOverview,
    ServiceTopologyContext,
)
from app.schemas.incident import EvidenceSummary, IncidentContext
from app.schemas.telemetry import (
    BusinessFlowContext,
    BusinessRiskContext,
    ImpactContext,
    ServiceHealthContext,
)

logger = logging.getLogger(__name__)


class ContextBuilderService:
    """Deterministic, side-effect-free context fusion engine.
    
    PERFORMS ZERO AI / LLM OPERATIONS (no reasoning, inference, ranking, summarization,
    RCA, confidence estimation, or recommendation).
    """

    CONTEXT_VERSION = "1.0.0"
    PIPELINE_VERSION = "5.1.0"

    def assemble_context(
        self,
        incident_ctx: Optional[IncidentContext] = None,
        evidence_sum: Optional[EvidenceSummary] = None,
        risk_ctx: Optional[BusinessRiskContext] = None,
        impact_ctx: Optional[ImpactContext] = None,
        health_ctx: Optional[ServiceHealthContext] = None,
        flow_ctx: Optional[BusinessFlowContext] = None,
    ) -> DecisionContext:
        """Assembles 6 upstream domain contexts into a single, canonical, immutable DecisionContext."""
        start_time = time.perf_counter()

        missing_contexts: List[str] = []
        missing_sections: List[str] = []
        validation_warnings: List[str] = []
        validation_errors: List[str] = []
        comp_scores: Dict[str, float] = {}

        # --- Stage 1 & 2: Inspection & Cross-Context Identity Validation ---
        
        # 1. IncidentContext
        if incident_ctx is None:
            missing_contexts.append("IncidentContext")
            missing_sections.append("incident_overview")
            validation_warnings.append("IncidentContext not provided; injecting fallback overview.")
            comp_scores["incident_context"] = 0.0
        else:
            comp_scores["incident_context"] = 1.0

        # 2. EvidenceSummary
        if evidence_sum is None:
            missing_contexts.append("EvidenceSummary")
            missing_sections.append("diagnostic_evidence")
            validation_warnings.append("EvidenceSummary not provided; injecting default evidence fallback.")
            comp_scores["evidence_summary"] = 0.0
        else:
            if evidence_sum.integrity_verified:
                comp_scores["evidence_summary"] = 1.0
            else:
                comp_scores["evidence_summary"] = 0.5
                validation_warnings.append("EvidenceSummary integrity hash verification failed.")

        # 3. BusinessRiskContext
        if risk_ctx is None:
            missing_contexts.append("BusinessRiskContext")
            missing_sections.append("business_risk")
            validation_warnings.append("BusinessRiskContext not provided; injecting default risk fallback.")
            comp_scores["business_risk"] = 0.0
        else:
            comp_scores["business_risk"] = 1.0

        # 4. ImpactContext
        if impact_ctx is None:
            missing_contexts.append("ImpactContext")
            missing_sections.append("impact_blast_radius")
            validation_warnings.append("ImpactContext not provided; injecting default impact fallback.")
            comp_scores["impact_context"] = 0.0
        else:
            comp_scores["impact_context"] = 1.0

        # 5. ServiceHealthContext
        if health_ctx is None:
            missing_contexts.append("ServiceHealthContext")
            missing_sections.append("health_sla")
            validation_warnings.append("ServiceHealthContext not provided; injecting default health fallback.")
            comp_scores["service_health"] = 0.0
        else:
            comp_scores["service_health"] = 1.0

        # 6. BusinessFlowContext
        if flow_ctx is None:
            missing_contexts.append("BusinessFlowContext")
            missing_sections.append("service_topology")
            validation_warnings.append("BusinessFlowContext not provided; utilizing default standalone topology mapping.")
            comp_scores["business_flow"] = 0.0
        else:
            comp_scores["business_flow"] = 1.0

        # Identity Cross-Checks
        if incident_ctx and evidence_sum:
            if str(incident_ctx.incident_id) != str(evidence_sum.incident_id):
                msg = f"Incident ID mismatch: IncidentContext ({incident_ctx.incident_id}) vs EvidenceSummary ({evidence_sum.incident_id})"
                validation_errors.append(msg)
                logger.warning(msg)

        present_service_ids = {}
        if incident_ctx:
            present_service_ids["IncidentContext"] = str(incident_ctx.service_id)
        if health_ctx:
            present_service_ids["ServiceHealthContext"] = str(health_ctx.service_id)
        if impact_ctx:
            present_service_ids["ImpactContext"] = str(impact_ctx.service_id)
        if risk_ctx:
            present_service_ids["BusinessRiskContext"] = str(risk_ctx.service_id)
        if flow_ctx:
            present_service_ids["BusinessFlowContext"] = str(flow_ctx.service_id)

        unique_service_ids = set(present_service_ids.values())
        if len(unique_service_ids) > 1:
            msg = f"Service ID mismatch across domain contexts: {present_service_ids}"
            validation_errors.append(msg)
            logger.warning(msg)

        # --- Stage 3 & 4: Sub-Model Domain Extraction & Fallback Injection ---

        # 1. Incident Overview
        if incident_ctx:
            incident_overview = IncidentOverview(
                incident_id=incident_ctx.incident_id,
                organization_id=incident_ctx.organization_id,
                environment_id=incident_ctx.environment_id,
                service_id=incident_ctx.service_id,
                service_name=incident_ctx.service_name,
                incident_title=incident_ctx.incident_title,
                incident_description=incident_ctx.incident_description,
                incident_type=str(incident_ctx.incident_type.value if hasattr(incident_ctx.incident_type, "value") else incident_ctx.incident_type),
                incident_status=str(incident_ctx.incident_status.value if hasattr(incident_ctx.incident_status, "value") else incident_ctx.incident_status),
                incident_severity=str(incident_ctx.incident_severity.value if hasattr(incident_ctx.incident_severity, "value") else incident_ctx.incident_severity),
                incident_priority=str(incident_ctx.incident_priority.value if hasattr(incident_ctx.incident_priority, "value") else incident_ctx.incident_priority),
                recommended_owner=incident_ctx.recommended_owner,
                generated_at=incident_ctx.generated_at,
            )
        else:
            fallback_service_id = health_ctx.service_id if health_ctx else (impact_ctx.service_id if impact_ctx else uuid4())
            fallback_service_name = health_ctx.service_name if health_ctx else (impact_ctx.service_name if impact_ctx else "UNKNOWN_SERVICE")
            fallback_org_id = risk_ctx.organization_id if risk_ctx else (flow_ctx.organization_id if flow_ctx else uuid4())
            fallback_env_id = health_ctx.environment_id if health_ctx else (risk_ctx.environment_id if risk_ctx else uuid4())
            
            incident_overview = IncidentOverview(
                incident_id=uuid4(),
                organization_id=fallback_org_id,
                environment_id=fallback_env_id,
                service_id=fallback_service_id,
                service_name=fallback_service_name,
                incident_title="UNSTRUCTURED_INCIDENT",
                incident_description="Fallback incident context generated due to missing upstream IncidentContext",
                incident_type="SYSTEM_DEGRADATION",
                incident_status="OPEN",
                incident_severity="WARNING",
                incident_priority="P3",
                recommended_owner="Unassigned / Auto-Generated Fallback",
                generated_at=datetime.now(timezone.utc),
            )

        # 2. Service Topology Context
        primary_service_id = incident_overview.service_id
        primary_service_name = incident_overview.service_name
        primary_env_id = incident_overview.environment_id

        if flow_ctx:
            service_topology = ServiceTopologyContext(
                service_id=flow_ctx.service_id,
                service_name=flow_ctx.service_name,
                environment_id=flow_ctx.environment_id,
                business_flow_id=flow_ctx.business_flow_id,
                business_flow_name=flow_ctx.business_flow_name,
                node_id=flow_ctx.node_id,
                node_name=flow_ctx.node_name,
                node_criticality=flow_ctx.node_criticality,
                is_entry_point=flow_ctx.is_entry_point,
                upstream_node_ids=list(flow_ctx.upstream_node_ids),
                downstream_node_ids=list(flow_ctx.downstream_node_ids),
            )
        else:
            service_topology = ServiceTopologyContext(
                service_id=primary_service_id,
                service_name=primary_service_name,
                environment_id=primary_env_id,
                business_flow_id=None,
                business_flow_name="UNMAPPED_STANDALONE_SERVICE",
                node_id="STANDALONE_NODE",
                node_name="STANDALONE_NODE",
                node_criticality="UNKNOWN",
                is_entry_point=False,
                upstream_node_ids=[],
                downstream_node_ids=[],
            )

        # 3. Health & SLA Overview
        if health_ctx:
            health_sla = HealthSLAOverview(
                health_status=str(health_ctx.health_status.value if hasattr(health_ctx.health_status, "value") else health_ctx.health_status),
                health_score=health_ctx.health_score,
                raw_health_score=health_ctx.raw_health_score,
                sla_status=str(health_ctx.sla_status.value if hasattr(health_ctx.sla_status, "value") else health_ctx.sla_status),
                latency_current_ms=health_ctx.latency_current_ms,
                latency_p95_ms=health_ctx.latency_p95_ms,
                error_rate_pct=health_ctx.error_rate_pct,
                throughput_rpm=health_ctx.throughput_rpm,
                score_trend=str(health_ctx.score_trend.value if hasattr(health_ctx.score_trend, "value") else health_ctx.score_trend),
                active_violations=list(health_ctx.active_violations),
                evaluated_at=health_ctx.evaluated_at,
            )
        else:
            health_sla = HealthSLAOverview(
                health_status="UNKNOWN",
                health_score=0.0,
                raw_health_score=0.0,
                sla_status="UNKNOWN",
                latency_current_ms=0.0,
                latency_p95_ms=0.0,
                error_rate_pct=0.0,
                throughput_rpm=0.0,
                score_trend="STABLE",
                active_violations=[],
                evaluated_at=datetime.now(timezone.utc),
            )

        # 4. Impact & Blast Radius Overview
        if impact_ctx:
            impact_blast_radius = ImpactBlastRadiusOverview(
                impact_severity=str(impact_ctx.impact_severity.value if hasattr(impact_ctx.impact_severity, "value") else impact_ctx.impact_severity),
                blast_radius_scope=str(impact_ctx.blast_radius_scope.value if hasattr(impact_ctx.blast_radius_scope, "value") else impact_ctx.blast_radius_scope),
                blast_radius_score=impact_ctx.blast_radius_score,
                entry_point_impacted=impact_ctx.entry_point_impacted,
                impacted_downstream_service_names=list(impact_ctx.impacted_downstream_service_names),
                affected_flow_names=list(impact_ctx.affected_flow_names),
                max_downstream_depth=impact_ctx.max_downstream_depth,
                propagation_factor=impact_ctx.propagation_factor,
                analyzed_at=impact_ctx.analyzed_at,
            )
        else:
            impact_blast_radius = ImpactBlastRadiusOverview(
                impact_severity="UNKNOWN",
                blast_radius_scope="LOCALIZED",
                blast_radius_score=0.0,
                entry_point_impacted=False,
                impacted_downstream_service_names=[],
                affected_flow_names=[],
                max_downstream_depth=0,
                propagation_factor=1.0,
                analyzed_at=datetime.now(timezone.utc),
            )

        # 5. Business Risk Overview
        if risk_ctx:
            risk_contribs = []
            for item in risk_ctx.risk_contributors:
                if isinstance(item, dict):
                    risk_contribs.append(item)
                elif hasattr(item, "model_dump"):
                    risk_contribs.append(item.model_dump(mode="json"))

            business_risk = BusinessRiskOverview(
                business_risk_score=risk_ctx.business_risk_score,
                business_risk_level=str(risk_ctx.business_risk_level.value if hasattr(risk_ctx.business_risk_level, "value") else risk_ctx.business_risk_level),
                business_priority=risk_ctx.business_priority,
                affected_business_capabilities=list(risk_ctx.affected_business_capabilities),
                customer_impact_level=risk_ctx.customer_impact_level,
                operational_impact_level=risk_ctx.operational_impact_level,
                risk_contributors=risk_contribs,
                recommended_escalation_level=str(risk_ctx.recommended_escalation_level.value if hasattr(risk_ctx.recommended_escalation_level, "value") else risk_ctx.recommended_escalation_level),
                evaluated_at=risk_ctx.evaluated_at,
            )
        else:
            business_risk = BusinessRiskOverview(
                business_risk_score=0.0,
                business_risk_level="UNKNOWN",
                business_priority="P4",
                affected_business_capabilities=[],
                customer_impact_level="NONE",
                operational_impact_level="LOCALIZED",
                risk_contributors=[],
                recommended_escalation_level="NONE",
                evaluated_at=datetime.now(timezone.utc),
            )

        # 6. Diagnostic Evidence Overview
        if evidence_sum:
            diagnostic_evidence = DiagnosticEvidenceOverview(
                summary_id=evidence_sum.summary_id,
                evidence_id=evidence_sum.evidence_id,
                executive_summary=evidence_sum.executive_summary,
                technical_summary=evidence_sum.technical_summary,
                timeline_summary=list(evidence_sum.timeline_summary),
                logs_summary=list(evidence_sum.logs_summary),
                traces_summary=list(evidence_sum.traces_summary),
                summary_quality=str(evidence_sum.summary_quality.value if hasattr(evidence_sum.summary_quality, "value") else evidence_sum.summary_quality),
                integrity_verified=evidence_sum.integrity_verified,
                evidence_integrity_hash=evidence_sum.evidence_integrity_hash,
                hash_verified_at=evidence_sum.hash_verified_at,
            )
        else:
            diagnostic_evidence = DiagnosticEvidenceOverview(
                summary_id=uuid4(),
                evidence_id=uuid4(),
                executive_summary="EVIDENCE_UNAVAILABLE",
                technical_summary="NO_EVIDENCE_SUMMARY_PROVIDED",
                timeline_summary=[],
                logs_summary=[],
                traces_summary=[],
                summary_quality="FAILED",
                integrity_verified=False,
                evidence_integrity_hash="UNVERIFIED_HASH",
                hash_verified_at=datetime.now(timezone.utc),
            )

        # --- Stage 5: Completeness & Quality Assessment Computation ---
        weights = {
            "incident_context": 0.25,
            "evidence_summary": 0.25,
            "business_risk": 0.15,
            "impact_context": 0.15,
            "service_health": 0.10,
            "business_flow": 0.10,
        }

        weighted_score = sum(weights[k] * comp_scores[k] for k in weights) * 100.0
        completeness_score = round(weighted_score, 2)

        if completeness_score >= 100.0 and not validation_errors and not missing_sections:
            completeness_status = CompletenessStatus.OPTIMAL
        elif completeness_score >= 85.0:
            completeness_status = CompletenessStatus.HIGH
        elif completeness_score >= 60.0:
            completeness_status = CompletenessStatus.PARTIAL
        else:
            completeness_status = CompletenessStatus.CRITICAL_MISSING

        if validation_errors:
            validation_status = ContextValidationStatus.MISMATCH_DETECTED
        elif validation_warnings:
            validation_status = ContextValidationStatus.VALIDATED_WITH_WARNINGS
        else:
            validation_status = ContextValidationStatus.VALIDATED

        ready_for_ai = (completeness_score >= 60.0) and (validation_status != ContextValidationStatus.INVALID) and (incident_ctx is not None)

        quality_assessment = ContextQualityAssessment(
            missing_contexts=missing_contexts,
            missing_sections=missing_sections,
            validation_warnings=validation_warnings,
            validation_errors=validation_errors,
            component_completeness_scores=comp_scores,
        )

        # --- Stage 6: SHA-256 Fingerprint Hash Generation ---
        payload_to_hash = {
            "incident_overview": incident_overview.model_dump(mode="json"),
            "service_topology": service_topology.model_dump(mode="json"),
            "health_sla": health_sla.model_dump(mode="json"),
            "impact_blast_radius": impact_blast_radius.model_dump(mode="json"),
            "business_risk": business_risk.model_dump(mode="json"),
            "diagnostic_evidence": diagnostic_evidence.model_dump(mode="json"),
            "quality_assessment": quality_assessment.model_dump(mode="json"),
        }

        canonical_json = json.dumps(payload_to_hash, sort_keys=True)
        context_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

        # --- Stage 7: Immutable DecisionContext Instantiation ---
        end_time = time.perf_counter()
        assembly_duration_ms = round((end_time - start_time) * 1000.0, 3)

        metadata = ContextMetadata(
            context_id=uuid4(),
            assembled_at=datetime.now(timezone.utc),
            schema_version="1.0",
            context_version=self.CONTEXT_VERSION,
            pipeline_version=self.PIPELINE_VERSION,
            assembly_duration_ms=assembly_duration_ms,
            completeness_score=completeness_score,
            completeness_status=completeness_status,
            validation_status=validation_status,
            context_hash=context_hash,
            ready_for_ai=ready_for_ai,
        )

        decision_context = DecisionContext(
            metadata=metadata,
            incident_overview=incident_overview,
            service_topology=service_topology,
            health_sla=health_sla,
            impact_blast_radius=impact_blast_radius,
            business_risk=business_risk,
            diagnostic_evidence=diagnostic_evidence,
            quality_assessment=quality_assessment,
        )

        return decision_context
