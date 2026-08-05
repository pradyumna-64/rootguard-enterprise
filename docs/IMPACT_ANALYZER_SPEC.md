# Sprint 4.2.3 – Impact Analyzer (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: APPROVED WITH MINOR REVISIONS (Incorporated)
- **Sprint Scope**: 4.2.3 (Architecture & Technical Design)
- **Pipeline Stage**: 3rd Stage of Business Flow Intelligence Engine (BFIE)
- **Primary Reference Document**: [docs/IMPACT_ANALYZER_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/IMPACT_ANALYZER_SPEC.md)

---

## 1. Component Overview

### 1.1 Purpose
The **Impact Analyzer** is the third core processing stage of the Business Flow Intelligence Engine (BFIE) pipeline. It consumes the `ServiceHealthContext` (emitted by the **Service Health Engine [Sprint 4.2.2]**) and topological lineage metadata from the `BusinessFlowContext` (emitted by the **Business Flow Mapper [Sprint 4.2.1]**) to evaluate the operational blast radius and cascading dependency impact of service degradations across the business topology.

### 1.2 Responsibilities
- **Dependency Graph Traversal**: Perform $O(V+E)$ Breadth-First Search (BFS) graph traversal across compiled DAG topologies to identify downstream dependent services and upstream entry points.
- **Blast Radius Score Calculation**: Calculate a numerical blast radius score (0.0 to 100.0) based on node criticality, propagation depth, and multi-flow sharing.
- **Entry Point & Customer Journey Evaluation**: Determine whether service degradation disrupts customer-facing `is_entry_point` nodes (e.g., API Gateway, Customer Web Portal).
- **Criticality Propagation Rules**: Calculate attenuated failure propagation scores across multi-hop dependency chains.
- **Impact Severity Classification**: Categorize operational impact as `NONE`, `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`.
- **Context Emission**: Emit an immutable `ImpactContext` DTO to fuel the downstream **Business Risk Engine (Sprint 4.2.4)**.

### 1.3 Position within the BFIE Pipeline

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
│  Impact Analyzer 🎯           │  (Sprint 4.2.3 - Cascading Impact Analysis)
└───────────────┬───────────────┘
                │ ImpactContext
                ▼
┌───────────────────────────────┐
│  Business Risk Engine ⏳      │  (Sprint 4.2.4 - Financial & Customer Risk)
└───────────────────────────────┘
```

### 1.4 Design Goals
1. **Single Responsibility**: Strictly evaluate topological and operational dependency impact.
2. **Sub-Millisecond Execution**: Perform BFS DAG traversal over compiled in-memory graph structures in $< 1.0\text{ ms}$.
3. **Multi-Flow Isolation & Lineage**: Accurately calculate blast radius for shared microservices supporting multiple Business Flows.
4. **Decoupled Architecture**: Absolute separation from downstream financial risk and AI decision logic.

### 1.5 Non-Goals
- **No Financial/Revenue Risk Calculation**: Does not calculate dollar values, SLA penalty costs, or ARR exposure (Sprint 4.2.4).
- **No User Count Estimation**: Does not calculate total active customer sessions or affected tenant counts (Sprint 4.2.4).
- **No Incident Life Cycle Management**: Does not create, assign, or resolve incident tickets (Sprint 4.3).
- **No Remediation/Fix Suggestions**: Does not execute automated recovery or propose AI fixes (Sprint 5).

---

## 2. Component Inputs

The Impact Analyzer accepts two typed input contexts:

| Input | Type | Origin | Description & Usage |
| :--- | :--- | :--- | :--- |
| `service_health_context` | `ServiceHealthContext` | Service Health Engine | Contains current service health state (`HEALTHY`, `DEGRADED`, `CRITICAL`, `UNKNOWN`), `health_score`, `sla_status`, and `active_violations`. |
| `business_flow_context` | `BusinessFlowContext` | Business Flow Mapper | Contains topological DAG adjacency lists (`upstream_node_ids`, `downstream_node_ids`), `node_criticality`, and `associated_flow_ids`. |

---

## 3. Component Outputs

The engine outputs a typed, immutable `ImpactContext` DTO.

### 3.1 DTO Schema Definition

```python
class ImpactSeverity(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class BlastRadiusScope(str, Enum):
    LOCALIZED = "LOCALIZED"         # Single service affected with no downstream cascade
    FLOW_LEVEL = "FLOW_LEVEL"       # Multiple nodes in business flow affected
    MULTI_FLOW = "MULTI_FLOW"       # Shared microservice impacting multiple business flows
    SYSTEM_WIDE = "SYSTEM_WIDE"     # Entry point or critical gateway affected

class ImpactTrend(str, Enum):
    EXPANDING = "EXPANDING"
    STABLE = "STABLE"
    CONTRACTING = "CONTRACTING"

class ImpactContext(BaseModel):
    """Immutable DTO capturing operational blast radius & topology dependency impact."""

    evaluation_id: UUID
    service_id: UUID
    service_name: str
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None

    # Source Health Metrics (from ServiceHealthContext)
    health_status: str
    health_score: float
    sla_status: str

    # Impact Assessment
    impact_severity: ImpactSeverity
    blast_radius_scope: BlastRadiusScope
    blast_radius_score: float = Field(ge=0.0, le=100.0, description="Blast radius magnitude score 0.0-100.0")

    # Topological Lineage & Cascade Analysis
    entry_point_impacted: bool
    impacted_entry_point_nodes: List[str] = Field(default_factory=list)
    impacted_downstream_service_ids: List[UUID] = Field(default_factory=list)
    impacted_downstream_service_names: List[str] = Field(default_factory=list)
    impacted_upstream_service_ids: List[UUID] = Field(default_factory=list)

    affected_flow_ids: List[UUID] = Field(default_factory=list)
    affected_flow_names: List[str] = Field(default_factory=list)

    max_downstream_depth: int = 0
    propagation_factor: float = Field(ge=0.0, le=1.0, description="Attenuated propagation coefficient")
    
    # Snapshot & Trend Indicators
    impact_trend: ImpactTrend = ImpactTrend.STABLE
    cascade_velocity_rpm: float = Field(default=0.0, description="Rate of downstream node impact expansion per min")

    analyzed_at: datetime

    model_config = ConfigDict(from_attributes=True)
```

---

## 4. Architectural Clarifications

### 4.1 Cycle Detection & Malformed Graph Handling
- **Mechanism**: Maintains an explicit `visited` set during BFS queue traversal.
- **Behavior**: If a cycle or malformed self-referential edge is encountered in `graph_layout_json`, the engine logs warning `TOPOLOGY_CYCLE_DETECTED`, terminates the cyclic edge branch safely, and continues evaluating remaining valid DAG paths without infinite recursion.

### 4.2 Multi-Flow Traversal Behavior
- **Behavior**: When a degraded microservice is a shared dependency belonging to multiple Business Flows (`associated_flow_ids`), BFS graph traversal evaluates each participating flow DAG independently, aggregates unique impacted downstream nodes across all flows, sets `blast_radius_scope = MULTI_FLOW`, and applies a $1.5\times$ multi-flow blast multiplier ($F_{multi} = 1.5$).

### 4.3 Distance Attenuation within Blast Radius Calculation
- **Attenuation Formula**: Downstream node impact attenuates exponentially with topological distance $d$ from the degraded source:
  $$\text{Attenuated Weight}(n) = \text{CriticalityWeight}(n) \times \gamma^d \quad (d = 1, 2, \dots, D_{max})$$
- Prevents distant 5-hop downstream microservices from over-inflating the operational blast score.

### 4.4 Rationale & Configurability of Propagation Factor
- **Setting**: `IMPACT_PROPAGATION_ATTENUATION_FACTOR` (configurable via environment variable; default: `0.85`).
- **Rationale**: Immediate downstream consumers ($d=1$) experience $85\%$ of the failure severity, while 3-hop consumers ($d=3$) absorb $\sim 61\%$ ($0.85^3$), reflecting real-world circuit-breaker isolation, retry buffering, and caching shields.

### 4.5 Canonical Definition of Entry Points
A node is canonically classified as a customer entry point if:
1. `is_entry_point == True` explicitly set on the node in `graph_layout_json`.
2. Node `in_degree == 0` (zero incoming/upstream edges) in the compiled DAG topology.

### 4.6 Handling of Simultaneous Service Failures
- **Execution**: Each telemetry event context is evaluated independently in $< 1.0\text{ ms}$.
- **Isolation**: Simultaneous service failures emit distinct `ImpactContext` DTOs keyed by `service_id`. Downstream **Incident Intelligence (Sprint 4.3)** handles multi-context incident correlation.

### 4.7 Snapshot vs. Trend Information in `ImpactContext`
- `ImpactContext` is an **instantaneous snapshot DTO**, but includes `impact_trend` (`EXPANDING` | `STABLE` | `CONTRACTING`) and `cascade_velocity_rpm` to signal whether downstream impact is spreading across the topology over time.

### 4.8 Verification API Enhancements
The development verification endpoint `POST /api/v1/telemetry/impact/verify` returns detailed `traversal_details`:
```json
{
  "visited_nodes_count": 4,
  "traversal_depth": 2,
  "traversal_path": [
    {"node_id": "node-checkout", "depth": 0, "type": "SOURCE"},
    {"node_id": "node-payment", "depth": 1, "type": "DOWNSTREAM"},
    {"node_id": "node-notify", "depth": 1, "type": "DOWNSTREAM"},
    {"node_id": "node-customer", "depth": 1, "type": "UPSTREAM_ENTRY_POINT"}
  ]
}
```

### 4.9 Internal Operational Metrics Exposed
- `rootguard_impact_evaluations_total{severity="NONE|LOW|MEDIUM|HIGH|CRITICAL"}`: Counter of impact evaluations.
- `rootguard_impact_evaluation_duration_seconds`: Histogram of graph traversal latency.
- `rootguard_blast_radius_score_gauge`: Gauge of blast radius scores across active degraded services.
- `rootguard_entry_point_impacts_total`: Counter of entry point disruptions.

---

## 5. Blast Radius Formula & Impact Severity Matrix

### 5.1 Blast Radius Score Formula
$$B_{score} = \min\left(100.0, (100.0 - H_{score}) \times W_{crit} \times (1.0 + 0.25 \times N_{downstream}) \times F_{multi}\right)$$

### 5.2 Impact Severity Classification Matrix

| Impact Severity | Blast Radius Score ($B_{score}$) | Entry Point Impacted? | Blast Radius Scope | Description |
| :--- | :---: | :---: | :--- | :--- |
| **`NONE`** | $0.0$ | No | `LOCALIZED` | Service is `HEALTHY`. No operational degradation. |
| **`LOW`** | $0.1 - 25.0$ | No | `LOCALIZED` | Isolated non-critical service degradation with zero downstream cascade. |
| **`MEDIUM`** | $25.1 - 55.0$ | No | `FLOW_LEVEL` | Degraded service affecting downstream internal microservices within a single flow. |
| **`HIGH`** | $55.1 - 80.0$ | Yes (Partial) | `MULTI_FLOW` | Degraded shared microservice affecting multiple business flows or entry points. |
| **`CRITICAL`** | $> 80.0$ | Yes (Direct) | `SYSTEM_WIDE` | Critical service or entry point failure causing system-wide user disruption. |

---

## 6. Development Verification API

### 6.1 Endpoint Specification
- **HTTP Method**: `POST`
- **Path**: `/api/v1/telemetry/impact/verify`
- **Tag**: `Telemetry Stream`, `Telemetry`

### 6.2 Request Schema
```json
{
  "service_id": "791b2b2c-36cb-4867-9b0c-5d0c6c8b1e1d",
  "latency_ms": 450.0,
  "status_code": 500,
  "is_error": true
}
```

---

## 7. Unit Testing Strategy

1. **Healthy Service Test**: Verify `HEALTHY` service yields `impact_severity = NONE` and `blast_radius_score = 0.0`.
2. **Localized Impact Test**: Test single leaf node degradation with no downstream edges ($\to$ `blast_radius_scope = LOCALIZED`).
3. **Multi-Flow Shared Service Test**: Test shared microservice degradation affecting multiple business flows ($\to$ `blast_radius_scope = MULTI_FLOW`).
4. **Entry Point Impact Test**: Test degradation of node connected to `is_entry_point` ($\to$ `entry_point_impacted = True`).
5. **Cycle Detection Test**: Test traversal over cyclic topological nodes ($\to$ graceful termination with warning).

---

## 8. Acceptance Criteria & Forward Compatibility

### 8.1 Acceptance Criteria
- [ ] Correctly identifies entry point impact when customer journey is disrupted.
- [ ] Accurately calculates downstream cascade nodes and multi-flow associations.
- [ ] Computes deterministic `blast_radius_score` (0.0 to 100.0).
- [ ] Handles cyclic/malformed graph topologies gracefully without infinite loops.
- [ ] Maintains graph traversal execution $< 1.0\text{ ms}$.

### 8.2 Forward Compatibility Matrix
- **Sprint 4.2.4 (Business Risk Engine)**: Consumes `ImpactContext` (`blast_radius_score`, `entry_point_impacted`, `affected_flow_ids`) to evaluate dollar risk & active user exposure.
- **Sprint 4.3 (Incident Intelligence)**: Uses `impact_severity` to determine incident priority (`P1` for `CRITICAL`, `P2` for `HIGH`).
- **Sprint 5 (AI Decision Engine)**: Analyzes `impacted_downstream_service_names` for root-cause isolation and automated rollbacks.
