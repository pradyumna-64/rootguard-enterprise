# Technical Specification – Sprint 5.4: AI Incident Report Generator

## 1. Executive Summary & Component Purpose

The **AI Incident Report Generator** is the fourth and final operational module of the **RootGuard Enterprise AI Decision Engine** (Sprint 5.4). 

Its primary purpose is to synthesize all upstream diagnostic artifacts into a single, canonical, immutable **`IncidentReport`** DTO. It unifies:
1. Multi-context operational data from **Sprint 5.1 Context Builder** (`DecisionContext`).
2. Root cause diagnostic correlation & LLM reasoning from **Sprint 5.2 AI Reasoning Engine** (`ReasoningResult`).
3. Prioritized remediation playbooks & risk assessments from **Sprint 5.3 Remediation Planner** (`RemediationPlan`).

The AI Incident Report Generator produces an executive-ready, technical, and human-auditable post-mortem artifact with cryptographically verifiable per-section integrity.

> [!IMPORTANT]
> ### DETERMINISTIC SYNTHESIS MANDATE (`ASSEMBLY_ONLY`)
> The AI Incident Report Generator performs **assembly and normalization ONLY** (`report_generation_strategy = "ASSEMBLY_ONLY"`, `deterministic = True`). It uses **ZERO generative AI** during report generation. Given identical upstream DTOs (`DecisionContext`, `ReasoningResult`, `RemediationPlan`), the generator guarantees **100% deterministic, 1-to-1 reproducible output**.

> [!CAUTION]
> ### STRICT ARCHITECTURAL BOUNDARY: REPORT ASSEMBLY ONLY
> The AI Incident Report Generator operates strictly as a **deterministic report synthesizer**.
> 
> **PERMITTED (MAY):**
> - Assemble 10 core report sections from upstream DTOs
> - Compute per-section and overall SHA-256 cryptographic hashes
> - Assess report quality and missing section coverage
> - Annotate source provenance metadata for each section
> - Format export metadata for JSON, PDF, and Markdown
> - Classify target audience views (`ENGINEER`, `EXECUTIVE`, `COMPLIANCE`, `CUSTOMER_FACING`)
>
> **PROHIBITED (MUST NOT):**
> - Invoke LLMs or perform new AI reasoning
> - Invent, generate, or alter root cause hypotheses
> - Create or modify remediation actions or rollback steps
> - Execute shell commands, Kubernetes APIs, or Terraform
> - Perform direct infrastructure operations or self-healing loops

---

## 2. Pipeline Position & Data Flow Architecture

```
┌──────────────────────────────┐
│  Sprint 5.1: Context Builder │
└──────────────┬───────────────┘
               │ DecisionContext (Immutable DTO)
               ▼
┌──────────────────────────────┐
│ Sprint 5.2: AI Reasoning Engine│
└──────────────┬───────────────┘
               │ ReasoningResult (Immutable DTO)
               ▼
┌──────────────────────────────┐
│ Sprint 5.3: Remediation Planner│
└──────────────┬───────────────┘
               │ RemediationPlan (Immutable DTO)
               ▼
┌─────────────────────────────────────────────────────────────┐
│          Sprint 5.4: AI INCIDENT REPORT GENERATOR           │
│                                                             │
│ ┌──────────────────────────┐   ┌──────────────────────────┐ │
│ │ Section Normalizer &     │   │ Dual SHA-256 Per-Section │ │
│ │ Provenance Annotator     │   │ & Overall Fingerprinter  │ │
│ └────────────┬─────────────┘   └────────────┬─────────────┘ │
│              └──────────────┬───────────────┘               │
└─────────────────────────────┼───────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│               IncidentReport (Immutable DTO)                │
│                                                             │
│  - metadata (report_id, report_generation_strategy=ASSEMBLY_ONLY│
│    deterministic=True, audience=ENGINEER, status=FINAL)     │
│  - report_quality (COMPLETE, PARTIAL, DEGRADED)             │
│  - per_section_hashes & source_provenance                   │
│  - report_statistics (section_count=10, size_bytes, etc.)   │
│  - supported_export_formats = ["JSON", "PDF", "Markdown"]   │
│  - 10 Core Report Sections                                  │
│  - reserved extensibility placeholders                      │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. Data Contracts & Schemas

### 3.1 Enumerations

#### `ReportAudience`
- `ENGINEER`: Technical SRE / DevOps detailed audience view (Default).
- `EXECUTIVE`: High-level business impact & summary view.
- `COMPLIANCE`: Regulatory audit & governance view.
- `CUSTOMER_FACING`: Sanitized customer incident post-mortem view.

#### `ReportQuality`
- `COMPLETE`: 100% of required sections populated with high evidence completeness (Default).
- `PARTIAL`: Core sections populated, minor optional context missing.
- `DEGRADED`: Missing major upstream section (e.g. business flow context).

#### `ReportStatus`
- `FINAL`: Finalized report ready for distribution/archival (Default).
- `DRAFT`: In-progress draft report.
- `ARCHIVED`: Archived historical post-mortem report.

---

### 3.2 Sub-Models & Report Statistics

#### `ReportStatistics`
```python
class ReportStatistics(BaseModel):
    section_count: int = 10
    report_size_bytes: int
    citation_count: int
    action_count: int
    timeline_event_count: int
    generation_duration_ms: float

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `ExecutiveSummarySection`
```python
class ExecutiveSummarySection(BaseModel):
    title: str
    headline: str
    impact_level: str
    root_cause_summary: str
    recommended_action_summary: str
    total_estimated_recovery_minutes: float
    executive_risk_level: str

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `IncidentOverviewSection`
```python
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
```

#### `TechnicalRootCauseSection`
```python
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
```

#### `BusinessImpactSection`
```python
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
```

#### `TimelineSection`
```python
class TimelineSection(BaseModel):
    total_events_count: int
    events: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `EvidenceSummarySection`
```python
class EvidenceSummarySection(BaseModel):
    evidence_integrity_verified: bool
    evidence_integrity_hash: str
    logs_summary_count: int
    traces_summary_count: int
    cited_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    active_sla_violations: List[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `ConfidenceAssessmentSection`
```python
class ConfidenceAssessmentSection(BaseModel):
    context_completeness_score: float
    reasoning_confidence_score: float
    groundedness_score: float
    playbook_match_confidence: float
    overall_plan_confidence: float
    verification_status: str

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `RemediationPlanSection`
```python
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
```

#### `RollbackAndRiskSection`
```python
class RollbackAndRiskSection(BaseModel):
    strategy_name: str
    overall_plan_risk: str
    highest_risk_action_id: str
    estimated_rollback_duration_minutes: float
    data_safety_impact: str
    trigger_conditions: List[str] = Field(default_factory=list)
    rollback_steps: List[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

---

### 3.3 Root Canonical Output DTO: `IncidentReport`

```python
class IncidentReport(BaseModel):
    """Canonical, immutable DTO produced by Sprint 5.4 AI Incident Report Generator."""

    # --- Report Identifiers & Metadata ---
    report_id: UUID
    incident_id: UUID
    service_id: UUID
    context_hash: str
    reasoning_id: UUID
    plan_id: UUID
    report_version: str = "1.0.0"
    generator_version: str = "5.4.0"
    generated_at: datetime

    # --- Strategy & Quality Annotations ---
    report_generation_strategy: Literal["ASSEMBLY_ONLY"] = "ASSEMBLY_ONLY"
    deterministic: bool = True
    audience: ReportAudience = ReportAudience.ENGINEER
    report_status: ReportStatus = ReportStatus.FINAL
    report_quality: ReportQuality = ReportQuality.COMPLETE
    missing_sections: List[str] = Field(default_factory=list)
    supported_export_formats: List[str] = Field(default_factory=lambda: ["JSON", "PDF", "Markdown"])

    # --- Cryptographic Hashes & Provenance ---
    report_hash: str                            # Overall SHA-256 fingerprint over report payload
    section_hashes: Dict[str, str] = Field(default_factory=dict) # Per-section SHA-256 map
    source_provenance: Dict[str, str] = Field(default_factory=dict) # Section -> Source DTO mapping

    # --- Report Metrics & Statistics ---
    statistics: ReportStatistics

    # --- 10 Core Report Sections ---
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
```

---

## 4. Dual Cryptographic Hashing & Source Provenance

To guarantee report immutability, per-section integrity, and full auditability:

### 4.1 Source Provenance Mapping
Every major section is annotated with its origin:
```json
{
  "executive_summary": "DecisionContext.incident_overview + ReasoningResult.primary_root_cause",
  "incident_overview": "DecisionContext.incident_overview",
  "technical_root_cause": "ReasoningResult.primary_root_cause",
  "business_impact": "DecisionContext.impact_blast_radius + DecisionContext.business_risk",
  "timeline": "DecisionContext.diagnostic_evidence.timeline_summary",
  "evidence_summary": "DecisionContext.diagnostic_evidence",
  "confidence_assessment": "ReasoningResult.confidence_breakdown + RemediationPlan.overall_plan_confidence",
  "remediation_plan": "RemediationPlan.immediate_actions + short_term_actions + long_term_actions",
  "rollback_and_risk": "RemediationPlan.rollback_strategy + RemediationPlan.risk_assessment"
}
```

### 4.2 Per-Section SHA-256 Hashing
A individual SHA-256 fingerprint is calculated for each of the 9 core sub-models before computing the overall `report_hash`.

```python
def compute_section_hash(section_model: BaseModel) -> str:
    canonical_bytes = json.dumps(section_model.model_dump(mode="json"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()

def compute_overall_report_hash(report_dict: Dict[str, Any]) -> str:
    hash_payload = {k: v for k, v in report_dict.items() if k not in ["report_hash", "assembly_duration_ms"]}
    canonical_bytes = json.dumps(hash_payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()
```

---

## 5. Verification Endpoint (`POST /api/v1/ai/report/verify`)

Registered in Swagger OpenAPI under tags `["AI Decision Engine", "Incident Report Generator"]`:

### Request Payload: `ReportVerifyRequest`
```python
class ReportVerifyRequest(BaseModel):
    service_id: UUID
    fault_category: Optional[FaultCategory] = FaultCategory.LATENCY_SPIKE
    latency_ms: Optional[float] = 950.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True
```

### Response Payload: `ReportVerifyResponse`
```python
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
```

---

## 6. Performance & Quality Mandates

1. **Assembly Speed**: Report synthesis execution duration $\le 15$ milliseconds.
2. **Schema Immutability**: $100\%$ Pydantic v2 validation compliance (`frozen=True`).
3. **Reproducibility**: $100\%$ deterministic output for identical input DTOs.
4. **Integrity**: Dual SHA-256 hashing across all sections.

---

## 7. Summary of Non-AI & Non-Execution Safeguards

> [!IMPORTANT]
> The AI Incident Report Generator is an **assembly engine ONLY**. It does **NOT** call LLM APIs, generate new prompts, mutate underlying diagnostic data, or execute infrastructure commands. All data is faithfully synthesized from Sprint 5.1, Sprint 5.2, and Sprint 5.3 inputs.
