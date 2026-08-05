# Sprint 4.2.4 – Business Risk Engine (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: APPROVED WITH MINOR REVISIONS (Incorporated)
- **Sprint Scope**: 4.2.4 (Architecture & Technical Design)
- **Pipeline Stage**: 4th and Final Stage of Business Flow Intelligence Engine (BFIE)
- **Primary Reference Document**: [docs/BUSINESS_RISK_ENGINE_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/BUSINESS_RISK_ENGINE_SPEC.md)

---

## 1. Component Overview

### 1.1 Purpose
The **Business Risk Engine** is the fourth and final core processing stage of the Business Flow Intelligence Engine (BFIE) pipeline. It consumes the `ImpactContext` (emitted by the **Impact Analyzer [Sprint 4.2.3]**), along with upstream health and topological context, to compute a deterministic **Business Risk Score (0.0 to 100.0)**, classify business risk levels, map affected business capabilities, and recommend operational escalation levels.

### 1.2 Responsibilities
- **Deterministic Business Risk Scoring**: Compute a normalized Business Risk Score (0.0 to 100.0) combining operational blast radius, entry point disruption, criticality weighting, multi-flow exposure, and SLA penalties.
- **Risk Classification**: Classify risk magnitude into standard enterprise risk levels (`NONE`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`).
- **Business Priority & Impact Level Assignment**: Determine business priority (`P1`, `P2`, `P3`, `P4`), customer impact level (`NONE`, `MINOR`, `MODERATE`, `MAJOR`, `SEVERE`), and operational impact level (`LOCALIZED`, `DEGRADED`, `DISRUPTED`, `CRITICAL`).
- **Business Capability Mapping**: Map technical service degradation to high-level business capabilities and strategic revenue domains.
- **Multi-Flow Risk Aggregation**: Aggregate business risk exposure across multiple active Business Flows sharing a degraded microservice.
- **Escalation Recommendation**: Calculate the recommended organizational escalation tier (`NONE`, `TEAM`, `MANAGER`, `DIRECTOR`, `EXECUTIVE`).
- **Snapshot & Trend Evaluation**: Track 5-minute risk deltas ($\Delta R_{5m}$) and trend direction (`INCREASING`, `STABLE`, `DECREASING`).
- **Context Emission**: Emit an immutable `BusinessRiskContext` DTO to serve as the single source of truth for downstream systems.

### 1.3 Boundaries & Exclusions (Belong to Later Sprints)
To enforce strict architectural separation of responsibilities:
- **No Incident Creation / Ticket Management**: Does not create, manage, or assign incidents (belongs to **Sprint 4.3 Incident Intelligence**).
- **No Evidence Store Persistence**: Does not persist raw telemetry evidence logs (belongs to **Sprint 4.3 Incident Intelligence**).
- **No AI / LLM Reasoning**: Does not execute AI generative prompts or machine learning model inference (belongs to **Sprint 5 AI Decision Engine**).
- **No Remediation / Fix Generation**: Does not generate, recommend, or execute code fixes, auto-scaling, or rollbacks (belongs to **Sprint 5 AI Decision Engine**).

---

## 2. Pipeline Position

The Business Risk Engine operates as the terminal processing stage of the approved BFIE pipeline:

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
│  Business Risk Engine 🎯      │  (Sprint 4.2.4 - Business Risk & Escalation)
└───────────────┬───────────────┘
                │ BusinessRiskContext
                ▼
┌───────────────────────────────┐
│  Incident Intelligence ⏳     │  (Sprint 4.3 - Incident Life Cycle & Evidence)
└───────────────────────────────┘
```

---

## 3. Component Inputs

The Business Risk Engine consumes three typed contexts, with primary reliance on `ImpactContext`:

| Input Context | Primary Consumed Fields | Purpose in Risk Engine |
| :--- | :--- | :--- |
| **`ImpactContext`** | `service_id`, `service_name`, `impact_severity`, `blast_radius_scope`, `blast_radius_score`, `entry_point_impacted`, `impacted_downstream_service_ids`, `affected_flow_ids`, `affected_flow_names`, `max_downstream_depth`, `propagation_factor` | Provides operational blast radius magnitude, topological cascade depth, and entry point disruption status. |
| **`ServiceHealthContext`** | `health_status`, `health_score`, `sla_status`, `error_rate_pct`, `latency_p95_ms`, `active_violations` | Provides source metric degradation severity and active SLA violation triggers. |
| **`BusinessFlowContext`** | `organization_id`, `environment_id`, `business_flow_id`, `business_flow_name`, `node_criticality`, `associated_flow_ids` | Provides organizational tenant lineage, environment scope, and static node criticality metadata. |

---

## 4. Output DTO (`BusinessRiskContext`)

### 4.1 Schema Definition

```python
class BusinessRiskLevel(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class RecommendedEscalationLevel(str, Enum):
    NONE = "NONE"
    TEAM = "TEAM"
    MANAGER = "MANAGER"
    DIRECTOR = "DIRECTOR"
    EXECUTIVE = "EXECUTIVE"

class RiskTrend(str, Enum):
    INCREASING = "INCREASING"
    STABLE = "STABLE"
    DECREASING = "DECREASING"

class RiskContributor(BaseModel):
    factor: str
    weight: float
    contribution_score: float
    description: str

class BusinessRiskContext(BaseModel):
    """Immutable DTO capturing business risk evaluation, impact levels, and escalation tiers."""

    evaluation_id: UUID
    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None
    service_id: UUID
    service_name: str

    # Source Indicators
    health_status: str
    health_score: float
    impact_severity: str
    blast_radius_score: float

    # Risk Model Outputs
    business_risk_score: float = Field(ge=0.0, le=100.0, description="Business risk score 0.0 to 100.0")
    business_risk_level: BusinessRiskLevel
    business_priority: str  # P1, P2, P3, P4

    affected_business_capabilities: List[str] = Field(default_factory=list)
    customer_impact_level: str  # NONE, MINOR, MODERATE, MAJOR, SEVERE
    operational_impact_level: str  # LOCALIZED, DEGRADED, DISRUPTED, CRITICAL

    risk_contributors: List[RiskContributor] = Field(default_factory=list)
    recommended_escalation_level: RecommendedEscalationLevel

    # Snapshot & Trend
    risk_trend: RiskTrend = RiskTrend.STABLE
    risk_delta_5m: float = 0.0

    evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

---

## 5. Architectural Clarifications

### 5.1 Canonical Business Capability Mapping Source
- **Hierarchy of Resolution**:
  1. `graph_layout_json` node metadata (`capabilities` array on the graph node).
  2. `services` database table (`capabilities` JSON column).
  3. Default System Fallback Dictionary (`DEFAULT_CAPABILITY_MAP`).

### 5.2 Deterministic Behavior for Services Without Mappings
If no explicit mapping exists across all three sources, the engine deterministically generates a fallback capability string:
$$\text{Fallback Capability} = \text{f"{Service Name} Operations"}$$
This guarantees that `affected_business_capabilities` is never empty.

### 5.3 Structured `risk_contributors` Schema
The `risk_contributors` list contains structured factor breakdowns:
- `factor`: `"BLAST_RADIUS"`, `"ENTRY_POINT_DISRUPTION"`, `"SERVICE_CRITICALITY"`, `"MULTI_FLOW_EXPOSURE"`, `"SLA_VIOLATION_PENALTY"`.
- `weight`: Multiplier applied (e.g., $1.30$).
- `contribution_score`: Points added to raw risk score.
- `description`: Detailed context statement.

### 5.4 Explicit `risk_trend` Computation Methodology
- **Calculation**: $\Delta R_{5m} = R_{current} - R_{t-5m}$
- **Trend Classification**:
  - $\Delta R_{5m} > +5.0 \implies$ `INCREASING`
  - $\Delta R_{5m} < -5.0 \implies$ `DECREASING`
  - Otherwise $\implies$ `STABLE`

### 5.5 Escalation Precedence Rules Beyond Raw Score
1. If `entry_point_impacted == True` AND `health_status == "CRITICAL"`, forced minimum escalation tier is **`DIRECTOR`** regardless of $R_{score}$.
2. If `sla_status == "VIOLATED"` AND `node_criticality == "MISSION_CRITICAL"`, forced minimum escalation tier is **`MANAGER`**.
3. Otherwise, escalation level maps directly from $R_{score}$ threshold.

### 5.6 Relationship Between Business Priority & Risk Level
Direct 1-to-1 deterministic mapping:
- `CRITICAL` risk $\iff$ **`P1`** priority
- `HIGH` risk $\iff$ **`P2`** priority
- `MEDIUM` risk $\iff$ **`P3`** priority
- `LOW` risk $\iff$ **`P4`** priority
- `NONE` risk $\iff$ **`P4`** priority

### 5.7 Multi-Capability Ranking Strategy
Capabilities are sorted deterministically by strategic domain hierarchy:
1. `Revenue Generation / Financial Transactions`
2. `Core Customer Checkout & Authentication`
3. `System Ingress & API Security`
4. `Fulfillment & Supply Chain`
5. `Generic Operations`

### 5.8 Verification API Score Breakdown
The verification endpoint `POST /api/v1/telemetry/risk/verify` returns detailed `score_breakdown`:
```json
{
  "blast_radius_score": 100.0,
  "criticality_weight": 1.1,
  "entry_point_factor": 1.3,
  "multi_flow_factor": 1.0,
  "sla_penalty_factor": 1.25,
  "raw_unclipped_risk_score": 178.75,
  "final_clipped_risk_score": 100.0
}
```

### 5.9 Internal Prometheus Metrics
- `rootguard_business_risk_evaluations_total{level="..."}`: Counter of risk evaluations.
- `rootguard_business_risk_evaluation_duration_seconds`: Histogram of calculation latency.
- `rootguard_business_risk_score_gauge{service_name="..."}`: Gauge of active risk scores.
- `rootguard_escalations_recommended_total{level="..."}`: Counter of recommended escalations.
- `rootguard_business_capabilities_impacted_total{capability="..."}`: Counter of capability impacts.

---

## 6. Business Risk Scoring Model

$$R_{score} = \min\left(100.0, B_{score} \times W_{crit} \times (1.0 + 0.3 \times E_{entry}) \times F_{multi\_risk} \times S_{sla\_penalty}\right)$$

### 6.1 Risk Classification & Priority Matrix

| Risk Score ($R_{score}$) | Risk Level (`business_risk_level`) | Priority (`business_priority`) | Customer Impact Level | Operational Impact Level | Escalation Tier |
| :---: | :---: | :---: | :---: | :---: | :---: |
| $0.0$ | **`NONE`** | `P4` | `NONE` | `LOCALIZED` | `NONE` |
| $0.1 - 25.0$ | **`LOW`** | `P4` | `MINOR` | `LOCALIZED` | `TEAM` |
| $25.1 - 55.0$ | **`MEDIUM`** | `P3` | `MODERATE` | `DEGRADED` | `MANAGER` |
| $55.1 - 80.0$ | **`HIGH`** | `P2` | `MAJOR` | `DISRUPTED` | `DIRECTOR` |
| $> 80.0$ | **`CRITICAL`** | `P1` | `SEVERE` | `CRITICAL` | `EXECUTIVE` |

---

## 7. Verification API Endpoint

- **HTTP Method**: `POST`
- **Path**: `/api/v1/telemetry/risk/verify`
- **Tags**: `["Telemetry Stream", "Telemetry"]`

---

## 8. Unit Testing Strategy

1. **Healthy Service Test**: Verify $R_{score} = 0.0$, `NONE` risk, `P4` priority, `NONE` escalation.
2. **Critical Entry Point Test**: Verify `entry_point_impacted == True` applies $+30\%$ factor and forces `DIRECTOR`/`EXECUTIVE` escalation.
3. **Multi-Flow Aggregation Test**: Verify multi-flow microservices receive multi-flow penalty multiplier.
4. **Fallback Capability Mapping Test**: Test unmapped microservice generates `"Service Name Operations"` capability fallback.
5. **SLA Penalty Test**: Verify `sla_status == "VIOLATED"` applies $1.25\times$ penalty multiplier.

---

## 9. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Telemetry as Telemetry Stream
    participant Mapper as Business Flow Mapper
    participant Health as Service Health Engine
    participant Impact as Impact Analyzer
    participant Risk as Business Risk Engine

    Telemetry->>Mapper: map_event(telemetry_event)
    Mapper-->>Health: BusinessFlowContext
    Health->>Health: evaluate_service_health()
    Health-->>Impact: ServiceHealthContext
    Impact->>Impact: analyze_impact(flow_ctx, health_ctx)
    Impact-->>Risk: ImpactContext
    Risk->>Risk: compute_business_risk_score()
    Risk->>Risk: map_business_capabilities()
    Risk->>Risk: determine_escalation_level()
    Risk-->>Telemetry: BusinessRiskContext DTO
```

---

## 10. Acceptance Criteria & Forward Compatibility

### 10.1 Acceptance Criteria
- [ ] Deterministically calculates `business_risk_score` (0.0 to 100.0).
- [ ] Correctly assigns `business_risk_level` (`NONE` to `CRITICAL`) and `business_priority` (`P1` to `P4`).
- [ ] Accurately maps `affected_business_capabilities` with fallback handling.
- [ ] Correctly identifies `recommended_escalation_level` (`NONE` to `EXECUTIVE`).
- [ ] Executes in $< 0.5\text{ ms}$.

### 10.2 Forward Compatibility Matrix
- **Sprint 4.3 (Incident Intelligence)**: Consumes `BusinessRiskContext` to instantiate P1/P2 incidents and correlate evidence logs.
- **Sprint 5 (AI Decision Engine)**: Consumes `recommended_escalation_level` and `business_priority` to trigger automated remediation playbooks.
