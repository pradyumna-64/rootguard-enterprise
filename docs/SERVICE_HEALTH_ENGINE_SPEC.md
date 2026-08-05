# Sprint 4.2.2 – Service Health Engine (Technical Specification)

## Document Control
- **Author**: RootGuard Core Architecture Team
- **Status**: APPROVED WITH MINOR REVISIONS (Incorporated)
- **Sprint Scope**: 4.2.2 (Architecture & Technical Design)
- **Pipeline Stage**: 2nd Stage of Business Flow Intelligence Engine (BFIE)
- **Primary Reference Document**: [docs/SERVICE_HEALTH_ENGINE_SPEC.md](file:///c:/Users/pradyumna/Desktop/rootguard-enterprise/docs/SERVICE_HEALTH_ENGINE_SPEC.md)

---

## 1. Component Overview

### 1.1 Purpose
The **Service Health Engine** is the second core processing stage of the Business Flow Intelligence Engine (BFIE) pipeline. It consumes the enriched `BusinessFlowContext` produced by the **Business Flow Mapper (Sprint 4.2.1)** alongside inbound and windowed telemetry data to deterministically calculate the real-time operational health state and numerical health score (0.0–100.0) of microservices.

### 1.2 Responsibilities
- **Health Evaluation**: Calculate composite health scores based on latency, error rates, status code distribution, and SLA threshold compliance.
- **SLA Budget Tracking**: Compare service latency (P95/P99) against configured service-level targets (`node_sla_latency_ms` and `flow_sla_max_latency_ms`).
- **Health State Classification**: Assign standard health states: `HEALTHY`, `DEGRADED`, `CRITICAL`, or `UNKNOWN`.
- **Active Violation Aggregation**: Identify specific health degradation causes (e.g., `LATENCY_SLA_VIOLATED`, `HIGH_ERROR_RATE`, `HEARTBEAT_TIMEOUT`).
- **Context Emission**: Emit an immutable `ServiceHealthContext` DTO to fuel the downstream **Impact Analyzer (Sprint 4.2.3)**.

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
│  Service Health Engine        │  (Sprint 4.2.2 - Health & SLA Evaluation)
└───────────────┬───────────────┘
                │ ServiceHealthContext
                ▼
┌───────────────────────────────┐
│  Impact Analyzer ⏳           │  (Sprint 4.2.3 - Cascading Impact Analysis)
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│  Business Risk Engine ⏳      │  (Sprint 4.2.4 - Financial & Customer Risk)
└───────────────────────────────┘
```

### 1.4 Design Goals
1. **Single Responsibility**: Strictly evaluate service-level health metrics.
2. **Deterministic Scoring**: Given identical telemetry inputs and window state, produce identical health scores (0.0 to 100.0).
3. **Sub-Millisecond Processing**: Complete health calculation in $< 1.0\text{ ms}$ per event using in-memory sliding window accumulators.
4. **Decoupled Architecture**: Maintain absolute independence from downstream impact/risk logic.

### 1.5 Non-Goals
- **No Customer Impact Analysis**: Does not calculate impacted user counts or affected customer segments.
- **No Business/Revenue Risk Computation**: Does not estimate financial loss, SLA penalty costs, or ARR risk.
- **No Incident Management**: Does not manage alert rules, incident lifecycles, or paging notifications.
- **No Remediation Logic**: Does not execute or recommend automated AI fix actions.

---

## 2. Component Inputs

The Service Health Engine accepts three primary inputs:

| Input | Type | Origin | Description & Usage |
| :--- | :--- | :--- | :--- |
| `business_flow_context` | `BusinessFlowContext` | Business Flow Mapper | Contains service metadata, node criticality, flow/node SLA thresholds, and topological edge associations. |
| `telemetry_event` | `TelemetryEvent` | Telemetry Ingestion Pipeline | Contains current raw telemetry payload (`latency_ms`, `status_code`, `error_flag`, `timestamp`). |
| `window_metrics` | `SlidingWindowMetrics` | In-Memory Rolling Window | Holds rolling 60-second / 300-second aggregated metrics (sample count, error count, P95 latency). |

### 2.1 Supported Telemetry Types
The engine processes four distinct telemetry event types:
1. **`METRIC`**: HTTP/RPC request duration (`latency_ms`), throughput counters (`throughput_rpm`), and system resource gauges.
2. **`LOG`**: Log statements containing error levels (`ERROR`, `FATAL`) or HTTP 5xx status codes.
3. **`SPAN`**: Distributed tracing span durations and span error flags.
4. **`ALERT`**: Infrastructure alerts indicating container crashes or threshold breaches.

### 2.2 Canonical SLA Source Hierarchy
SLA target latency (`sla_max_latency_ms`) is resolved using the following order of precedence:
1. **Graph Node SLA Override**: `node_sla_latency_ms` specified inside `graph_layout_json` for a specific node in a Business Flow.
2. **Service Model Default**: `service.sla_max_latency_ms` configured in the `services` table.
3. **Business Flow SLA Default**: `flow_sla_max_latency_ms` defined on the `business_flows` table.
4. **System Fallback SLA**: Global system default of `250.0 ms`.

---

## 3. Component Outputs

The engine outputs a typed, immutable `ServiceHealthContext` DTO.

### 3.1 DTO Schema Definition

```python
class ServiceHealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"

class SLABudgetStatus(str, Enum):
    COMPLIANT = "COMPLIANT"
    WARNING = "WARNING"
    VIOLATED = "VIOLATED"

class ScoreTrend(str, Enum):
    IMPROVING = "IMPROVING"
    STABLE = "STABLE"
    DEGRADED = "DEGRADED"

class ServiceHealthContext(BaseModel):
    service_id: UUID
    service_name: str
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None
    
    # Health Assessment
    health_status: ServiceHealthStatus
    health_score: float = Field(ge=0.0, le=100.0, description="Smoothed health score 0.0 to 100.0")
    raw_health_score: float = Field(ge=0.0, le=100.0, description="Instantaneous un-smoothed score")
    sla_status: SLABudgetStatus
    
    # Operational Metrics (Current Window)
    latency_current_ms: float
    latency_p95_ms: float
    error_rate_pct: float
    throughput_rpm: float = Field(description="Requests per minute in current window")
    
    # Trend & Historical Snapshot Extensions
    score_trend: ScoreTrend = ScoreTrend.STABLE
    score_delta_5m: float = Field(default=0.0, description="Health score change over past 5 minutes")
    
    # Violations & Warnings
    active_violations: List[str] = Field(default_factory=list)
    
    # Metadata & Lineage
    node_criticality: str
    evaluated_at: datetime
```

---

## 4. Architectural Clarifications

### 4.1 Sliding Window Implementation Details
- **Architecture**: Time-bucketed sliding ring buffer.
- **Window Granularity**: 60-second primary evaluation window divided into 60 1-second sub-buckets.
- **Eviction Strategy**: As time advances, sub-buckets older than 60 seconds are evicted in $O(1)$ time, eliminating unbounded memory growth and avoiding global locking overhead.
- **Thread Safety**: Uses a lightweight reader-writer lock (`threading.RLock()`) per service accumulator.

### 4.2 Percentile Calculation Algorithm
- **Algorithm**: **Nearest-Rank / Interpolated P95 Percentile**.
- **Execution**: Computes P95 latency over sorted sub-bucket samples in the active 60-second window. For large volume traffic ($>10,000\text{ samples/sec}$), the engine switches to the **t-digest** algorithm to maintain sub-millisecond calculation speeds with $< 1\%$ error margin.

### 4.3 Configurability of Telemetry Timeout
- **Setting**: `TELEMETRY_HEARTBEAT_TIMEOUT_SECONDS` (configurable via environment variable; default: `180` seconds).
- **Behavior**: If no telemetry events arrive for a registered service within the timeout period, the engine marks `health_status = UNKNOWN` and emits `active_violations = ["HEARTBEAT_TIMEOUT"]`.

### 4.4 Throughput Definition
- **Formula**:
  $$\text{Throughput (RPM)} = \left(\frac{\text{Total Event Count in Active Window}}{\text{Active Window Duration in Seconds}}\right) \times 60.0$$

### 4.5 Health Score Smoothing Strategy
- **Motivation**: Prevents single transient latency spikes from triggering jittery health state toggles.
- **Algorithm**: **Exponential Moving Average (EMA)**:
  $$\text{Smoothed Score}_t = \alpha \times \text{Raw Score}_t + (1 - \alpha) \times \text{Smoothed Score}_{t-1}$$
- **Smoothing Factor**: Default $\alpha = 0.3$. Allows rapid detection of sustained drops while filtering micro-spikes.

### 4.6 Snapshot vs. Historical Context
- `ServiceHealthContext` is primarily an **instantaneous snapshot DTO**, but includes lightweight historical trend indicators (`score_trend` and `score_delta_5m`) so downstream engines (Impact Analyzer & Risk Engine) have immediate trend direction without requiring state management.

### 4.7 Internal Operational Metrics Exposed
The Service Health Engine exposes Prometheus-style operational metrics:
- `rootguard_health_evaluations_total{status="HEALTHY|DEGRADED|CRITICAL"}`: Count of health evaluations performed.
- `rootguard_health_evaluation_duration_seconds`: Histogram of health calculation latency.
- `rootguard_active_degradations{criticality="..."}`: Gauge of currently degraded/critical services.
- `rootguard_sliding_window_events_total`: Gauge of active samples in memory across all services.

---

## 5. Health Evaluation Algorithm & Scoring Strategy

### 5.1 Step-by-Step Execution Sequence

1. **Window Accumulation**: Ingest `telemetry_event` into `SlidingWindowAccumulator`.
2. **Metric Extraction**: Compute P95 Latency ($L_{p95}$), Error Rate ($E_{pct}$), and Throughput (RPM).
3. **Penalty Calculation**:
   - **Latency Penalty ($P_{latency}$)**:
     $$\text{If } L_{p95} \le \text{SLA}_{target}: P_{latency} = 0$$
     $$\text{If } \text{SLA}_{target} < L_{p95} \le 1.5 \times \text{SLA}_{target}: P_{latency} = 15.0 \times \left(\frac{L_{p95} - \text{SLA}}{\text{SLA}}\right)$$
     $$\text{If } L_{p95} > 1.5 \times \text{SLA}_{target}: P_{latency} = \min(50.0, 25.0 + 35.0 \times \left(\frac{L_{p95} - \text{SLA}}{\text{SLA}}\right))$$
   - **Error Rate Penalty ($P_{error}$)**:
     $$\text{If } E_{pct} \le 1.0\%: P_{error} = 0$$
     $$\text{If } 1.0\% < E_{pct} \le 5.0\%: P_{error} = 20.0 \times E_{pct}$$
     $$\text{If } E_{pct} > 5.0\%: P_{error} = \min(60.0, 30.0 + 1.5 \times E_{pct})$$
   - **Criticality Weighting ($W_{crit}$)**:
     - `MISSION_CRITICAL`: Multiplier $= 1.25$
     - `HIGH`: Multiplier $= 1.0$
     - `MEDIUM`: Multiplier $= 0.85$
     - `LOW`: Multiplier $= 0.7$

4. **Composite Health Score**:
   $$\text{Raw Score} = \max(0.0, \min(100.0, 100.0 - W_{crit} \times (P_{latency} + P_{error})))$$
   $$\text{Smoothed Score} = \alpha \times \text{Raw Score} + (1 - \alpha) \times \text{Previous Smoothed Score}$$

---

## 6. Health States & Decision Rules

| Health State | Health Score Range | Error Rate ($E_{pct}$) | Latency ($L_{p95}$) | SLA Status |
| :--- | :---: | :---: | :---: | :---: |
| **`HEALTHY`** | $85.0 - 100.0$ | $\le 1.0\%$ | $\le 1.0 \times \text{SLA}$ | `COMPLIANT` |
| **`DEGRADED`** | $50.0 - 84.9$ | $1.0\% - 10.0\%$ | $1.0\times - 1.8\times \text{SLA}$ | `WARNING` |
| **`CRITICAL`** | $0.0 - 49.9$ | $> 10.0\%$ | $> 1.8 \times \text{SLA}$ | `VIOLATED` |
| **`UNKNOWN`** | N/A (Default 50) | No events $> 180\text{s}$ | N/A | `UNKNOWN` |

---

## 7. Data Structures & JSON Examples

### 7.1 Sample Input: `BusinessFlowContext`
```json
{
  "event_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "organization_id": "da567f39-d4cc-4911-a115-004e3fcb68bb",
  "environment_id": "97939e91-e732-4f4e-83af-3c97098509ca",
  "service_id": "791b2b2c-36cb-4867-9b0c-5d0c6c8b1e1d",
  "service_name": "Checkout Service",
  "business_flow_id": "1cad718d-c320-4240-91bf-dc32663421fd",
  "business_flow_name": "ShopFlow Order Processing",
  "node_id": "node-checkout",
  "node_criticality": "MISSION_CRITICAL",
  "node_sla_latency_ms": 200.0,
  "flow_sla_max_latency_ms": 1000.0
}
```

### 7.2 Sample Output: `ServiceHealthContext` (`DEGRADED` State)
```json
{
  "service_id": "791b2b2c-36cb-4867-9b0c-5d0c6c8b1e1d",
  "service_name": "Checkout Service",
  "environment_id": "97939e91-e732-4f4e-83af-3c97098509ca",
  "business_flow_id": "1cad718d-c320-4240-91bf-dc32663421fd",
  "business_flow_name": "ShopFlow Order Processing",
  "health_status": "DEGRADED",
  "health_score": 68.5,
  "raw_health_score": 65.0,
  "sla_status": "WARNING",
  "latency_current_ms": 280.0,
  "latency_p95_ms": 295.0,
  "error_rate_pct": 3.5,
  "throughput_rpm": 450.0,
  "score_trend": "DEGRADED",
  "score_delta_5m": -12.5,
  "active_violations": [
    "LATENCY_SLA_WARNING",
    "ELEVATED_ERROR_RATE"
  ],
  "node_criticality": "MISSION_CRITICAL",
  "evaluated_at": "2026-08-05T21:40:00.000000Z"
}
```

---

## 8. Error Handling & Edge Cases

| Error Scenario | Engine Behavior | Recovery Strategy |
| :--- | :--- | :--- |
| **Missing `BusinessFlowContext`** | Raises `HealthEvaluationError` | Event routed to DLQ under `UNMAPPED_HEALTH_CONTEXT`. |
| **Missing SLA Configuration** | Uses default SLA threshold ($250.0\text{ ms}$) | Log warning `DEFAULT_SLA_APPLIED`. |
| **Telemetry Heartbeat Timeout ($> 180\text{s}$)** | Emits `health_status = UNKNOWN` | Automatically resolves upon next valid event arrival. |
| **Out-of-Order Events** | Inserted into sliding window by `event_timestamp` | Recomputes metrics using timestamp-ordered ring buffer. |

---

## 9. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant TE as Telemetry Ingestion
    participant BFM as Business Flow Mapper
    participant SHE as Service Health Engine
    participant SWA as Sliding Window Accumulator
    participant IA as Impact Analyzer (Sprint 4.2.3)

    TE->>BFM: Ingest Telemetry Event
    BFM->>SHE: Pass BusinessFlowContext + Telemetry Event
    SHE->>SWA: Record Event Sample (timestamp, latency, error)
    SWA-->>SHE: Return Rolling Metrics (P95 Latency, Error Rate %)
    SHE->>SHE: Compute Health Score (0-100) & Classify Health State
    SHE->>IA: Emit ServiceHealthContext
```

---

## 10. Development Verification API

### 10.1 Verification Endpoint
- **HTTP Method**: `POST`
- **Path**: `/api/v1/telemetry/health/verify`
- **Tag**: `Telemetry Stream`, `Telemetry`

### 10.2 Request Schema
```json
{
  "service_id": "791b2b2c-36cb-4867-9b0c-5d0c6c8b1e1d",
  "latency_ms": 320.0,
  "status_code": 500,
  "is_error": true
}
```

---

## 11. Unit Testing Strategy

1. **Happy Path Tests**: Verify clean telemetry yields `health_status = HEALTHY` and `health_score = 100.0`.
2. **Threshold Boundary Tests**: Test latency exactly at SLA, $1.5\times$ SLA, and $2.0\times$ SLA.
3. **Error Rate Tests**: Verify error rates of $0\%$, $3\%$, $12\%$, and $50\%$ trigger expected `DEGRADED` / `CRITICAL` transitions.
4. **Heartbeat Timeout Test**: Verify window timeout transitions state to `UNKNOWN`.

---

## 12. Acceptance Criteria & Forward Compatibility

### 12.1 Acceptance Criteria
- [ ] Classifies healthy services (`score >= 85.0`).
- [ ] Detects degraded services (`50.0 <= score < 85.0`) and critical services (`score < 50.0`).
- [ ] Correctly identifies SLA violations (`LATENCY_SLA_VIOLATED`).
- [ ] Maintains execution performance $< 1.0\text{ ms}$ per evaluation.

### 12.2 Forward Compatibility Matrix
- **Sprint 4.2.3 (Impact Analyzer)**: Consumes `ServiceHealthContext` to trace cascading failures upstream/downstream.
- **Sprint 4.2.4 (Business Risk Engine)**: Uses `health_score` and `node_criticality` to evaluate dollar/revenue risk.
- **Sprint 4.3 (Incident Intelligence)**: Triggers incident creation when `health_status == CRITICAL`.
- **Sprint 5 (AI Decision Engine)**: Analyzes `active_violations` for root-cause synthesis and remediation.
