# Sprint 5.2 – AI Decision Engine: AI Reasoning Engine (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: Technical Specification for Review
- **Sprint Scope**: 5.2 (Architecture & Technical Design ONLY)
- **Pipeline Stage**: Second Subsystem of AI Decision Engine (Sprint 5)
- **Primary Reference Document**: [docs/AI_REASONING_ENGINE_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/AI_REASONING_ENGINE_SPEC.md)

---

## 1. Purpose and Responsibilities

### 1.1 Purpose
The **AI Reasoning Engine** is the core diagnostic, root cause analysis (RCA), and hypothesis generation subsystem of the **AI Decision Engine (Sprint 5)**. It ingests canonical, immutable `DecisionContext` DTOs produced by the **Context Builder (Sprint 5.1)**, formats structured prompt payloads across 9 deterministic context sections, dispatches reasoning requests through a unified provider adapter architecture (supporting OpenAI, Azure OpenAI, Ollama, and Anthropic), enforces strict schema-bound JSON outputs, validates evidence citations against input telemetry, computes multi-factor confidence scores, and produces an immutable `ReasoningResult` DTO.

### 1.2 Responsibilities
- **Multi-Provider LLM Abstraction**: Implements a unified adapter pattern supporting OpenAI, Azure OpenAI, Ollama, Anthropic, and Mock/Rule-based Fallback providers.
- **Deterministic Generation & Prompt Framing**: Enforces zero-temperature (`temperature = 0.0`, `top_p = 1.0`) deterministic reasoning to ensure auditability, reproducibility, and consistent diagnostic outcomes for identical operational telemetry.
- **Structured Root Cause Hypothesis Generation**: Identifies primary and secondary root cause hypotheses formatted in a strict, standardized object schema (`title`, `explanation`, `confidence`, `supporting_evidence`, `reasoning_summary`).
- **Evidence Citation & Traceability Validation**: Verifies that every hypothesis explicitly references valid telemetry evidence keys (`log_id`, `span_id`, `metric_name`, `sla_violation`, `timeline_stage`) present in `DecisionContext`, rejecting hallucinated identifiers.
- **Strict Response Validation Pipeline**: Enforces a multi-stage validation check (JSON schema compliance, required fields, confidence range $[0.0, 100.0]$, citation existence) before accepting LLM output.
- **Comprehensive Provider & Execution Telemetry**: Tracks provider latency, retry count, timeout count, fallback activation status, token counts (`input_tokens`, `output_tokens`, `total_tokens`), and estimated cost in USD.
- **Anti-Hallucination & Guardrail Enforcement**: Neutralizes ungrounded claims, enforces zero-external-knowledge boundaries, and redacts sensitive credentials.
- **Future Extensibility Support**: Reserves optional placeholder fields (`reasoning_graph`, `chain_of_evidence`, `causal_relationships`) for future releases without early execution overhead.
- **Verification REST API**: Exposes an on-demand verification endpoint (`POST /api/v1/ai/reasoning/verify`) to validate reasoning pipelines and provider health.

### 1.3 Strict Architectural Boundaries & Exclusions
To maintain modularity and strict separation of concerns:
- **REASONING ONLY — NO REMEDIATION ACTIONS**: The AI Reasoning Engine performs diagnostic root cause analysis, evidence correlation, confidence estimation, and structured reasoning output **ONLY**. It **DOES NOT generate remediation steps, infrastructure actions, code patches, playbooks, or execution plans**. All remediation planning and playbook generation remain exclusively in **Sprint 5.3 Remediation Planner**.
- **NO Direct Database Mutations**: Operates statelessly on input `DecisionContext` DTOs without writing to operational database tables.
- **NO Raw Telemetry Ingestion**: Consumes packaged `DecisionContext` DTOs only; does not query raw database streams or external telemetry stores directly.

---

## 2. Pipeline Position

The AI Reasoning Engine operates as the core intelligence layer between **Context Builder (Sprint 5.1)** and **Remediation Planner (Sprint 5.3)**:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                      AI DECISION ENGINE (Sprint 5)                     │
│                                                                        │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  Context Builder ✅               (Sprint 5.1 - Deterministic Fusion) │ │
│ └──────────────────┬─────────────────────────────────────────────────┘ │
│                    │ DecisionContext (Immutable DTO)                   │
│                    ▼                                                   │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  AI Reasoning Engine 🎯          (Sprint 5.2 - LLM RCA & Hypotheses) │ │
│ └──────────────────┬─────────────────────────────────────────────────┘ │
│                    │ ReasoningResult (Immutable DTO)                   │
│                    ▼                                                   │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │  Remediation Planner ⏳          (Sprint 5.3 - Actionable Playbooks) │ │
│ └────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Input / Output DTO Specifications

### 3.1 Input DTO (`DecisionContext`)
Ingests the canonical, immutable `DecisionContext` DTO generated by Sprint 5.1.

### 3.2 Output DTO (`ReasoningResult`)
The `ReasoningResult` is an immutable Pydantic v2 DTO (`ConfigDict(frozen=True)`):

```python
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class LLMProviderType(str, Enum):
    OPENAI = "OPENAI"
    AZURE_OPENAI = "AZURE_OPENAI"
    OLLAMA = "OLLAMA"
    ANTHROPIC = "ANTHROPIC"
    MOCK_FALLBACK = "MOCK_FALLBACK"


class ReasoningStatus(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
    FALLBACK_TRIGGERED = "FALLBACK_TRIGGERED"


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
    provider_execution_status: str = "SUCCESS" # SUCCESS, RETRIED_SUCCESS, FALLBACK_EXECUTED, FAILED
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
```

---

## 4. Deterministic Generation Settings & Rationale

### 4.1 Default Generation Configuration
- `temperature = 0.0`: Forces greedy sampling to eliminate non-deterministic sampling variance.
- `top_p = 1.0`: Standard nucleus sampling bound.
- `max_tokens = 4096`: Generous token boundary for detailed structured output.

### 4.2 Architectural Rationale for Deterministic Generation
In automated enterprise incident management:
1. **Auditability & Compliance**: Regulated enterprise environments require that repeating an analysis on identical incident telemetry yields the exact same root cause conclusions.
2. **Reproducibility**: Debugging AI reasoning failures requires deterministic prompt replay.
3. **Consistency Across Escalation Tiers**: Engineering teams receiving automated executive escalation summaries must obtain stable diagnostic findings.

---

## 5. Prompt Architecture & Construction Specification

### 5.1 Structured Prompt Construction Sections
The user prompt is constructed deterministically into 9 explicit, demarcated sections:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                   DETERMINISTIC PROMPT SECTIONS                        │
├────────────────────────────────────────────────────────────────────────┤
│ 1. SYSTEM INSTRUCTIONS (Persona, Non-Remediation Mandate, JSON Schema) │
│ 2. INCIDENT OVERVIEW   (Incident ID, Title, Type, Status, Severity)    │
│ 3. SERVICE HEALTH     (Health Status/Score, SLA Status, Latency, Errors)│
│ 4. BUSINESS IMPACT     (Blast Radius Score, Downstream Services)       │
│ 5. BUSINESS RISK       (Risk Score/Level, Business Capabilities)       │
│ 6. TIMELINE            (7-Stage Chronological Event Reconstruction)     │
│ 7. METRICS             (P95 Latency, Error Rate %, Throughput RPM)      │
│ 8. LOGS                (Correlated Error Logs & Exception Snippets)    │
│ 9. TRACES              (Correlated Distributed Trace Spans & Latency)  │
└────────────────────────────────────────────────────────────────────────┘
```

### 5.2 System Prompt Specification
```text
You are the RootGuard Enterprise AI Diagnostic Specialist.
Your task is to analyze the provided DecisionContext payload and generate a structured root cause analysis.

STRICT OPERATIONAL RULES:
1. REASONING ONLY: Do NOT generate remediation steps, recovery actions, playbooks, infrastructure changes, or code fixes. Limit your response strictly to root cause analysis, supporting evidence citations, contributing factors, and confidence estimation.
2. CITATION MANDATE: Every root cause hypothesis MUST explicitly cite valid evidence elements (log_id, span_id, metric_name, sla_violation, timeline_stage) from the provided DecisionContext.
3. ZERO EXTERNAL KNOWLEDGE: Do not assume or infer external infrastructure details not present in the payload.
4. DETERMINISTIC JSON OUTPUT: Respond ONLY with valid, parseable JSON matching the required RootCauseHypothesis schema.
```

---

## 6. Evidence Citation Validation & Strict Response Pipeline

### 6.1 Supported Citation Types
1. `log_id`: Refers to `DiagnosticEvidenceOverview.logs_summary[].log_id` (e.g. `"log-86f39228b787"`).
2. `span_id`: Refers to `DiagnosticEvidenceOverview.traces_summary[].span_id` (e.g. `"sp-fa1f9d48"`).
3. `metric_name`: Refers to metric keys in `HealthSLAOverview` (e.g. `"latency_p95_ms"`, `"error_rate_pct"`).
4. `sla_violation`: Refers to items in `HealthSLAOverview.active_violations` (e.g. `"LATENCY_SLA_EXCEEDED"`).
5. `timeline_stage`: Refers to stage numbers in `DiagnosticEvidenceOverview.timeline_summary` (e.g. `"stage_3"`).

### 6.2 Validation Execution Pipeline

Before accepting any LLM response, the engine executes a strict 5-step response validation pipeline:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                   STRICT RESPONSE VALIDATION PIPELINE                  │
├────────────────────────────────────────────────────────────────────────┤
│ Step 1: JSON Schema Validation (Validate Pydantic types & structure)   │
│ Step 2: Required Fields Check  (title, explanation, confidence, etc.)  │
│ Step 3: Range Bounding Check   (confidence in [0.0, 100.0])            │
│ Step 4: Citation Existence Check (Verify keys against DecisionContext) │
│ Step 5: Hallucination Rejection (Reject invalid keys & re-evaluate)   │
└────────────────────────────────────────────────────────────────────────┘
```

- **Citation Verification Algorithm**:
  For each `supporting_evidence` item:
  - Check if `evidence_key` exists in the ingested `DecisionContext`.
  - If exists: set `is_verified = True`.
  - If missing: set `is_verified = False`, increment `flagged_ungrounded_claims`, and penalize `groundedness_score`.
  - If `groundedness_score < 50.0`, reject response and trigger exponential backoff retry or fallback.

---

## 7. LLM Provider Abstraction & Telemetry

### 7.1 Adapter Pattern Implementation
Decouples LLM implementations via `LLMProviderAdapter` base class:
- `OpenAIAdapter`: `gpt-4o` / `gpt-4o-mini`
- `AzureOpenAIAdapter`: Azure OpenAI Service deployments
- `OllamaAdapter`: Local Ollama endpoints (`llama3:8b`)
- `AnthropicAdapter`: `claude-3-5-sonnet`
- `MockReasoningAdapter`: Deterministic fallback reasoner

### 7.2 Telemetry & Token Cost Tracking
Every execution records `ProviderTelemetry` and `TokenUsage`:
- `provider_latency_ms`: Duration of LLM API network call.
- `retry_count`: Number of backoff retries executed (0 to 2).
- `timeout_count`: Number of HTTP timeout events encountered.
- `fallback_activation`: `True` if `MockReasoningAdapter` fallback was triggered.
- `provider_execution_status`: Status string (`SUCCESS`, `RETRIED_SUCCESS`, `FALLBACK_EXECUTED`, `FAILED`).
- `input_tokens`, `output_tokens`, `total_tokens`, `estimated_cost_usd`.

---

## 8. Confidence Scoring Methodology

$$S_{\text{confidence}} = (0.30 \cdot F_{\text{context}}) + (0.30 \cdot F_{\text{citation}}) + (0.20 \cdot F_{\text{consistency}}) + (0.20 \cdot F_{\text{certainty}})$$

Where:
- $F_{\text{context}}$: `DecisionContext.metadata.completeness_score`
- $F_{\text{citation}}$: Groundedness score from evidence verification ($\frac{\text{Verified Citations}}{\text{Total Citations}} \times 100.0$)
- $F_{\text{consistency}}$: Cross-telemetry alignment score
- $F_{\text{certainty}}$: Model self-reported confidence for primary hypothesis

---

## 9. Future Extensibility Placeholders

To ensure smooth future enhancements without breaking API contracts:
- `reasoning_graph: Optional[Dict[str, Any]] = None`
- `chain_of_evidence: Optional[List[Dict[str, Any]]] = None`
- `causal_relationships: Optional[List[Dict[str, Any]]] = None`

These fields are explicitly reserved in `ReasoningResult` schema and serialized as `null` until future releases.

---

## 10. Security, Privacy & Guardrail Defenses

1. **Prompt Injection Neutralization**: Strips delimiters like `<|im_start|>`, `[INST]`, ````json`.
2. **Secret & Credential Redaction**: Replaces API keys, bearer tokens, passwords, and IP addresses with `[REDACTED_SECRET]`.
3. **Data Minimization**: Passes diagnostic telemetry only; excludes raw PII and customer DB tables.

---

## 11. Verification REST API

### Endpoint Signature
`POST /api/v1/ai/reasoning/verify`

### Request DTO (`ReasoningVerifyRequest`)
```python
class ReasoningVerifyRequest(BaseModel):
    service_id: UUID
    provider_type: Optional[LLMProviderType] = LLMProviderType.MOCK_FALLBACK
    model_name: Optional[str] = "mock-reasoner-v1"
    latency_ms: Optional[float] = 650.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True
```

### Response DTO (`ReasoningVerifyResponse`)
```python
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
```

---

## 12. Architectural Boundaries Summary

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        ARCHITECTURAL BOUNDARIES                        │
├────────────────────────────────────────────────────────────────────────┤
│ ✅ IN SCOPE (Sprint 5.2):                                              │
│ - Pydantic v2 DTO schemas for ReasoningResult and supporting models    │
│ - Structured Root Cause Schema (title, explanation, confidence, etc.)  │
│ - LLM Provider Metadata (provider, model, temp=0.0, top_p=1.0, etc.) │
│ - Prompt Versioning (system_prompt_hash, prompt_template_version)      │
│ - Evidence Citation Validation (log_id, span_id, metric_name, etc.)    │
│ - Strict Response Validation (JSON schema, fields, range, citations)   │
│ - Provider Telemetry (latency, retries, timeouts, fallback_activation) │
│ - Token Usage & Cost Tracking (input/output tokens, cost in USD)       │
│ - 9-Section Deterministic Prompt Construction                          │
│ - Reserved Future Extensibility Placeholders (initially null)          │
│ - Verification API (/api/v1/ai/reasoning/verify)                      │
│ - Pytest suite (test_ai_reasoning_engine.py)                           │
├────────────────────────────────────────────────────────────────────────┤
│ ❌ OUT OF SCOPE (Deferred to Sprint 5.3):                               │
│ - Remediation playbook / action plan creation                          │
│ - Code patch, infrastructure config, or script generation              │
│ - Automated remediation workflow execution or approval management      │
└────────────────────────────────────────────────────────────────────────┘
```
