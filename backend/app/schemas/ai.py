"""AI Decision Engine Schemas & DTOs (Sprint 5.1 Context Builder, Sprint 5.2 AI Reasoning Engine, Sprint 5.3 Remediation Planner)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# --- Sprint 5.1 Enumerations ---

class CompletenessStatus(str, Enum):
    OPTIMAL = "OPTIMAL"                    # 100.0 completeness, all 6 DTOs present & valid
    HIGH = "HIGH"                          # 85.0 - 99.9 completeness, core DTOs present, minor missing fields
    PARTIAL = "PARTIAL"                    # 60.0 - 84.9 completeness, non-critical context missing (e.g. BusinessFlowContext)
    CRITICAL_MISSING = "CRITICAL_MISSING"   # < 60.0 completeness, major required DTO missing


class ContextValidationStatus(str, Enum):
    VALIDATED = "VALIDATED"
    VALIDATED_WITH_WARNINGS = "VALIDATED_WITH_WARNINGS"
    MISMATCH_DETECTED = "MISMATCH_DETECTED"
    INVALID = "INVALID"


# --- Sprint 5.1 Sub-Models ---

class ContextMetadata(BaseModel):
    context_id: UUID
    assembled_at: datetime
    schema_version: str = "1.0"
    context_version: str = "1.0.0"
    pipeline_version: str = "5.1.0"
    assembly_duration_ms: float
    completeness_score: float = Field(ge=0.0, le=100.0)
    completeness_status: CompletenessStatus
    validation_status: ContextValidationStatus
    context_hash: str
    ready_for_ai: bool

    model_config = ConfigDict(frozen=True, from_attributes=True)


class IncidentOverview(BaseModel):
    incident_id: UUID
    organization_id: UUID
    environment_id: UUID
    service_id: UUID
    service_name: str
    incident_title: str
    incident_description: str
    incident_type: str
    incident_status: str
    incident_severity: str
    incident_priority: str
    recommended_owner: str
    generated_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ServiceTopologyContext(BaseModel):
    service_id: UUID
    service_name: str
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = "UNMAPPED_STANDALONE_SERVICE"
    node_id: Optional[str] = "STANDALONE_NODE"
    node_name: Optional[str] = "STANDALONE_NODE"
    node_criticality: str = "UNKNOWN"
    is_entry_point: bool = False
    upstream_node_ids: List[str] = Field(default_factory=list)
    downstream_node_ids: List[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class HealthSLAOverview(BaseModel):
    health_status: str
    health_score: float
    raw_health_score: float
    sla_status: str
    latency_current_ms: float
    latency_p95_ms: float
    error_rate_pct: float
    throughput_rpm: float
    score_trend: str
    active_violations: List[str] = Field(default_factory=list)
    evaluated_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ImpactBlastRadiusOverview(BaseModel):
    impact_severity: str
    blast_radius_scope: str
    blast_radius_score: float
    entry_point_impacted: bool
    impacted_downstream_service_names: List[str] = Field(default_factory=list)
    affected_flow_names: List[str] = Field(default_factory=list)
    max_downstream_depth: int
    propagation_factor: float
    analyzed_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class BusinessRiskOverview(BaseModel):
    business_risk_score: float
    business_risk_level: str
    business_priority: str
    affected_business_capabilities: List[str] = Field(default_factory=list)
    customer_impact_level: str
    operational_impact_level: str
    risk_contributors: List[Dict[str, Any]] = Field(default_factory=list)
    recommended_escalation_level: str
    evaluated_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class DiagnosticEvidenceOverview(BaseModel):
    summary_id: UUID
    evidence_id: UUID
    executive_summary: str
    technical_summary: str
    timeline_summary: List[Dict[str, Any]] = Field(default_factory=list)
    logs_summary: List[Dict[str, Any]] = Field(default_factory=list)
    traces_summary: List[Dict[str, Any]] = Field(default_factory=list)
    summary_quality: str
    integrity_verified: bool
    evidence_integrity_hash: str
    hash_verified_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ContextQualityAssessment(BaseModel):
    missing_contexts: List[str] = Field(default_factory=list)
    missing_sections: List[str] = Field(default_factory=list)
    validation_warnings: List[str] = Field(default_factory=list)
    validation_errors: List[str] = Field(default_factory=list)
    component_completeness_scores: Dict[str, float] = Field(default_factory=dict)

    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.1 Root Canonical DTO ---

class DecisionContext(BaseModel):
    """Canonical, immutable DTO unifying all 6 operational & business contexts for AI Decision Engine consumption."""

    metadata: ContextMetadata
    incident_overview: IncidentOverview
    service_topology: ServiceTopologyContext
    health_sla: HealthSLAOverview
    impact_blast_radius: ImpactBlastRadiusOverview
    business_risk: BusinessRiskOverview
    diagnostic_evidence: DiagnosticEvidenceOverview
    quality_assessment: ContextQualityAssessment

    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.1 Verification Request & Response Schemas ---

class ContextVerifyRequest(BaseModel):
    service_id: UUID
    latency_ms: Optional[float] = 500.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    include_business_flow: Optional[bool] = True
    reset_window: Optional[bool] = True


class ContextVerifyResponse(BaseModel):
    success: bool = True
    context_created: bool = True
    context_hash: str
    context_size_bytes: int
    completeness_score: float
    ready_for_ai: bool
    assembly_time_ms: float
    assembly_duration_ms: float
    completeness_status: CompletenessStatus
    validation_status: ContextValidationStatus
    missing_contexts: List[str] = Field(default_factory=list)
    missing_sections: List[str] = Field(default_factory=list)
    validation_errors: List[str] = Field(default_factory=list)
    decision_context: Optional[DecisionContext] = None


# --- Sprint 5.2 AI Reasoning Engine Enumerations ---

class LLMProviderType(str, Enum):
    OPENAI = "OPENAI"
    AZURE_OPENAI = "AZURE_OPENAI"
    OLLAMA = "OLLAMA"
    ANTHROPIC = "ANTHROPIC"
    MOCK_FALLBACK = "MOCK_FALLBACK"


class ReasoningStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FALLBACK_USED = "FALLBACK_USED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    INVALID_RESPONSE = "INVALID_RESPONSE"


class FaultCategory(str, Enum):
    LATENCY_SPIKE = "LATENCY_SPIKE"
    ERROR_RATE_EXPLOSION = "ERROR_RATE_EXPLOSION"
    DEPENDENCY_FAILURE = "DEPENDENCY_FAILURE"
    RESOURCE_EXHAUSTION = "RESOURCE_EXHAUSTION"
    CONFIGURATION_DRIFT = "CONFIGURATION_DRIFT"
    CAPACITY_SATURATION = "CAPACITY_SATURATION"
    UNKNOWN = "UNKNOWN"


class CitationType(str, Enum):
    LOG_ID = "log_id"
    SPAN_ID = "span_id"
    METRIC_NAME = "metric_name"
    SLA_VIOLATION = "sla_violation"
    TIMELINE_STAGE = "timeline_stage"


# --- Sprint 5.2 Sub-Models ---

class EvidenceCitation(BaseModel):
    citation_id: str
    citation_type: CitationType
    source_section: str              # logs_summary, traces_summary, health_sla, active_violations, timeline_summary
    evidence_key: str                # e.g., "log-86f39228b787", "sp-fa1f9d48", "LATENCY_SLA_EXCEEDED"
    evidence_snippet: str
    is_verified: bool = True
    model_config = ConfigDict(frozen=True, from_attributes=True)


class RootCauseHypothesis(BaseModel):
    """Structured Root Cause Hypothesis schema used for both primary and secondary hypotheses."""
    title: str
    explanation: str
    confidence: float = Field(ge=0.0, le=100.0)
    supporting_evidence: List[EvidenceCitation] = Field(default_factory=list)
    reasoning_summary: str
    fault_category: FaultCategory = FaultCategory.UNKNOWN
    affected_component: str = "UNKNOWN"
    rank: int = 1                    # 1 = Primary, 2+ = Secondary
    model_config = ConfigDict(frozen=True, from_attributes=True)


class ContributingFactor(BaseModel):
    factor_name: str
    impact_weight: float = Field(ge=0.0, le=1.0)
    description: str
    evidence_keys: List[str] = Field(default_factory=list)
    model_config = ConfigDict(frozen=True, from_attributes=True)


class TimelineEventRef(BaseModel):
    stage: int
    timestamp: str
    event_description: str
    relevance: str
    model_config = ConfigDict(frozen=True, from_attributes=True)


class LLMProviderMetadata(BaseModel):
    provider: str
    model: str
    temperature: float = 0.0
    top_p: float = 1.0
    max_tokens: int = 4096
    prompt_template_version: str = "1.0.0"
    response_schema_version: str = "1.0.0"
    system_prompt_hash: str
    reasoning_engine_version: str = "5.2.0"
    model_config = ConfigDict(frozen=True, from_attributes=True)


class ProviderTelemetry(BaseModel):
    provider_latency_ms: float
    retry_count: int = 0
    timeout_count: int = 0
    fallback_activation: bool = False
    provider_execution_status: str = "SUCCESS"  # SUCCESS, RETRIED_SUCCESS, FALLBACK_EXECUTED, FAILED
    model_config = ConfigDict(frozen=True, from_attributes=True)


class TokenUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float = 0.0
    model_config = ConfigDict(frozen=True, from_attributes=True)


class ConfidenceScoreBreakdown(BaseModel):
    context_completeness_factor: float    # Weight: 0.30
    evidence_citation_factor: float        # Weight: 0.30
    telemetry_consistency_factor: float   # Weight: 0.20
    model_certainty_factor: float         # Weight: 0.20
    raw_score: float
    final_score: float
    model_config = ConfigDict(frozen=True, from_attributes=True)


class HallucinationAssessment(BaseModel):
    groundedness_score: float = Field(ge=0.0, le=100.0)
    total_claims_count: int
    verified_claims_count: int
    flagged_ungrounded_claims: List[str] = Field(default_factory=list)
    verification_status: str               # "VERIFIED", "WARNING_UNGROUNDED_CLAIMS", "FAILED"
    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.2 Root Canonical Output DTO ---

class ReasoningResult(BaseModel):
    """Canonical, immutable output DTO produced by AI Reasoning Engine."""

    reasoning_id: UUID
    incident_id: UUID
    service_id: UUID
    context_hash: str
    provider_type: LLMProviderType
    model_name: str
    reasoning_status: ReasoningStatus

    provider_metadata: LLMProviderMetadata
    provider_telemetry: ProviderTelemetry

    primary_root_cause: RootCauseHypothesis
    secondary_hypotheses: List[RootCauseHypothesis] = Field(default_factory=list)
    contributing_factors: List[ContributingFactor] = Field(default_factory=list)
    reconstructed_timeline: List[TimelineEventRef] = Field(default_factory=list)

    confidence_score: float = Field(ge=0.0, le=100.0)
    confidence_breakdown: ConfidenceScoreBreakdown
    hallucination_assessment: HallucinationAssessment
    token_usage: TokenUsage
    execution_duration_ms: float
    reasoned_at: datetime

    # --- Reserved Future Extensibility Placeholders (Initially None) ---
    reasoning_graph: Optional[Dict[str, Any]] = None
    chain_of_evidence: Optional[List[Dict[str, Any]]] = None
    causal_relationships: Optional[List[Dict[str, Any]]] = None

    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.2 Verification Request & Response Schemas ---

class ReasoningVerifyRequest(BaseModel):
    service_id: UUID
    provider_type: Optional[LLMProviderType] = LLMProviderType.MOCK_FALLBACK
    model_name: Optional[str] = "mock-reasoner-v1"
    latency_ms: Optional[float] = 650.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    use_mock_fallback: Optional[bool] = True
    reset_window: Optional[bool] = True


class ReasoningVerifyResponse(BaseModel):
    success: bool = True
    reasoning_created: bool = True
    provider_used: LLMProviderType
    model_used: str
    execution_duration_ms: float
    confidence_score: float
    primary_root_cause_title: str
    fault_category: FaultCategory
    reasoning_status: ReasoningStatus
    reasoning_result: Optional[ReasoningResult] = None


# --- Sprint 5.3 Remediation Planner Enumerations ---

class ActionType(str, Enum):
    CONTAINMENT = "CONTAINMENT"
    RECOVERY = "RECOVERY"
    SCALING = "SCALING"
    ROLLBACK = "ROLLBACK"
    CONFIGURATION = "CONFIGURATION"
    OBSERVABILITY = "OBSERVABILITY"
    VALIDATION = "VALIDATION"
    COMMUNICATION = "COMMUNICATION"
    PREVENTION = "PREVENTION"


class ActionTimeHorizon(str, Enum):
    IMMEDIATE = "IMMEDIATE"         # 0 - 15 mins
    SHORT_TERM = "SHORT_TERM"       # 15 - 60 mins
    LONG_TERM = "LONG_TERM"         # > 60 mins


class ActionRiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ApprovalLevel(str, Enum):
    NONE = "NONE"
    TEAM_LEAD = "TEAM_LEAD"
    SRE_MANAGER = "SRE_MANAGER"
    DIRECTOR = "DIRECTOR"
    EXECUTIVE = "EXECUTIVE"


class ExecutionMode(str, Enum):
    MANUAL = "MANUAL"
    SEMI_AUTOMATED = "SEMI_AUTOMATED"
    AUTOMATED = "AUTOMATED"


class RemediationPlanStatus(str, Enum):
    READY = "READY"
    TEMPLATE_FALLBACK = "TEMPLATE_FALLBACK"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    FAILED = "FAILED"


# --- Sprint 5.3 Sub-Models ---

class StructuredVerificationCriteria(BaseModel):
    metric: str
    comparison: str                          # "<", ">", "==", "<=", ">="
    expected_value: float
    observation_window_minutes: float = 5.0
    model_config = ConfigDict(frozen=True, from_attributes=True)


class StructuredRollbackValidation(BaseModel):
    validation_id: str
    target_metric: str
    operator: str
    threshold_value: float
    description: str
    model_config = ConfigDict(frozen=True, from_attributes=True)


class RemediationAction(BaseModel):
    action_id: str                            # e.g., "RM-0001", "RM-0002"
    action_type: ActionType
    time_horizon: ActionTimeHorizon
    execution_order: int                      # 1, 2, 3...
    priority_rank: int                        # 1 = Highest priority
    title: str
    description: str
    target_component: str
    fault_category: FaultCategory
    risk_level: ActionRiskLevel
    approval_level: ApprovalLevel
    estimated_duration_minutes: float
    required_teams: List[str] = Field(default_factory=list)
    dependencies: List[str] = Field(default_factory=list)
    rollback_procedure: str
    safety_preconditions: List[str] = Field(default_factory=list)
    verification_criteria: StructuredVerificationCriteria
    expected_health_gain: float
    expected_service_improvement: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


class RollbackStrategy(BaseModel):
    strategy_name: str
    trigger_conditions: List[str] = Field(default_factory=list)
    rollback_steps: List[str] = Field(default_factory=list)
    validation_criteria: List[StructuredRollbackValidation] = Field(default_factory=list)
    estimated_rollback_duration_minutes: float
    data_safety_impact: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


class PlanRiskAssessment(BaseModel):
    overall_plan_risk: ActionRiskLevel
    highest_risk_action_id: str
    blast_radius_risk_score: float = Field(ge=0.0, le=100.0)
    requires_maintenance_window: bool
    risk_mitigation_notes: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.3 Root Canonical DTO ---

class RemediationPlan(BaseModel):
    """Canonical, immutable DTO produced by Sprint 5.3 Remediation Planner."""

    plan_id: UUID
    reasoning_id: UUID
    incident_id: UUID
    service_id: UUID
    context_hash: str
    plan_version: str = "1.0.0"
    planner_version: str = "5.3.0"
    generated_at: datetime
    execution_mode: ExecutionMode = ExecutionMode.MANUAL
    plan_status: RemediationPlanStatus = RemediationPlanStatus.READY

    plan_generation_strategy: Literal["TEMPLATE_BASED"] = "TEMPLATE_BASED"
    deterministic: bool = True

    matched_playbook: str
    playbook_version: str = "1.2.0"
    playbook_confidence: float = Field(ge=0.0, le=100.0)

    primary_fault_category: FaultCategory
    target_service_name: str

    immediate_actions: List[RemediationAction] = Field(default_factory=list)
    short_term_actions: List[RemediationAction] = Field(default_factory=list)
    long_term_actions: List[RemediationAction] = Field(default_factory=list)

    rollback_strategy: RollbackStrategy
    risk_assessment: PlanRiskAssessment

    total_actions: int
    immediate_actions_count: int
    short_term_actions_count: int
    long_term_actions_count: int
    estimated_total_duration_minutes: float
    highest_priority: int
    highest_risk: ActionRiskLevel

    overall_plan_confidence: float = Field(ge=0.0, le=100.0)
    planning_duration_ms: float
    planned_at: datetime

    # --- Reserved Future Extensibility Placeholders (Initially None) ---
    execution_history: Optional[List[Dict[str, Any]]] = None
    approvals: Optional[List[Dict[str, Any]]] = None
    execution_results: Optional[Dict[str, Any]] = None
    automation_metadata: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(frozen=True, from_attributes=True)


# --- Sprint 5.3 Verification Request & Response Schemas ---

class RemediationVerifyRequest(BaseModel):
    service_id: UUID
    fault_category: Optional[FaultCategory] = FaultCategory.LATENCY_SPIKE
    latency_ms: Optional[float] = 950.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True


class RemediationVerifyResponse(BaseModel):
    success: bool = True
    plan_created: bool = True
    planning_duration_ms: float
    plan_size_bytes: int
    overall_plan_confidence: float
    highest_priority_action: str
    total_actions: int
    execution_mode: ExecutionMode = ExecutionMode.MANUAL
    planner_version: str = "5.3.0"
    plan_generation_strategy: Literal["TEMPLATE_BASED"] = "TEMPLATE_BASED"
    deterministic: bool = True
    matched_playbook: str
    playbook_version: str
    playbook_confidence: float
    remediation_plan: Optional[RemediationPlan] = None


# ============================================================================
# SPRINT 5.4 – AI INCIDENT REPORT GENERATOR SCHEMAS
# ============================================================================

class ReportAudience(str, Enum):
    ENGINEER = "ENGINEER"
    EXECUTIVE = "EXECUTIVE"
    COMPLIANCE = "COMPLIANCE"
    CUSTOMER_FACING = "CUSTOMER_FACING"


class ReportQuality(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"


class ReportStatus(str, Enum):
    FINAL = "FINAL"
    DRAFT = "DRAFT"
    ARCHIVED = "ARCHIVED"


class ReportStatistics(BaseModel):
    section_count: int = 10
    report_size_bytes: int
    citation_count: int
    action_count: int
    timeline_event_count: int
    generation_duration_ms: float

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ExecutiveSummarySection(BaseModel):
    title: str
    headline: str
    impact_level: str
    root_cause_summary: str
    recommended_action_summary: str
    total_estimated_recovery_minutes: float
    executive_risk_level: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


class IncidentOverviewSection(BaseModel):
    incident_id: UUID
    organization_id: UUID
    environment_id: UUID
    service_id: UUID
    service_name: str
    incident_title: str
    incident_type: str
    incident_severity: str
    incident_priority: str
    incident_status: str
    recommended_owner: str
    generated_at: datetime

    model_config = ConfigDict(frozen=True, from_attributes=True)


class TechnicalRootCauseSection(BaseModel):
    primary_hypothesis_title: str
    primary_explanation: str
    primary_confidence: float
    fault_category: FaultCategory
    affected_component: str
    reasoning_summary: str
    secondary_hypotheses: List[Dict[str, Any]] = Field(default_factory=list)
    contributing_factors: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class BusinessImpactSection(BaseModel):
    impact_severity: str
    blast_radius_scope: str
    blast_radius_score: float
    business_risk_score: float
    business_risk_level: str
    affected_business_capabilities: List[str] = Field(default_factory=list)
    impacted_services: List[str] = Field(default_factory=list)
    customer_impact_level: str
    operational_impact_level: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


class TimelineSection(BaseModel):
    total_events_count: int
    events: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class EvidenceSummarySection(BaseModel):
    evidence_integrity_verified: bool
    evidence_integrity_hash: str
    logs_summary_count: int
    traces_summary_count: int
    cited_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    active_sla_violations: List[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ConfidenceAssessmentSection(BaseModel):
    context_completeness_score: float
    reasoning_confidence_score: float
    groundedness_score: float
    playbook_match_confidence: float
    overall_plan_confidence: float
    verification_status: str

    model_config = ConfigDict(frozen=True, from_attributes=True)


class RemediationPlanSection(BaseModel):
    matched_playbook: str
    playbook_version: str
    plan_generation_strategy: str = "TEMPLATE_BASED"
    total_actions_count: int
    immediate_actions_count: int
    short_term_actions_count: int
    long_term_actions_count: int
    estimated_total_duration_minutes: float
    immediate_actions: List[Dict[str, Any]] = Field(default_factory=list)
    short_term_actions: List[Dict[str, Any]] = Field(default_factory=list)
    long_term_actions: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class RollbackAndRiskSection(BaseModel):
    strategy_name: str
    overall_plan_risk: str
    highest_risk_action_id: str
    estimated_rollback_duration_minutes: float
    data_safety_impact: str
    trigger_conditions: List[str] = Field(default_factory=list)
    rollback_steps: List[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)


class IncidentReport(BaseModel):
    """Canonical, immutable DTO produced by Sprint 5.4 AI Incident Report Generator."""

    report_id: UUID
    incident_id: UUID
    service_id: UUID
    context_hash: str
    reasoning_id: UUID
    plan_id: UUID
    report_version: str = "1.0.0"
    generator_version: str = "5.4.0"
    generated_at: datetime

    report_generation_strategy: Literal["ASSEMBLY_ONLY"] = "ASSEMBLY_ONLY"
    deterministic: bool = True
    audience: ReportAudience = ReportAudience.ENGINEER
    report_status: ReportStatus = ReportStatus.FINAL
    report_quality: ReportQuality = ReportQuality.COMPLETE
    missing_sections: List[str] = Field(default_factory=list)
    supported_export_formats: List[str] = Field(default_factory=lambda: ["JSON", "PDF", "Markdown"])

    report_hash: str
    section_hashes: Dict[str, str] = Field(default_factory=dict)
    source_provenance: Dict[str, str] = Field(default_factory=dict)

    statistics: ReportStatistics

    executive_summary: ExecutiveSummarySection
    incident_overview: IncidentOverviewSection
    technical_root_cause: TechnicalRootCauseSection
    business_impact: BusinessImpactSection
    timeline: TimelineSection
    evidence_summary: EvidenceSummarySection
    confidence_assessment: ConfidenceAssessmentSection
    remediation_plan: RemediationPlanSection
    rollback_and_risk: RollbackAndRiskSection

    assembly_duration_ms: float
    is_reproducible: bool = True

    # --- Reserved Future Extensibility Placeholders (Initially None) ---
    export_metadata: Optional[Dict[str, Any]] = None
    pdf_render_hash: Optional[str] = None
    audit_trail: Optional[List[Dict[str, Any]]] = None

    model_config = ConfigDict(frozen=True, from_attributes=True)


class ReportVerifyRequest(BaseModel):
    service_id: UUID
    fault_category: Optional[FaultCategory] = FaultCategory.LATENCY_SPIKE
    latency_ms: Optional[float] = 950.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True


class ReportVerifyResponse(BaseModel):
    success: bool = True
    report_created: bool = True
    report_id: UUID
    report_hash: str
    section_hashes: Dict[str, str] = Field(default_factory=dict)
    source_provenance: Dict[str, str] = Field(default_factory=dict)
    report_size_bytes: int
    assembly_duration_ms: float
    generator_version: str = "5.4.0"
    report_generation_strategy: Literal["ASSEMBLY_ONLY"] = "ASSEMBLY_ONLY"
    deterministic: bool = True
    audience: ReportAudience = ReportAudience.ENGINEER
    report_status: ReportStatus = ReportStatus.FINAL
    report_quality: ReportQuality = ReportQuality.COMPLETE
    missing_sections: List[str] = Field(default_factory=list)
    supported_export_formats: List[str] = Field(default_factory=lambda: ["JSON", "PDF", "Markdown"])
    is_reproducible: bool = True
    incident_title: str
    primary_fault_category: FaultCategory
    overall_confidence: float
    incident_report: Optional[IncidentReport] = None

