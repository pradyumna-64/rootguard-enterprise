# Sprint 5.1 – AI Decision Engine: Context Builder (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: Technical Specification for Review
- **Sprint Scope**: 5.1 (Architecture & Technical Design ONLY)
- **Pipeline Stage**: First Subsystem of AI Decision Engine (Sprint 5)
- **Primary Reference Document**: [docs/CONTEXT_BUILDER_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/CONTEXT_BUILDER_SPEC.md)

---

## 1. Purpose and Responsibilities

### 1.1 Purpose
The **Context Builder** is the foundational context-aggregation subsystem of the **AI Decision Engine (Sprint 5)**. It operates as a deterministic, single-pass data fusion engine that ingests domain context DTOs produced across preceding operational and intelligence sprints (`BusinessFlowContext` [Sprint 4.2.1], `ServiceHealthContext` [Sprint 4.2.2], `ImpactContext` [Sprint 4.2.3], `BusinessRiskContext` [Sprint 4.2.4], `IncidentContext` [Sprint 4.3.1], and `EvidenceSummary` [Sprint 4.3.3]).

It validates cross-context structural and identity consistency, handles missing or degraded inputs gracefully with explicit fallback defaults, calculates a normalized **Context Completeness Score** (0.0 to 100.0), and packages all diagnostic, operational, and business telemetry into a single, canonical, immutable `DecisionContext` DTO.

### 1.2 Responsibilities
- **Multi-Context Aggregation & Fusion**: Assembles 6 upstream domain DTOs into a single canonical `DecisionContext` structure.
- **Deterministic Assembly Algorithm**: Executes pure, side-effect-free data transformation logic without non-deterministic algorithms or external AI model invocations.
- **Cross-Context Identity Validation**: Verifies consistency across entity identifiers (`organization_id`, `environment_id`, `service_id`, `business_flow_id`, `incident_id`), timestamp ordering, and hash integrity.
- **Graceful Missing-Context Handling**: Injects standardized fallback placeholders and quality flags when optional or degraded contexts are supplied as `None`.
- **Context Completeness Scoring**: Computes a weighted completeness score (0.0 – 100.0) and assigns a completeness status (`OPTIMAL`, `HIGH`, `PARTIAL`, `CRITICAL_MISSING`).
- **Immutability Guarantees**: Enforces strict immutability (`frozen=True` in Pydantic v2) on output DTOs to prevent downstream mutation during decision-making.
- **Verification REST API**: Exposes an on-demand verification endpoint (`POST /api/v1/ai/context/verify`) to validate context fusion pipelines.

### 1.3 Strict Architectural Boundaries & Exclusions
To ensure strict separation of concerns and deterministic execution:
- **Zero AI/LLM Operations**: The Context Builder performs **no reasoning, inference, ranking, summarization, root cause analysis, confidence estimation, recommendation, or any AI/LLM operations**. Its responsibility is strictly limited to deterministic aggregation, validation, normalization, and immutable `DecisionContext` assembly.
- **NO Generative AI / LLM Invocations**: Zero LLM API calls, prompt templates, tokenizers, or model inference (deferred to **Sprint 5.2 AI Reasoning Engine**).
- **NO Root Cause Analysis or Hypotheses**: Does not infer fault causes, calculate failure probabilities, or perform diagnostic reasoning.
- **NO Remediation / Code Fix Generation**: Does not propose remediation playbooks, infrastructure changes, or code patches (deferred to **Sprint 5.3 Remediation Planner**).
- **NO State Mutation / Database Writes**: Operates purely as a read-only data transformer. Does not mutate database entities or upstream context DTOs.

---

## 2. Pipeline Position

The Context Builder serves as the bridge between **Incident Intelligence (Sprint 4.3)** / **Business Flow Intelligence (Sprint 4.2)** and the **AI Decision Engine (Sprint 5)**:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        UPSTREAM CONTEXT SOURCES                        │
├───────────────────────────────┬────────────────────────────────────────┤
│ Business Flow Mapper          │ BusinessFlowContext  (Sprint 4.2.1)    │
│ Service Health Engine         │ ServiceHealthContext (Sprint 4.2.2)    │
│ Impact Analyzer               │ ImpactContext        (Sprint 4.2.3)    │
│ Business Risk Engine          │ BusinessRiskContext  (Sprint 4.2.4)    │
│ Incident Generator            │ IncidentContext      (Sprint 4.3.1)    │
│ Evidence Summarizer           │ EvidenceSummary      (Sprint 4.3.3)    │
└───────────────┬───────────────┴────────────────────────────────────────┘
                │
                │ (Ingests 6 Upstream DTOs)
                ▼
┌────────────────────────────────────────────────────────────────────────┐
│                      AI DECISION ENGINE (Sprint 5)                     │
│                                                                        │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  Context Builder 🎯 (Sprint 5.1 - Deterministic Data Fusion)       │ │
│ └──────────────────┬─────────────────────────────────────────────────┘ │
│                    │ DecisionContext (Immutable DTO)                   │
│                    ▼                                                   │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  AI Reasoning Engine ⏳          (Sprint 5.2 - LLM RCA & Hypotheses) │ │
│ └──────────────────┬─────────────────────────────────────────────────┘ │
│                    │ RootCauseAnalysis                                 │
│                    ▼                                                   │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  Remediation Planner ⏳          (Sprint 5.3 - Actionable Playbooks) │ │
│ └────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Input / Output DTOs

### 3.1 Input DTOs
The Context Builder consumes 6 standardized DTOs:

| Input DTO | Source Component | Key Fields Consumed | Requirement |
| :--- | :--- | :--- | :--- |
| `IncidentContext` | Incident Generator (Sprint 4.3.1) | `incident_id`, `incident_title`, `incident_type`, `incident_status`, `incident_severity`, `incident_priority`, `recommended_owner`, `generated_at` | **REQUIRED** |
| `EvidenceSummary` | Evidence Summarizer (Sprint 4.3.3) | `summary_id`, `evidence_id`, `executive_summary`, `technical_summary`, `timeline_summary`, `logs_summary`, `traces_summary`, `summary_quality`, `integrity_verified` | **REQUIRED** |
| `BusinessRiskContext` | Business Risk Engine (Sprint 4.2.4) | `business_risk_score`, `business_risk_level`, `business_priority`, `affected_business_capabilities`, `risk_contributors`, `recommended_escalation_level` | **REQUIRED** |
| `ImpactContext` | Impact Analyzer (Sprint 4.2.3) | `impact_severity`, `blast_radius_scope`, `blast_radius_score`, `impacted_downstream_service_names`, `affected_flow_names`, `max_downstream_depth` | **REQUIRED** |
| `ServiceHealthContext` | Service Health Engine (Sprint 4.2.2) | `health_status`, `health_score`, `sla_status`, `latency_current_ms`, `error_rate_pct`, `throughput_rpm`, `active_violations` | **REQUIRED** |
| `BusinessFlowContext` | Business Flow Mapper (Sprint 4.2.1) | `business_flow_id`, `business_flow_name`, `node_id`, `node_name`, `node_criticality`, `is_entry_point`, `upstream_node_ids`, `downstream_node_ids` | **OPTIONAL / CONDITIONAL** |

### 3.2 Output DTO (`DecisionContext`)
The output `DecisionContext` is a canonical, immutable DTO containing 8 structured sub-domains:
1. `context_metadata`: Context ID, assembly timestamp, schema version, completeness score, completeness status, validation status, and SHA-256 fingerprint hash.
2. `incident_overview`: Primary incident details, type, status, severity, priority, owner, and timestamp.
3. `service_and_topology_context`: Service ID, service name, environment ID, business flow ID/name, node criticality, entry point status, and topology bounds.
4. `health_and_sla_context`: Health status, health score, SLA status, current latency, error rate, throughput, and active violations.
5. `impact_and_blast_radius_context`: Impact severity, blast radius scope, blast radius score, impacted downstream services, affected flows, and max depth.
6. `business_risk_context`: Business risk score, risk level, risk contributors, affected business capabilities, customer/operational impact levels, escalation level.
7. `diagnostic_evidence_summary`: Executive summary, technical summary, chronological timeline, top error logs, top trace spans, and evidence hash verification status.
8. `context_quality_assessment`: Missing inputs list, warnings list, component completeness breakdown scores.

---

## 4. DecisionContext Schema Specification

The `DecisionContext` DTO and its supporting sub-models are defined using Pydantic v2 with strict type safety and immutability settings (`ConfigDict(frozen=True)`).

```python
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

# --- Enumerations ---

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


# --- Sub-Models ---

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


# --- Root Canonical DTO ---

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
```

---

## 5. Context Assembly Algorithm

The assembly pipeline follows a strict 7-stage deterministic execution order:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        ASSEMBLY PIPELINE STAGES                        │
├────────────────────────────────────────────────────────────────────────┤
│ Stage 1: Input Ingestion & Sanitization                                │
│ Stage 2: Cross-Context Identity & Boundary Validation                  │
│ Stage 3: Missing Context Fallback & Placeholder Injection              │
│ Stage 4: Sub-Model Domain Extraction & Structuring                     │
│ Stage 5: Completeness & Quality Assessment Computation                 │
│ Stage 6: SHA-256 Fingerprint Hash Generation                           │
│ Stage 7: Immutable DecisionContext Instantiation                       │
└────────────────────────────────────────────────────────────────────────┘
```

### Stage 1: Input Ingestion & Sanitization
Accept inputs (`incident_ctx`, `evidence_sum`, `risk_ctx`, `impact_ctx`, `health_ctx`, `flow_ctx`). Store references and initialize warning and missing-context tracking lists.

### Stage 2: Cross-Context Identity & Boundary Validation
1. Validate primary required DTOs (`incident_ctx`, `evidence_sum`, `risk_ctx`, `impact_ctx`, `health_ctx`). If any required core DTO is missing, mark as missing in `ContextQualityAssessment`.
2. Perform identity cross-checks:
   - Check `incident_ctx.incident_id == evidence_sum.incident_id`.
   - Check `incident_ctx.service_id == health_ctx.service_id == impact_ctx.service_id == risk_ctx.service_id`.
   - Check `incident_ctx.organization_id` & `environment_id` match across all available DTOs.
3. If mismatches are detected, append a detailed warning to `validation_warnings` and set `validation_status = MISMATCH_DETECTED`.

### Stage 3: Missing Context Fallback & Placeholder Injection
If optional DTOs (such as `BusinessFlowContext`) are `None`, inject standardized default values:
- `business_flow_id` $\rightarrow$ `None`
- `business_flow_name` $\rightarrow$ `"UNMAPPED_STANDALONE_SERVICE"`
- `node_criticality` $\rightarrow$ `"UNKNOWN"`
- `is_entry_point` $\rightarrow$ `False`
- Log warning: `"BusinessFlowContext not provided; utilizing default standalone topology mapping."`

If any array fields are unpopulated, inject empty lists `[]` rather than `None`.

### Stage 4: Sub-Model Domain Extraction
Transform each ingested DTO into its corresponding immutable sub-model:
- `IncidentOverview` $\leftarrow$ `incident_ctx`
- `ServiceTopologyContext` $\leftarrow$ `flow_ctx` (or fallback defaults) + `health_ctx`
- `HealthSLAOverview` $\leftarrow$ `health_ctx`
- `ImpactBlastRadiusOverview` $\leftarrow$ `impact_ctx`
- `BusinessRiskOverview` $\leftarrow$ `risk_ctx`
- `DiagnosticEvidenceOverview` $\leftarrow$ `evidence_sum`

### Stage 5: Completeness & Quality Assessment Computation
1. Calculate individual component completeness scores (0.0 to 100.0).
2. Compute the weighted total completeness score $S_{\text{complete}}$ (Section 8).
3. Assign `CompletenessStatus`:
   - $S_{\text{complete}} = 100.0 \rightarrow \text{OPTIMAL}$
   - $85.0 \le S_{\text{complete}} < 100.0 \rightarrow \text{HIGH}$
   - $60.0 \le S_{\text{complete}} < 85.0 \rightarrow \text{PARTIAL}$
   - $S_{\text{complete}} < 60.0 \rightarrow \text{CRITICAL\_MISSING}$

### Stage 6: SHA-256 Fingerprint Hash Generation
Construct a deterministic canonical JSON string representing the assembled sections (excluding `context_hash`) and compute its SHA-256 digest (`context_hash = sha256(canonical_json)`).

### Stage 7: Immutable DecisionContext Instantiation
Construct `ContextMetadata` and instantiate `DecisionContext(...)` with `ConfigDict(frozen=True)`.

---

## 6. Data Validation Rules

The Context Builder enforces strict validation rules during assembly:

1. **Entity Identity Cross-Validation**:
   - `IncidentContext.incident_id == EvidenceSummary.incident_id`
   - `ServiceHealthContext.service_id == ImpactContext.service_id == BusinessRiskContext.service_id == IncidentContext.service_id`
   - `IncidentContext.organization_id == BusinessRiskContext.organization_id`
2. **Evidence Integrity Verification**:
   - `EvidenceSummary.integrity_verified` must be `True`. If `False`, flag warning `"Evidence summary hash verification failed"` and downgrade validation status to `VALIDATED_WITH_WARNINGS`.
3. **Chronological Ordering Validation**:
   - `IncidentContext.generated_at <= EvidenceSummary.generated_at` (or within tolerable clock skew).
4. **Numeric Bounding Rules**:
   - `health_score` $\in [0.0, 100.0]$
   - `blast_radius_score` $\in [0.0, 100.0]$
   - `business_risk_score` $\in [0.0, 100.0]$
   - `completeness_score` $\in [0.0, 100.0]$

---

## 7. Missing-Context Handling

When one or more input DTOs are missing or incomplete, the Context Builder behaves deterministically:

| Missing DTO | Impact on Completeness Score | Fallback Action / Placeholder Injected | Validation Status |
| :--- | :--- | :--- | :--- |
| `BusinessFlowContext` | Score reduced by **10.0** | Set `business_flow_name = "UNMAPPED_STANDALONE_SERVICE"`, `node_criticality = "UNKNOWN"`, `is_entry_point = False`. Add warning. | `VALIDATED_WITH_WARNINGS` |
| `ServiceHealthContext` | Score reduced by **10.0** | Set default `health_status = "UNKNOWN"`, `health_score = 0.0`, `sla_status = "UNKNOWN"`. Add warning. | `VALIDATED_WITH_WARNINGS` |
| `ImpactContext` | Score reduced by **15.0** | Set `impact_severity = "UNKNOWN"`, `blast_radius_scope = "LOCALIZED"`, `blast_radius_score = 0.0`. Add warning. | `VALIDATED_WITH_WARNINGS` |
| `BusinessRiskContext` | Score reduced by **15.0** | Set `business_risk_score = 0.0`, `business_risk_level = "UNKNOWN"`, `business_priority = "P4"`. Add warning. | `VALIDATED_WITH_WARNINGS` |
| `EvidenceSummary` | Score reduced by **25.0** | Set `executive_summary = "EVIDENCE_UNAVAILABLE"`, `summary_quality = "FAILED"`. Add warning. | `VALIDATED_WITH_WARNINGS` |
| `IncidentContext` | Score reduced by **25.0** | Set fallback `incident_title = "UNSTRUCTURED_INCIDENT"`, `incident_severity = "WARNING"`. Add warning. | `VALIDATED_WITH_WARNINGS` |

---

## 8. Context Completeness Scoring

The overall completeness score $S_{\text{complete}}$ is calculated as:

$$S_{\text{complete}} = \sum_{i=1}^{6} (w_i \times c_i)$$

Where $c_i \in [0.0, 1.0]$ represents the quality/presence coefficient of context $i$, and weights $w_i$ are defined as:

| Context Component ($i$) | Weight ($w_i$) | Component Assessment Criteria ($c_i$) |
| :--- | :--- | :--- |
| `IncidentContext` | **0.25** | 1.0 if present & valid; 0.0 if missing. |
| `EvidenceSummary` | **0.25** | 1.0 if present & `integrity_verified=True`; 0.5 if hash invalid; 0.0 if missing. |
| `BusinessRiskContext` | **0.15** | 1.0 if present & valid; 0.0 if missing. |
| `ImpactContext` | **0.15** | 1.0 if present & valid; 0.0 if missing. |
| `ServiceHealthContext` | **0.10** | 1.0 if present & valid; 0.0 if missing. |
| `BusinessFlowContext` | **0.10** | 1.0 if present; 0.0 if absent (standalone service). |

### Status Thresholds
- **`OPTIMAL`**: $S_{\text{complete}} = 100.0$ (All 6 DTOs fully present, valid, and integrity verified).
- **`HIGH`**: $85.0 \le S_{\text{complete}} < 100.0$ (Core DTOs present; optional `BusinessFlowContext` missing or minor warning).
- **`PARTIAL`**: $60.0 \le S_{\text{complete}} < 85.0$ (At least 4 core DTOs present; 1 major DTO degraded or missing).
- **`CRITICAL_MISSING`**: $S_{\text{complete}} < 60.0$ (Multiple core DTOs missing; insufficient context for reliable downstream AI reasoning).

---

## 9. Verification REST API

### Endpoint Signature
`POST /api/v1/ai/context/verify`

### Verification Request DTO (`ContextVerifyRequest`)
```python
class ContextVerifyRequest(BaseModel):
    service_id: UUID
    latency_ms: Optional[float] = 500.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    include_business_flow: Optional[bool] = True
    reset_window: Optional[bool] = True
```

### Verification Response DTO (`ContextVerifyResponse`)
```python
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
```

---

## 10. Performance Requirements

1. **P99 Execution Time < 15ms**: Context assembly, validation, scoring, and hashing must complete in under 15ms P99 (target average < 5ms).
2. **Zero Network / External I/O**: Pure in-memory transformation. No database access or network calls inside the Context Builder assembly algorithm.
3. **Compact Payload Footprint**: Serialized JSON representation of `DecisionContext` target size < 50KB to maintain token-efficient prompt framing in Sprint 5.2.
4. **Zero State Mutation / Thread Safety**: Immutable DTOs (`ConfigDict(frozen=True)`) guarantee thread safety across async event handlers.

---

## 11. Architectural Boundaries Summary

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        ARCHITECTURAL BOUNDARIES                        │
├────────────────────────────────────────────────────────────────────────┤
│ ✅ IN SCOPE (Sprint 5.1):                                              │
│ - Pure Python Pydantic v2 DTO schemas for DecisionContext              │
│ - Deterministic multi-context assembly & fusion service                │
│ - Cross-context identity & schema validation                           │
│ - Standardized missing-context placeholder fallback strategy           │
│ - Weighted completeness scoring algorithm (0.0 to 100.0)               │
│ - SHA-256 context hashing & immutability freeze                        │
│ - Verification API endpoint (/api/v1/ai/context/verify)               │
│ - Comprehensive Pytest suite (test_context_builder.py)                 │
├────────────────────────────────────────────────────────────────────────┤
│ ❌ OUT OF SCOPE (Deferred to Sprint 5.2 / 5.3):                        │
│ - Generative AI / LLM model calls or API integrations                  │
│ - Prompt engineering, template formatting for LLMs                     │
│ - Automated Root Cause Analysis (RCA) hypothesis generation            │
│ - Remediation playbook / action plan creation                          │
│ - Database table migrations (DecisionContext is in-memory DTO)          │
└────────────────────────────────────────────────────────────────────────┘
```
