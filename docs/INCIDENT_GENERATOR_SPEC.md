# Sprint 4.3.1 – Incident Generator (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: APPROVED WITH MINOR REVISIONS (Incorporated)
- **Sprint Scope**: 4.3.1 (Architecture & Technical Design)
- **Pipeline Stage**: First Stage of Incident Intelligence (Sprint 4.3)
- **Primary Reference Document**: [docs/INCIDENT_GENERATOR_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/INCIDENT_GENERATOR_SPEC.md)

---

## 1. Purpose and Responsibilities

### 1.1 Purpose
The **Incident Generator** is the entry point to the **Incident Intelligence (Sprint 4.3)** subsystem. It consumes the `BusinessRiskContext` produced by the **Business Risk Engine [Sprint 4.2.4]**, evaluates deterministic threshold rules, enforces sliding window deduplication, correlates co-occurring topological failures into unified incident contexts, and assigns ownership to emit an immutable `IncidentContext` DTO.

### 1.2 Responsibilities
- **Deterministic Incident Creation**: Evaluate incoming `BusinessRiskContext` DTOs against deterministic creation criteria (`NO_INCIDENT`, `INFO`, `WARNING`, `CRITICAL`).
- **Sliding-Window Deduplication**: Prevent duplicate incident creation for ongoing service degradations within a configurable 15-minute window (`INCIDENT_DEDUPLICATION_WINDOW_SECONDS`).
- **Deterministic Failure Correlation**: Group downstream cascading failures into a single parent incident keyed by root-cause source service ID or entry point node (`correlation_key`).
- **Incident Priority & Severity Assignment**: Map business risk score ($R_{score}$) and escalation levels to incident priority (`P1`–`P4`) and severity (`INFO`, `WARNING`, `HIGH`, `CRITICAL`).
- **Ownership Assignment**: Map affected microservices and business flows to responsible engineering teams using a deterministic ownership registry.
- **State Machine Enforcement**: Manage initial incident state (`OPEN`) and enforce valid lifecycle transitions (`OPEN` $\to$ `ACKNOWLEDGED` $\to$ `INVESTIGATING` $\to$ `RESOLVED` $\to$ `CLOSED`).
- **Context Emission**: Emit an immutable `IncidentContext` DTO for consumption by the downstream **Evidence Store (Sprint 4.3.2)** and **Evidence Summarizer (Sprint 4.3.3)**.

### 1.3 Boundaries & Exclusions (Deferred to Later Modules)
To maintain strict component boundaries:
- **No Evidence Log Storage**: Does not capture or store raw telemetry logs, traces, or metric snapshots (deferred to **Sprint 4.3.2 Evidence Store**).
- **No Evidence Summarization**: Does not compress or format diagnostic evidence packages (deferred to **Sprint 4.3.3 Evidence Summarizer**).
- **No AI / LLM Reasoning**: Does not execute AI LLM prompts or inference (deferred to **Sprint 5 AI Decision Engine**).
- **No Automated Root Cause Analysis**: Does not infer root cause hypotheses via LLMs (deferred to **Sprint 5 AI Decision Engine**).
- **No Remediation / Fix Generation**: Does not generate, recommend, or execute code fixes or infrastructure actions (deferred to **Sprint 5 AI Decision Engine**).

---

## 2. Pipeline Position

The Incident Generator receives output from the completed Business Flow Intelligence Engine (BFIE) pipeline:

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
│  Incident Generator 🎯        │  (Sprint 4.3.1 - Incident Generation & Correlation)
└───────────────┬───────────────┘
                │ IncidentContext
                ▼
┌───────────────────────────────┐
│  Evidence Store ⏳            │  (Sprint 4.3.2 - Evidence Capture & Persistence)
└───────────────────────────────┘
```

---

## 3. Component Inputs

The Incident Generator consumes `BusinessRiskContext` as its primary input:

| Field | Source Type | Usage in Incident Generator |
| :--- | :--- | :--- |
| `evaluation_id` | UUID | Telemetry lineage tracking. |
| `organization_id` | UUID | Multi-tenant organization scoping. |
| `environment_id` | UUID | Environment deployment isolation. |
| `business_flow_id` | UUID | Business flow context. |
| `service_id` | UUID | Target microservice identifier. |
| `service_name` | str | Used in incident title and ownership mapping. |
| `health_status` | str | Health state (`CRITICAL`, `DEGRADED`, etc.). |
| `impact_severity` | str | Impact severity string. |
| `business_risk_score` | float | Primary threshold for incident creation rules ($0.0 - 100.0$). |
| `business_risk_level` | BusinessRiskLevel | Determines incident severity classification. |
| `business_priority` | str | Directly sets incident priority (`P1`–`P4`). |
| `affected_business_capabilities` | List[str] | Included in incident description and capability context. |
| `recommended_escalation_level` | RecommendedEscalationLevel | Influences initial notification and owner assignment. |

---

## 4. Output DTO (`IncidentContext`)

### 4.1 Schema Definition

```python
class IncidentType(str, Enum):
    AVAILABILITY = "AVAILABILITY"
    LATENCY_SLA = "LATENCY_SLA"
    ERROR_RATE = "ERROR_RATE"
    DEPENDENCY_CASCADE = "DEPENDENCY_CASCADE"
    SYSTEM_DEGRADATION = "SYSTEM_DEGRADATION"

class IncidentStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"

class IncidentSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class IncidentPriority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"

class IncidentContext(BaseModel):
    """Immutable DTO representing a generated incident lifecycle entity."""

    incident_id: UUID
    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None
    service_id: UUID
    service_name: str

    incident_title: str
    incident_description: str
    incident_type: IncidentType
    incident_status: IncidentStatus = IncidentStatus.OPEN
    incident_severity: IncidentSeverity
    incident_priority: IncidentPriority
    incident_source: str = "BUSINESS_RISK_ENGINE"

    business_risk_score: float
    affected_business_capabilities: List[str] = Field(default_factory=list)
    impacted_services: List[str] = Field(default_factory=list)

    recommended_owner: str  # e.g., "Payments Engineering Team"
    correlation_key: Optional[str] = None
    parent_incident_id: Optional[UUID] = None

    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

---

## 5. Architectural Clarifications

### 5.1 Relationship Between `incident_id` and `correlation_key`
- **`incident_id`**: Unique primary key UUID generated for each distinct incident entity (`uuid.uuid4()`).
- **`correlation_key`**: Deterministic grouping string `f"{environment_id}:{business_flow_id}:{root_service_id}"`. Child cascade incidents share the same `correlation_key` and point their `parent_incident_id` to the root parent's `incident_id`.

### 5.2 Deterministic Incident Title Template
$$\text{Title} = \text{f"[{incident\_severity}] {service\_name} Service Degradation impacting {primary\_capability}"}$$
- *Example*: `"[CRITICAL] Customer Service Degradation impacting User Authentication"`

### 5.3 Deterministic Incident Description Template
$$\text{Description} = \text{f"Service '{service\_name}' in Business Flow '{business\_flow\_name}' experienced {health\_status} status (Health Score: {health\_score:.1f}, Business Risk: {business\_risk\_score:.1f}). Impacted Capabilities: {capabilities\_str}."}$$

### 5.4 Reopen vs. New Incident Behavior
- If an incident for the composite key is in state `RESOLVED` or `CLOSED`:
  - **Resolved $< 15\text{ minutes}$ ago**: Reopen existing incident (transition status back to `INVESTIGATING`).
  - **Resolved $> 15\text{ minutes}$ ago**: Generate a NEW incident with a fresh `incident_id`.

### 5.5 Exact Deduplication Window Semantics
- Fixed 15-minute sliding window (`900 seconds`).
- Evaluates `now_epoch - active_incident.generated_at <= 900.0`.
- If active incident in `OPEN`, `ACKNOWLEDGED`, or `INVESTIGATING` exists, new creation is suppressed (`deduplication_result = "SUPPRESSED_ACTIVE_INCIDENT_EXISTS"`).

### 5.6 Parent-Child Correlation Limits
- Maximum tree depth: $1$ hop (single root parent $\to$ direct child cascades).
- Maximum child incidents per parent: $20$ child nodes. Additional downstream cascades beyond 20 are appended to `impacted_services` on the parent without spawning additional child DTOs.

### 5.7 Ownership Precedence for Shared Failures
Hierarchy:
1. Primary Root Service Owner (from `DEFAULT_OWNERSHIP_MAP`).
2. Ingress Entry Point Gateway Team (if `entry_point_impacted == True`).
3. Business Flow Lead Team.
4. Default Fallback: `"Core Platform Operations Team"`.

### 5.8 Severity Override Precedence
1. If `entry_point_impacted == True` AND `health_status == "CRITICAL"`, severity floor is forced to **`CRITICAL`** regardless of $R_{score}$.
2. If `sla_status == "VIOLATED"` AND `business_risk_level == "HIGH"`, severity floor is forced to **`HIGH`**.
3. Otherwise, severity maps directly from $R_{score}$ threshold.

### 5.9 Verification API Enhancements
`POST /api/v1/incidents/generator/verify` returns enhanced verification metrics:
- `incident_created`: bool
- `creation_reason`: `"RISK_THRESHOLD_EXCEEDED"`, `"DEDUPLICATED_SUPPRESSED"`, `"HEALTHY_NO_INCIDENT"`
- `deduplication_result`: `"CREATED_NEW"`, `"REOPENED_EXISTING"`, `"SUPPRESSED_DUPLICATE"`
- `parent_incident`: string or null
- `owner_resolution`: string showing ownership mapping step.

### 5.10 Internal Prometheus Metrics
- `rootguard_incidents_generated_total{severity="..."}`: Counter of generated incidents.
- `rootguard_incidents_suppressed_total{reason="deduplicated"}`: Counter of suppressed duplicates.
- `rootguard_incidents_reopened_total`: Counter of reopened incidents.
- `rootguard_incident_correlation_events_total`: Counter of parent-child links.
- `rootguard_incident_generation_duration_seconds`: Histogram of evaluation latency.

---

## 6. Incident Creation Rules Matrix

| Incident Action | Trigger Criteria & Thresholds | Severity | Priority | Description |
| :--- | :--- | :---: | :---: | :--- |
| **`NO_INCIDENT`** | $R_{score} == 0.0$ or `health_status == "HEALTHY"` | N/A | N/A | Telemetry is healthy. |
| **`INFORMATIONAL`** | $0.1 \le R_{score} \le 25.0$ | `INFO` | `P4` | Low business risk degradation. |
| **`WARNING`** | $25.1 \le R_{score} \le 55.0$ | `WARNING` | `P3` | Moderate degradation requiring attention. |
| **`HIGH`** | $55.1 \le R_{score} \le 80.0$ | `HIGH` | `P2` | High operational risk. |
| **`CRITICAL`** | $R_{score} > 80.0$ or (`entry_point_impacted` & `CRITICAL` health) | `CRITICAL` | `P1` | Severe outage disrupting ingress/revenue. |

---

## 7. Verification API Endpoint

- **HTTP Method**: `POST`
- **Path**: `/api/v1/incidents/generator/verify`
- **Tags**: `["Incident Intelligence", "Incidents"]`

---

## 8. Unit Testing Strategy

1. **No Incident Test**: Verify $R_{score} == 0.0$ produces `incident_created = False`.
2. **Critical Incident Generation**: Verify $R_{score} = 100.0$ produces `CRITICAL` severity, `P1` priority, and `OPEN` status.
3. **Deduplication Test**: Verify second invocation within 15 minutes suppresses duplicate incident creation.
4. **Reopen Incident Test**: Verify degradation within 15 minutes of resolution reopens existing incident.
5. **Correlation Test**: Verify downstream cascade inherits `parent_incident_id`.
6. **Ownership Assignment Test**: Verify `Checkout` maps to `Checkout & Order Management Team`.

---

## 9. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Risk as Business Risk Engine
    participant Gen as Incident Generator
    participant Dedupe as Deduplication Cache
    participant Store as Evidence Store (Sprint 4.3.2)

    Risk->>Gen: evaluate_business_risk() -> BusinessRiskContext
    Gen->>Dedupe: check_active_incident(service_id, flow_id)
    alt Is Duplicate Incident Active
        Dedupe-->>Gen: active_incident_found
        Gen->>Gen: suppress_generation() & update_last_seen()
    else New Incident Required
        Dedupe-->>Gen: no_active_incident
        Gen->>Gen: determine_severity_and_priority()
        Gen->>Gen: assign_owner() & correlate_failures()
        Gen->>Store: emit IncidentContext DTO
    end
```

---

## 10. Acceptance Criteria & Forward Compatibility

### 10.1 Acceptance Criteria
- [ ] Deterministically creates `IncidentContext` when risk thresholds are breached.
- [ ] Prevents duplicate incidents via 15-minute sliding window deduplication.
- [ ] Correctly correlates downstream cascading failures to parent incidents.
- [ ] Accurately assigns ownership and `P1`–`P4` priority levels.
- [ ] Executes in $< 0.5\text{ ms}$.

### 10.2 Forward Compatibility Matrix
- **Sprint 4.3.2 (Evidence Store)**: Consumes `IncidentContext` to capture diagnostic evidence logs and trace snapshots.
- **Sprint 4.3.3 (Evidence Summarizer)**: Summarizes correlated evidence packages attached to `incident_id`.
- **Sprint 5 (AI Decision Engine)**: Analyzes `IncidentContext` for automated root cause hypothesis ranking and remediation playbooks.
