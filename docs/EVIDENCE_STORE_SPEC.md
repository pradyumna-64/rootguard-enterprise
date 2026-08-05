# Sprint 4.3.2 – Evidence Store (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: APPROVED WITH MINOR REVISIONS (Incorporated)
- **Sprint Scope**: 4.3.2 (Architecture & Technical Design)
- **Pipeline Stage**: Second Stage of Incident Intelligence (Sprint 4.3)
- **Primary Reference Document**: [docs/EVIDENCE_STORE_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/EVIDENCE_STORE_SPEC.md)

---

## 1. Purpose and Responsibilities

### 1.1 Purpose
The **Evidence Store** is the diagnostic data preservation engine of the **Incident Intelligence (Sprint 4.3)** subsystem. It consumes the `IncidentContext` DTO emitted by the **Incident Generator [Sprint 4.3.1]**, collects complete telemetry snapshots (metrics, log metadata, trace metadata, service health, cascading impact, business risk, and business flow topology), computes SHA-256 integrity hashes, and persists an immutable `IncidentEvidence` entity.

### 1.2 Responsibilities
- **Evidence Collection**: Query and capture diagnostic evidence from upstream pipeline stages (`ServiceHealthContext`, `ImpactContext`, `BusinessRiskContext`, active telemetry events, and graph topology).
- **Snapshot Immutability & Integrity**: Compute a deterministic SHA-256 hash checksum over the snapshot payloads to guarantee tamper-proof evidence auditing.
- **Relational & JSONB Storage**: Store evidence records in PostgreSQL using structured metadata columns and binary JSON (`JSONB`) columns for snapshot data.
- **Retention & Archival Management**: Enforce 30-day hot operational retention, 90-day cold archival policy, and compliance deletion guidelines.
- **Deterministic Retrieval API**: Provide indexed $O(1)$ retrieval of `IncidentEvidence` by `incident_id`, `service_id`, `business_flow_id`, or `organization_id`.

### 1.3 Boundaries & Exclusions (Deferred to Later Modules)
To maintain strict component boundaries:
- **No Evidence Summarization**: Does not compress, reformat, or reduce evidence payload size (deferred to **Sprint 4.3.3 Evidence Summarizer**).
- **No Incident Explanation**: Does not generate natural language incident summaries or root cause narratives (deferred to **Sprint 4.3.3 Evidence Summarizer** & **Sprint 5**).
- **No AI / LLM Reasoning**: Does not execute LLM prompts or inference (deferred to **Sprint 5 AI Decision Engine**).
- **No Automated Root Cause Analysis**: Does not rank or hypothesize root causes (deferred to **Sprint 5 AI Decision Engine**).
- **No Remediation / Playbooks**: Does not recommend or execute infrastructure fixes (deferred to **Sprint 5 AI Decision Engine**).

---

## 2. Pipeline Position

The Evidence Store is positioned immediately downstream of the Incident Generator:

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
│  Evidence Store 🎯            │  (Sprint 4.3.2 - Evidence Capture & Persistence)
└───────────────┬───────────────┘
                │ IncidentEvidence
                ▼
┌───────────────────────────────┐
│  Evidence Summarizer ⏳       │  (Sprint 4.3.3 - Evidence Compression & Summarization)
└───────────────────────────────┘
```

---

## 3. Inputs

The Evidence Store consumes `IncidentContext` as its trigger input and queries active pipeline state:

| Field | Source | Usage in Evidence Store |
| :--- | :--- | :--- |
| `incident_id` | `IncidentContext` | Primary foreign key link for evidence package. |
| `organization_id` | `IncidentContext` | Multi-tenant tenant scoping. |
| `environment_id` | `IncidentContext` | Environment isolation. |
| `business_flow_id` | `IncidentContext` | Business flow alignment. |
| `service_id` | `IncidentContext` | Primary microservice target for telemetry retrieval. |
| `business_risk_score` | `IncidentContext` | Telemetry capture depth trigger. |
| `generated_at` | `IncidentContext` | Center timestamp for $[-300\text{s}, +60\text{s}]$ query window. |

---

## 4. Output DTO (`IncidentEvidence`)

### 4.1 Schema Definition

```python
class CollectionStatus(str, Enum):
    COMPLETE = "COMPLETE"
    COMPLETE_WITH_WARNINGS = "COMPLETE_WITH_WARNINGS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"

class IncidentEvidence(BaseModel):
    """Immutable DTO representing persisted diagnostic evidence for an incident."""

    evidence_id: UUID
    incident_id: UUID
    evidence_version: int = 1
    parent_evidence_id: Optional[UUID] = None

    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    service_id: UUID

    evidence_timestamp: datetime
    integrity_hash: str  # SHA-256 checksum over snapshot payloads

    telemetry_events: List[Dict[str, Any]] = Field(default_factory=list)
    trace_metadata: List[Dict[str, Any]] = Field(default_factory=list)
    log_metadata: List[Dict[str, Any]] = Field(default_factory=list)

    metrics_snapshot: Dict[str, Any] = Field(default_factory=dict)
    service_health_snapshot: Dict[str, Any] = Field(default_factory=dict)
    impact_snapshot: Dict[str, Any] = Field(default_factory=dict)
    business_risk_snapshot: Dict[str, Any] = Field(default_factory=dict)
    topology_snapshot: Dict[str, Any] = Field(default_factory=dict)  # Includes business_flow_version

    related_services: List[str] = Field(default_factory=list)
    related_business_capabilities: List[str] = Field(default_factory=list)

    collection_status: CollectionStatus = CollectionStatus.COMPLETE
    provenance: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

---

## 5. Architectural Clarifications

### 5.1 Snapshot Consistency Boundaries
- Time window centered at `IncidentContext.generated_at`:
  $$T_{\text{start}} = T_{\text{generated}} - 300\text{s} \quad (\mathbf{-5\text{ minutes}})$$
  $$T_{\text{end}} = T_{\text{generated}} + 60\text{s} \quad (\mathbf{+1\text{ minute}})$$
- Captures exactly the state of telemetry and pipeline snapshots during the incident occurrence.

### 5.2 Immutable Evidence Versioning
- `evidence_version`: Integer starting at `1`.
- Evidence records are strictly append-only.
- If a re-degradation or audit update triggers re-collection, a new row with `evidence_version = N + 1` and `parent_evidence_id = previous_evidence_id` is created. Original rows are never overwritten.

### 5.3 Deterministic Telemetry Collection Limits
- Maximum telemetry events captured: **500 events**.
- Time window limit: **360 seconds** (6 minutes).
- If event count $> 500$, retain the most recent 500 events and set `collection_status = "COMPLETE_WITH_WARNINGS"`.

### 5.4 Explicit Stored Trace Metadata Fields
- `trace_id` (str)
- `span_id` (str)
- `parent_span_id` (Optional[str])
- `service_name` (str)
- `operation_name` (str)
- `duration_ms` (float)
- `status_code` (int)
- `timestamp` (ISO-8601 str)

### 5.5 Explicit Stored Log Metadata Fields
- `log_id` (str)
- `timestamp` (ISO-8601 str)
- `service_name` (str)
- `severity_level` (`"ERROR"`, `"WARN"`, `"FATAL"`)
- `message` (str)
- `error_code` (Optional[str])
- `stack_trace_snippet` (Optional[str])

### 5.6 Topology Snapshot Payload
- Includes `business_flow_version` (int), `business_flow_id`, `environment_id`, `nodes` list, `edges` list, and `entry_point_nodes` list.

### 5.7 `COMPLETE_WITH_WARNINGS` Collection Status
- Status set to `COMPLETE_WITH_WARNINGS` if event count exceeded 500 (and was capped) or if log/trace metadata sources were partially unavailable.

### 5.8 PostgreSQL Indexes
```sql
CREATE INDEX idx_evidence_incident_id ON incident_evidence(incident_id);
CREATE INDEX idx_evidence_service_id ON incident_evidence(service_id);
CREATE INDEX idx_evidence_flow_id ON incident_evidence(business_flow_id);
CREATE INDEX idx_evidence_org_id ON incident_evidence(organization_id);
CREATE INDEX idx_evidence_created_at ON incident_evidence(created_at DESC);
CREATE INDEX idx_evidence_integrity ON incident_evidence(integrity_hash);
```

### 5.9 Evidence Provenance Metadata
```json
{
  "collector_component": "EVIDENCE_STORE_SERVICE",
  "collection_timestamp": "2026-08-05T23:02:00Z",
  "source_pipeline": "ROOTGUARD_BFIE_V1"
}
```

### 5.10 Extended Verification API Schema
`POST /api/v1/incidents/evidence/verify` returns:
- `evidence_created`: bool
- `collection_status`: CollectionStatus
- `collection_duration_ms`: float
- `integrity_hash`: str
- `snapshot_sizes`: `Dict[str, int]` (byte size of each JSON snapshot payload)
- `missing_sources`: `List[str]` (e.g. `["TRACES_STORE"]` if empty)
- `evidence`: `IncidentEvidence` DTO

---

## 6. Retention & Archival Policy

- **Hot Operational Retention**: 30 days stored in PostgreSQL database for fast queries and active investigation.
- **Cold Archival Policy**: At day 30, evidence packages are compressed and archived to object storage.
- **Compliance Deletion**: Archived packages purged after 90 days unless tagged with an active audit hold.
- **Immutable Storage Guarantee**: Records are written append-only. Updates to `IncidentEvidence` rows are blocked by database trigger constraints.

---

## 7. Evidence Integrity & Hashing

To ensure evidence payloads are tamper-proof:
1. **Payload Serialization**: Canonical JSON serialization of `metrics_snapshot`, `service_health_snapshot`, `impact_snapshot`, `business_risk_snapshot`, and `topology_snapshot`.
2. **SHA-256 Computation**:
   $$\text{integrity\_hash} = \text{SHA-256}\left(\text{incident\_id} + \text{canonical\_json\_payloads}\right)$$
3. Verification routines recompute `integrity_hash` upon retrieval to detect tampering or corrupted records.

---

## 8. Storage Model & Relational Schema

```sql
CREATE TABLE IF NOT EXISTS incident_evidence (
    evidence_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id UUID NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    evidence_version INT NOT NULL DEFAULT 1,
    parent_evidence_id UUID REFERENCES incident_evidence(evidence_id),
    organization_id UUID NOT NULL,
    environment_id UUID NOT NULL,
    business_flow_id UUID,
    service_id UUID NOT NULL,
    evidence_timestamp TIMESTAMPTZ NOT NULL,
    integrity_hash VARCHAR(64) NOT NULL,
    telemetry_events JSONB NOT NULL DEFAULT '[]'::jsonb,
    trace_metadata JSONB NOT NULL DEFAULT '[]'::jsonb,
    log_metadata JSONB NOT NULL DEFAULT '[]'::jsonb,
    metrics_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    service_health_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    impact_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    business_risk_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    topology_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    related_services JSONB NOT NULL DEFAULT '[]'::jsonb,
    related_business_capabilities JSONB NOT NULL DEFAULT '[]'::jsonb,
    collection_status VARCHAR(30) NOT NULL DEFAULT 'COMPLETE',
    provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_evidence_incident_id ON incident_evidence(incident_id);
CREATE INDEX idx_evidence_service_id ON incident_evidence(service_id);
CREATE INDEX idx_evidence_flow_id ON incident_evidence(business_flow_id);
CREATE INDEX idx_evidence_org_id ON incident_evidence(organization_id);
CREATE INDEX idx_evidence_created_at ON incident_evidence(created_at DESC);
CREATE INDEX idx_evidence_integrity ON incident_evidence(integrity_hash);
```

---

## 9. Verification API Endpoint

- **HTTP Method**: `POST`
- **Path**: `/api/v1/incidents/evidence/verify`
- **Tags**: `["Incident Intelligence", "Evidence Store"]`

---

## 10. Internal Prometheus Metrics

- `rootguard_evidence_collected_total{status="..."}`: Counter of collected evidence packages.
- `rootguard_evidence_collection_failures_total`: Counter of collection exceptions.
- `rootguard_evidence_retrievals_total`: Counter of evidence read requests.
- `rootguard_evidence_storage_latency_seconds`: Histogram of database write latencies.
- `rootguard_evidence_payload_size_bytes`: Histogram of JSONB payload sizes.

---

## 11. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Gen as Incident Generator
    participant Store as Evidence Store
    participant Pipeline as Pipeline State Cache
    participant DB as PostgreSQL (JSONB)

    Gen->>Store: emit IncidentContext DTO
    Store->>Pipeline: fetch(ServiceHealthContext, ImpactContext, BusinessRiskContext, Topology)
    Pipeline-->>Store: return snapshot payloads
    Store->>Store: compute_sha256_integrity_hash()
    Store->>DB: INSERT INTO incident_evidence (...)
    DB-->>Store: confirm insertion
    Store-->>Gen: return IncidentEvidence DTO
```

---

## 12. Unit Testing Strategy

1. **Complete Collection Test**: Verify all snapshots are populated for critical incidents.
2. **SHA-256 Integrity Verification**: Verify `integrity_hash` matches canonical payload hash.
3. **Event Limit & Warning Status Test**: Verify capping at 500 events sets `COMPLETE_WITH_WARNINGS`.
4. **Immutable Versioning Test**: Verify re-collection creates `evidence_version = 2` without mutating v1.
5. **Retrieval API Test**: Verify lookup by `incident_id`, `service_id`, and `flow_id`.

---

## 13. Acceptance Criteria & Forward Compatibility

### 13.1 Acceptance Criteria
- [ ] Persists complete `IncidentEvidence` package upon `IncidentContext` emission.
- [ ] Calculates verified SHA-256 integrity checksum over JSON snapshots.
- [ ] Provides $O(1)$ indexed retrieval by incident ID and service ID.
- [ ] Executes write operations in $< 5.0\text{ ms}$.

### 13.2 Forward Compatibility Matrix
- **Sprint 4.3.3 (Evidence Summarizer)**: Consumes `IncidentEvidence` payload to produce compressed diagnostic summaries.
- **Sprint 5 (AI Decision Engine)**: Passes `IncidentEvidence` snapshots to LLM reasoning prompts for automated root cause analysis.
