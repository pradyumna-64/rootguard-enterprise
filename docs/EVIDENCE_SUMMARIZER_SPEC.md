# Sprint 4.3.3 – Evidence Summarizer (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: Updated Draft for Final Review (Approved with Revisions)
- **Sprint Scope**: 4.3.3 (Architecture & Technical Design ONLY)
- **Pipeline Stage**: Third and Final Stage of Incident Intelligence (Sprint 4.3)
- **Primary Reference Document**: [docs/EVIDENCE_SUMMARIZER_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/EVIDENCE_SUMMARIZER_SPEC.md)

---

## 1. Purpose and Responsibilities

### 1.1 Purpose
The **Evidence Summarizer** is the final component of the **Incident Intelligence (Sprint 4.3)** subsystem. It consumes the immutable `IncidentEvidence` entity produced by the **Evidence Store [Sprint 4.3.2]**, verifies evidence SHA-256 integrity, applies deterministic prioritization and template algorithms, constructs a chronological diagnostic timeline, and produces a structured, engineer-readable `EvidenceSummary` DTO.

### 1.2 Responsibilities
- **SHA-256 Integrity & Version Verification**: Validate evidence payload checksum, version, and record verification timestamp (`hash_verified_at`, `verified_version`) before summarization to prevent corrupt or tampered diagnostics from entering engineer workflows.
- **Deterministic Data Prioritization**: Rank and top-N filter diagnostic metrics (max 5), error logs (max 10), trace spans (max 10), and business capabilities by severity and impact score.
- **Chronological Timeline Construction**: Build a 7-stage deterministic diagnostic timeline mapping events from raw telemetry capture through evidence verification, referencing authoritative timestamp sources.
- **Template-Based Summary Generation**: Populate structured templates for Executive, Technical, Business, Impact, and Timeline sections without natural language generative AI models.
- **Explicit Placeholder Generation**: Generate explicit, structured placeholder sections for any missing evidence sources (`COMPLETE`, `PARTIAL`, `DEGRADED`, `FAILED`).
- **On-Demand & Cached Persistence**: Generate summaries on-demand while persisting immutable summary entities in the `incident_summaries` PostgreSQL table.
- **Handoff to AI Decision Engine**: Pass verified `EvidenceSummary` packages downstream to **Sprint 5 (AI Decision Engine)** for root cause analysis and remediation playbooks.

### 1.3 Boundaries & Exclusions (Deferred Exclusively to Sprint 5)
To maintain strict component boundaries:
- **No AI / LLM Model Invocations**: Does not use generative AI models (OpenAI, Gemini, Claude, etc.) or LLM prompts.
- **No Automated Root Cause Analysis**: Does not infer, hypothesize, or state root causes of service failures (deferred to **Sprint 5 AI Decision Engine**).
- **No Remediation / Code Fix Generation**: Does not propose code patches, configuration changes, or infrastructure playbooks (deferred to **Sprint 5 AI Decision Engine**).
- **No Incident / Evidence Mutation**: Read-only consumer of `IncidentEvidence`. Never modifies existing incidents or evidence records.

---

## 2. Pipeline Position

The Evidence Summarizer is positioned as the bridge between Incident Intelligence and the AI Decision Engine:

```
Telemetry Event
       │
       ▼
┌───────────────────────────────┐
│  Business Flow Mapper ✅      │  (Sprint 4.2.1 - Context Resolution)
└───────────────┬───────────────┘
                │ BusinessFlowContext
                ▼
┌───────────────────────────────┐
│  Service Health Engine ✅      │  (Sprint 4.2.2 - Health & SLA Evaluation)
└───────────────┬───────────────┘
                │ ServiceHealthContext
                ▼
┌───────────────────────────────┐
│  Impact Analyzer ✅           │  (Sprint 4.2.3 - Cascading Impact Analysis)
└───────────────┬───────────────┘
                │ ImpactContext
                ▼
┌───────────────────────────────┐
│  Business Risk Engine ✅      │  (Sprint 4.2.4 - Risk & Escalation)
└───────────────┬───────────────┘
                │ BusinessRiskContext
                ▼
┌───────────────────────────────┐
│  Incident Generator ✅        │  (Sprint 4.3.1 - Incident Creation)
└───────────────┬───────────────┘
                │ IncidentContext
                ▼
┌───────────────────────────────┐
│  Evidence Store ✅            │  (Sprint 4.3.2 - Evidence Capture & Persistence)
└───────────────┬───────────────┘
                │ IncidentEvidence
                ▼
┌───────────────────────────────┐
│  Evidence Summarizer 🎯       │  (Sprint 4.3.3 - Evidence Compression & Summarization)
└───────────────┬───────────────┘
                │ EvidenceSummary
                ▼
┌───────────────────────────────┐
│  AI Decision Engine ⏳        │  (Sprint 5 - Root Cause Analysis & Remediation)
└───────────────────────────────┘
```

---

## 3. Inputs

The Evidence Summarizer consumes `IncidentEvidence` as its primary input:

| Field | Source Type | Usage in Evidence Summarizer |
| :--- | :--- | :--- |
| `evidence_id` | UUID | Primary link to source evidence record. |
| `incident_id` | UUID | Primary link to parent incident entity. |
| `evidence_version` | int | Verified version number for audit trail. |
| `integrity_hash` | str | Validated against computed SHA-256 payload checksum. |
| `metrics_snapshot` | Dict[str, Any] | Summarized into `metrics_summary` table. |
| `service_health_snapshot` | Dict[str, Any] | Summarized into `health_summary`. |
| `impact_snapshot` | Dict[str, Any] | Summarized into `impact_summary` and affected service lists. |
| `business_risk_snapshot` | Dict[str, Any] | Summarized into `business_risk_summary` and capability lists. |
| `topology_snapshot` | Dict[str, Any] | Summarized into `topology_summary` DAG outline. |
| `log_metadata` | List[Dict] | Top 10 error logs sorted by severity/recency. |
| `trace_metadata` | List[Dict] | Top 10 trace spans sorted by latency/error status. |

---

## 4. Output DTO (`EvidenceSummary`)

### 4.1 Enums Definition

```python
class SummaryStatus(str, Enum):
    GENERATED = "GENERATED"
    CACHED = "CACHED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"

class SummaryQuality(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
```

### 4.2 Output DTO Schema Definition

```python
class EvidenceSummary(BaseModel):
    """Immutable DTO representing a structured, template-generated evidence summary for engineers."""

    summary_id: UUID
    incident_id: UUID
    evidence_id: UUID
    summary_version: int = 1
    template_version: str = "1.0"

    executive_summary: str
    technical_summary: str
    timeline_summary: List[Dict[str, Any]] = Field(default_factory=list)

    primary_service: str
    affected_services: List[str] = Field(default_factory=list)
    affected_business_capabilities: List[str] = Field(default_factory=list)

    health_summary: Dict[str, Any] = Field(default_factory=dict)
    impact_summary: Dict[str, Any] = Field(default_factory=dict)
    business_risk_summary: Dict[str, Any] = Field(default_factory=dict)
    topology_summary: Dict[str, Any] = Field(default_factory=dict)
    metrics_summary: Dict[str, Any] = Field(default_factory=dict)
    logs_summary: List[Dict[str, Any]] = Field(default_factory=list)
    traces_summary: List[Dict[str, Any]] = Field(default_factory=list)

    severity_summary: str
    escalation_summary: str

    # Integrity Metadata
    integrity_verified: bool = True
    evidence_integrity_hash: str
    hash_verified_at: datetime
    verified_version: int

    summary_status: SummaryStatus = SummaryStatus.GENERATED
    summary_quality: SummaryQuality = SummaryQuality.COMPLETE
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

---

## 5. Deterministic Summarization Rules

Zero machine learning or probabilistic algorithms are used. Data is prioritized deterministically:

1. **Metrics Prioritization**:
   - Primary metric: Error Rate (`error_rate_pct`).
   - Secondary metric: P95 Latency (`latency_p95_ms`).
   - Tertiary metric: Current Latency (`latency_current_ms`).
   - Quaternary metric: Throughput (`throughput_rpm`).
2. **Logs Prioritization**:
   - Filter logs where `severity_level` in `["FATAL", "ERROR"]`.
   - Sort by timestamp descending (most recent first).
   - Cap at top 10 log entries.
3. **Traces Prioritization**:
   - Filter traces with `status_code >= 500` or `duration_ms > 200.0`.
   - Sort by `duration_ms` descending (slowest span first).
   - Cap at top 10 trace span entries.
4. **Service & Capability Ordering**:
   - Sort affected services by downstream cascade depth. Primary service is listed first.
   - Sort business capabilities by financial/strategic domain priority matrix.

---

## 6. Authoritative Timeline Construction

Constructs a 7-stage deterministic diagnostic timeline mapping the incident life cycle, referencing authoritative timestamp sources:

| Stage Index | Diagnostic Pipeline Stage | Authoritative Timestamp Field | Description |
| :---: | :--- | :--- | :--- |
| **1** | Telemetry Event Capture | `TelemetryEvent.timestamp` | Ingress of telemetry sample into BFIE pipeline. |
| **2** | Business Flow Mapping | `BusinessFlowContext.mapped_at` | Resolution of service to business flow topology node. |
| **3** | Service Health Evaluation | `ServiceHealthContext.evaluated_at` | Health score calculation and active SLA violation check. |
| **4** | Cascading Impact Analysis | `ImpactContext.analyzed_at` | Downstream graph traversal and blast radius calculation. |
| **5** | Business Risk Evaluation | `BusinessRiskContext.evaluated_at` | Risk score computation and escalation assignment. |
| **6** | Incident Generation | `IncidentContext.created_at` | Incident deduplication check and entity instantiation. |
| **7** | Evidence Store & Verification | `IncidentEvidence.created_at` / `hash_verified_at` | Snapshot persistence and SHA-256 integrity validation. |

---

## 7. Deterministic Section Ordering & Summary Templates

### 7.1 Deterministic Section Ordering
The output summary sections are ordered deterministically to maximize readability for operational engineers:
1. **Executive Summary**
2. **Severity & Escalation Summary**
3. **Technical Summary**
4. **Health Summary**
5. **Impact & Blast Radius Summary**
6. **Business Risk & Capability Summary**
7. **Topology Summary**
8. **Metrics Summary**
9. **Log Metadata Summary**
10. **Trace Metadata Summary**
11. **Timeline Summary**

### 7.2 Summary Templates
- **Executive Summary**:
  $$\text{ExecSummary} = \text{f"[{severity}] Incident on primary service '{primary\_service}' in business flow '{flow\_name}'. Business Risk Score is {risk\_score:.1f}/100.0 ({risk\_level} risk level). Recommended escalation: {escalation\_level}."}$$
- **Technical Summary**:
  $$\text{TechSummary} = \text{f"Service '{primary\_service}' experienced {health\_status} state with health score {health\_score:.1f}/100.0. Current latency: {latency\_ms:.1f}ms (P95: {p95\_ms:.1f}ms), Error Rate: {error\_rate:.1f}%. SLA Status: {sla\_status}. Active Violations: {violations\_str}."}$$
- **Impact Summary**:
  $$\text{ImpactSummaryText} = \text{f"Operational Blast Radius: {blast\_score:.1f}/100.0 ({blast\_scope}). Entry point impacted: {entry\_impacted}. Total affected microservices: {len(affected\_services)}. Affected capabilities: {caps\_str}."}$$

---

## 8. Missing Data & Explicit Placeholder Generation

When diagnostic data sources are missing or incomplete, explicit structured placeholder sections are generated rather than omitting sections or raising silent null exceptions:

- **Missing Telemetry Metrics**:
  Generate explicit section: `metrics_summary = {"status": "UNAVAILABLE", "placeholder": "[METRICS_UNAVAILABLE: No metric samples recorded in evaluation window]"}`. Set `summary_quality = SummaryQuality.PARTIAL`.
- **Missing Log Metadata**:
  Generate explicit section: `logs_summary = [{"log_id": "PLACEHOLDER", "severity_level": "INFO", "message": "[LOGS_UNAVAILABLE: No error logs recorded for incident timeframe]"}]`.
- **Missing Trace Metadata**:
  Generate explicit section: `traces_summary = [{"trace_id": "PLACEHOLDER", "duration_ms": 0.0, "status_code": 0, "operation_name": "[TRACES_UNAVAILABLE: No trace spans captured for incident timeframe]"}]`.
- **Missing Topology Snapshot**:
  Generate explicit section: `topology_summary = {"status": "UNMAPPED", "placeholder": "[TOPOLOGY_UNAVAILABLE: Business flow DAG resolution unavailable]"}`. Set `summary_quality = SummaryQuality.DEGRADED`.

---

## 9. Integrity Verification Protocol

Before summarization begins:
1. Recompute SHA-256 checksum over snapshot payloads in `IncidentEvidence`.
2. Compare recomputed hash against `IncidentEvidence.integrity_hash`.
3. Set `integrity_verified = True`, `hash_verified_at = datetime.now(timezone.utc)`, and `verified_version = IncidentEvidence.evidence_version`.
4. If mismatch detected:
   - Abort summary generation.
   - Set `integrity_verified = False`, `summary_status = INTEGRITY_FAILED`, and `summary_quality = SummaryQuality.FAILED`.
   - Raise `IntegrityVerificationError`.
   - Increment metric `rootguard_integrity_verification_failures_total`.

---

## 10. Storage Strategy & Relational Schema

### 10.1 Architectural Decision: On-Demand + Cached Persistence
Summaries are generated on-demand when requested via API and cached in PostgreSQL table `incident_summaries` to eliminate duplicate computation for identical evidence versions.

### 10.2 PostgreSQL Relational Schema
```sql
CREATE TABLE IF NOT EXISTS incident_summaries (
    summary_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    evidence_id UUID NOT NULL REFERENCES incident_evidence(evidence_id) ON DELETE CASCADE,
    summary_version INT NOT NULL DEFAULT 1,
    template_version VARCHAR(20) NOT NULL DEFAULT '1.0',
    executive_summary TEXT NOT NULL,
    technical_summary TEXT NOT NULL,
    timeline_summary JSONB NOT NULL DEFAULT '[]'::jsonb,
    primary_service VARCHAR(255) NOT NULL,
    affected_services JSONB NOT NULL DEFAULT '[]'::jsonb,
    affected_business_capabilities JSONB NOT NULL DEFAULT '[]'::jsonb,
    health_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    impact_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    business_risk_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    topology_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    metrics_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    logs_summary JSONB NOT NULL DEFAULT '[]'::jsonb,
    traces_summary JSONB NOT NULL DEFAULT '[]'::jsonb,
    severity_summary VARCHAR(50) NOT NULL,
    escalation_summary VARCHAR(50) NOT NULL,
    integrity_verified BOOLEAN NOT NULL DEFAULT TRUE,
    evidence_integrity_hash VARCHAR(64) NOT NULL,
    hash_verified_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verified_version INT NOT NULL DEFAULT 1,
    summary_status VARCHAR(30) NOT NULL DEFAULT 'GENERATED',
    summary_quality VARCHAR(30) NOT NULL DEFAULT 'COMPLETE',
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_summaries_incident_id ON incident_summaries(incident_id);
CREATE INDEX idx_summaries_evidence_id ON incident_summaries(evidence_id);
CREATE INDEX idx_summaries_primary_service ON incident_summaries(primary_service);
```

---

## 11. Verification API Endpoint

- **HTTP Method**: `POST`
- **Path**: `/api/v1/incidents/summary/verify`
- **Tags**: `["Incident Intelligence", "Evidence Summarizer"]`

### Request Schema (`SummaryVerifyRequest`)
```json
{
  "service_id": "e9e0337d-a4a1-40dc-99f9-94bd4b86591e",
  "latency_ms": 500.0,
  "status_code": 500,
  "is_error": true,
  "reset_window": true
}
```

### Extended Response Schema (`SummaryVerifyResponse`)
```json
{
  "success": true,
  "summary_created": true,
  "summary_generation_time_ms": 1.45,
  "integrity_verified": true,
  "summary_quality": "COMPLETE",
  "summary_size_bytes": 4820,
  "section_count": 11,
  "generation_steps": [
    "VERIFY_SHA256_HASH",
    "EXTRACT_SNAPSHOTS",
    "FILTER_TOP_METRICS",
    "FILTER_TOP_LOGS",
    "FILTER_TOP_TRACES",
    "BUILD_CHRONOLOGICAL_TIMELINE",
    "RENDER_SUMMARY_TEMPLATES",
    "PERSIST_SUMMARY"
  ],
  "summary": {
    "summary_id": "91a82910-1829-419b-a192-3849102c9182",
    "incident_id": "a484ab85-c151-44f1-a7e4-d949ee05c148",
    "evidence_id": "893ab71a-2819-4819-91ab-381910c9182a",
    "summary_version": 1,
    "template_version": "1.0",
    "executive_summary": "[CRITICAL] Incident on primary service 'Customer' in business flow 'E-Commerce Checkout'. Business Risk Score is 100.0/100.0 (CRITICAL risk level). Recommended escalation: EXECUTIVE.",
    "technical_summary": "Service 'Customer' experienced CRITICAL state with health score 0.0/100.0. Current latency: 500.0ms (P95: 500.0ms), Error Rate: 100.0%. SLA Status: VIOLATED. Active Violations: HIGH_ERROR_RATE, LATENCY_SLA_VIOLATED, SERVICE_CRITICAL.",
    "primary_service": "Customer",
    "affected_services": ["Customer", "Frontend", "API Gateway", "Checkout Service", "Payment Service"],
    "affected_business_capabilities": ["Revenue Generation", "Payment Authorization", "Financial Transactions"],
    "severity_summary": "CRITICAL",
    "escalation_summary": "EXECUTIVE",
    "integrity_verified": true,
    "evidence_integrity_hash": "5d5a7821c9a29e46a18d18471928371948291048b948a9104859a10294719284",
    "hash_verified_at": "2026-08-05T23:15:00.000000Z",
    "verified_version": 1,
    "summary_status": "GENERATED",
    "summary_quality": "COMPLETE",
    "generated_at": "2026-08-05T23:15:00.000000Z"
  }
}
```

---

## 12. Internal Prometheus Metrics

- `rootguard_summaries_generated_total{status="GENERATED|CACHED|FAILED",quality="COMPLETE|PARTIAL|DEGRADED|FAILED"}`: Counter of generated summaries.
- `rootguard_summary_generation_duration_seconds`: Histogram of generation latency.
- `rootguard_summary_failures_total`: Counter of summarization errors.
- `rootguard_integrity_verification_failures_total`: Counter of integrity hash verification failures.
- `rootguard_summary_size_bytes`: Histogram of summary payload sizes.

---

## 13. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Store as Evidence Store (Sprint 4.3.2)
    participant Sum as Evidence Summarizer
    participant DB as PostgreSQL (incident_summaries)
    participant AI as AI Decision Engine (Sprint 5)

    Store->>Sum: emit IncidentEvidence DTO
    Sum->>Sum: verify_sha256_integrity_hash()
    alt Integrity Check Fails
        Sum-->>Sum: log_error() & set integrity_verified=False
        Sum-->>Sum: raise IntegrityVerificationError
    else Integrity Verified
        Sum->>Sum: set hash_verified_at & verified_version
        Sum->>Sum: prioritize_metrics_logs_traces()
        Sum->>Sum: generate_explicit_placeholders_for_missing_sources()
        Sum->>Sum: construct_chronological_timeline()
        Sum->>Sum: populate_summary_templates()
        Sum->>DB: INSERT INTO incident_summaries (...)
        Sum-->>AI: emit EvidenceSummary DTO
    end
```

---

## 14. Unit Testing Strategy

1. **Deterministic Summary Generation Test**: Verify exact template formatting for critical incident evidence.
2. **SHA-256 Integrity Verification Failure Test**: Verify corrupt hash raises `IntegrityVerificationError` and records `integrity_verified = False`.
3. **Explicit Placeholder Generation Test**: Verify missing log or trace sources generate structured placeholder strings rather than empty omissions.
4. **Deterministic Quality Enum Test**: Verify correct `SummaryQuality` enum (`COMPLETE`, `PARTIAL`, `DEGRADED`, `FAILED`) classification.
5. **Verification API Endpoint Test**: Verify `POST /api/v1/incidents/summary/verify` returns `summary_size_bytes`, `section_count`, and `generation_steps`.
