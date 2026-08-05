# Business Flow Intelligence Engine (BFIE) Architecture

> **RootGuard Enterprise Architectural Specification**  
> **Status:** Final Approved Blueprint (Frozen Architectural Specification for Implementation)  
> **Target Layer:** Telemetry & Flow Intelligence Layer  

---

## 1. Purpose of the Business Flow Intelligence Engine (BFIE)

RootGuard Enterprise is an **AI-native Incident Intelligence Platform**. Unlike traditional infrastructure monitoring tools that evaluate servers, CPU utilization, or isolated microservice metrics, RootGuard evaluates system state through the lens of end-to-end **Business Flows**.

The **Business Flow Intelligence Engine (BFIE)** serves as the analytical core of RootGuard. It resides between raw microservice telemetry feeds and downstream AI decision intelligence engines. Its foundational purpose is to validate, normalize, and transform disparate, low-level technical signals (latency, error counts, HTTP status codes, trace spans) into structured, context-rich **Business Risk & Flow Health Insights**.

```text
+------------------------+
|  Business Flow Studio  |  (Topology Definition & SLA Specs)
+------------------------+
            |
            v
+------------------------+
|   Telemetry Sources    |  (Metrics, Traces, Logs, Synthetics)
+------------------------+
            |
            v
===================================================================================
  BUSINESS FLOW INTELLIGENCE ENGINE (BFIE)
  -------------------------------------------------------------------------------
  [Collector] ──► [Validator] ──► [Normalizer] ──► [Mapper] ──► [Health Engine]
                                                                      │
  [Summarizer]◄── [Evidence Store] ◄── [Incident] ◄── [Risk Engine] ◄─┴── [Impact]
===================================================================================
            |
            v
+------------------------+
|  Incident Intelligence |  (Root Cause Context & Signal Aggregation)
+------------------------+
            |
            v
+------------------------+
|   AI Decision Engine   |  (Automated Remediation & Analysis)
+------------------------+
```

---

## 2. Core Responsibilities

The BFIE operates as an autonomous, event-driven intelligence processing engine with eight primary responsibilities:

1. **Telemetry Ingestion & Gatekeeping**: Ingest heterogeneous telemetry streams and filter out malformed, unauthenticated, or corrupted payloads before down-stream processing.
2. **Telemetry Standardization**: Convert validated vendor metrics and distributed traces into a canonical, unified internal data representation.
3. **Dynamic Flow Association**: Real-time correlation of incoming service metrics with user-defined Business Flow DAG topologies (e.g., mapping a database latency spike to the `ShopFlow` checkout flow).
4. **Deterministic Service Health Evaluation**: Continuously compute service-level health states (`HEALTHY`, `WARNING`, `CRITICAL`, `UNKNOWN`) based on SLA latency budgets, error rates, and availability thresholds.
5. **Graph-Based Failure Propagation Analysis**: Traverse Business Flow Directed Acyclic Graphs (DAGs) to evaluate how upstream component degradation cascades to downstream dependencies.
6. **Quantified Business Risk Assessment**: Compute Customer Impact Scores (CIS) and map technical impairment to business exposure categories (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`).
7. **Incident Lifecycle Orchestration**: Detect anomalies, deduplicate alerts, and manage incident state transitions from initial discovery through stabilization and closure.
8. **AI-Ready Evidence Summarization**: Snapshot forensic data (metrics, logs, traces, topology) and compress it into a deterministic, noise-free context package optimized for consumption by the AI Decision Engine.

---

## 3. Internal Component Architecture

The BFIE consists of ten decoupled, single-responsibility logical components:

```text
                                  +-----------------------+
                                  |  Telemetry Sources    |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |  Telemetry Collector  |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |  Telemetry Validator  | <--- (Gatekeeper & Hygiene Filter)
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  | Telemetry Normalizer  |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  | Business Flow Mapper  | <--- (Business Flow Studio DAG)
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  | Service Health Engine |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |    Impact Analyzer    |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  | Business Risk Engine  | <--- (Financial & SLA Exposure Evaluator)
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |  Incident Generator   |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |    Evidence Store     |
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |  Evidence Summarizer  | <--- (Deterministic AI Context Aggregator)
                                  +-----------------------+
                                              |
                                              v
                                  +-----------------------+
                                  |  AI Decision Engine   |
                                  +-----------------------+
```

---

### 3.1 Telemetry Collector
- **Purpose**: Inbound edge gateway for external telemetry streams.
- **Responsibilities**: Operates stateless ingestion endpoints capable of receiving push-based metrics/traces (OTLP, webhooks) and executing pull-based polling jobs against configured metric endpoints.

---

### 3.2 Telemetry Validator
- **Purpose**: Strict hygiene gatekeeper protecting downstream analytical components from corrupted, malformed, or hostile telemetry signals.
- **Responsibilities**:
  - Validates payload syntax, schema compliance, timestamp validity, and structural integrity.
  - Enforces mandatory context metadata (Tenant ID, Service ID, or Endpoint reference).
  - Performs deduplication checks to drop repeated or out-of-order telemetry frames.
- **Validation Rules**:
  1. *Missing Service Identifier*: Drops payloads lacking an identifiable service ID, name, or endpoint URL.
  2. *Missing Business Flow Context*: Tags un-annotated payloads for fallback mapping; rejects payloads with invalid explicit flow IDs.
  3. *Invalid Timestamps*: Rejects timestamps set in the future ($>30\text{s}$) or older than max retention ($>1\text{h}$).
  4. *Negative / Out-of-Range Metrics*: Drops negative latencies, negative error counts, or non-numeric metric values.
  5. *Unsupported Telemetry Type*: Rejects events outside standard schemas (Metric, Trace, Log, Synthetic).
  6. *Duplicate Event Detection*: Filters identical event signatures within a 5-second sliding window.
  7. *Malformed Payloads*: Drops corrupted JSON/protobuf frames or oversized payloads ($>5\text{MB}$).
- **Invalid Telemetry Handling**: Invalid payloads are routed directly to a **Dead-Letter Queue (DLQ)** for audit logging and metric drops without triggering downstream exceptions.
- **Output**: Clean, validated Telemetry Packets with verified metadata schemas.
- **Why Validation Occurs Before Normalization**: Validation must execute *prior* to normalization to prevent CPU-intensive serialization, vendor translation, and memory allocation on garbage signals. Filtering unvalidated data at the edge guarantees component stability and prevents buffer pollution.

---

### 3.3 Telemetry Normalizer
- **Purpose**: Canonical data format translator.
- **Responsibilities**: Standardizes vendor-specific metric names, trace structures, and status codes into canonical RootGuard Telemetry Events (standardizing timestamps to UTC ISO-8601, converting units to milliseconds, and assigning uniform severity levels).

---

### 3.4 Business Flow Mapper
- **Purpose**: Contextual correlation layer.
- **Responsibilities**: Intersects incoming service identifiers and request headers with active Business Flow DAG topologies defined in the Workspace/Project context.

---

### 3.5 Service Health Engine
- **Purpose**: Deterministic state machine.
- **Responsibilities**: Evaluates normalized telemetry against service SLA budgets. Applies rolling-window time aggregations and hysteretic rules to compute service node health states (`HEALTHY`, `WARNING`, `CRITICAL`, `UNKNOWN`).

---

### 3.6 Impact Analyzer
- **Purpose**: Topographical propagation engine.
- **Responsibilities**: Conducts graph traversal across the Business Flow DAG when a service degrades. Computes reachability, identifies bottleneck nodes, and calculates the quantitative **Customer Impact Score (CIS)**.

---

### 3.7 Business Risk Engine
- **Purpose**: Translates technical system impairment into quantified business and operational risk exposure.
- **Responsibilities**:
  - Evaluates Customer Impact Scores (CIS) alongside node criticality and business SLAs.
  - Categorizes incidents into standardized Business Risk Levels (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`).
  - Measures contractual SLA breach risk, revenue loss probability, and functional capability loss.
- **Inputs**: Customer Impact Score (CIS), Service Criticality rating, Business Flow Topological Position, Active SLA Commitments, and Propagation Reachability Vectors.
- **Outputs**: Business Risk Classification, Financial Exposure Index, and Business Capability Impact Summary.
- **Business Risk Categories**:
  - `LOW`: Minor sub-component latency increase. No user-facing feature disruption or SLA budget threat.
  - `MEDIUM`: Non-critical service degradation or warning-level SLA budget consumption. Minor user experience degradation.
  - `HIGH`: Mission-critical component failure or severe entrypoint latency. High risk of immediate contractual SLA breach.
  - `CRITICAL`: Total breakdown of core business flows (e.g., complete checkout failure). Direct revenue loss, critical SLA default, or regulatory compliance breach.
- **Calculation Formula**:
  $$\text{Business Risk Score (BRS)} = \text{CIS} \times C_{\text{flow}} \times P_{\text{propagation}} \times S_{\text{SLA}}$$
  Where $C_{\text{flow}}$ is the business flow weight, $P_{\text{propagation}}$ is the downstream reach ratio, and $S_{\text{SLA}}$ is the SLA penalty multiplier.
- **Technical Impact vs. Business Risk**:
  - *Technical Impact*: Measures raw system degradation (e.g., Database P99 latency increased from 50ms to 800ms, Error rate = 4.2%).
  - *Business Risk*: Measures the commercial and operational consequence (e.g., 14% of checkout operations failing, $45,000/hr revenue at risk, Tier-1 customer SLA violation).

---

### 3.8 Incident Generator
- **Purpose**: Lifecycle state manager for business-impacting events.
- **Responsibilities**: Evaluates outputs from the Business Risk Engine to construct, deduplicate, update, and resolve Incident records. Prevents alert fatigue by grouping multiple correlated service degradations under a single Business Flow Incident.

---

### 3.9 Evidence Store
- **Purpose**: Forensic snapshot repository.
- **Responsibilities**: Automatically captures time-series metrics windows, trace span samples, error log extracts, and graph layout state at the exact moment of incident detection.

---

### 3.10 Evidence Summarizer
- **Purpose**: Transforms raw forensic evidence into concise, structured, AI-ready evidence packages.
- **Responsibilities**:
  - Aggregates metrics, logs, traces, service health, customer impact, and business risk into a single deterministic payload.
  - Applies intelligent compression and signal prioritization rules to eliminate redundant telemetry noise.
  - Formats data into a structured schema optimized for downstream Large Language Model (LLM) reasoning.
- **Inputs**: Raw Evidence Store snapshots (metric windows, trace trees, log buffers, graph layout) and Business Risk evaluation reports.
- **Outputs**: Deterministic, token-optimized AI Evidence Package.
- **Summarization Strategy & Compression Rules**:
  1. *Metric Downsampling*: Replaces raw 1-second metric feeds with statistical summaries (P50, P90, P99, Min, Max, Delta %).
  2. *Log Deduplication & Clustering*: Groups repetitive log stack traces by error signature, retaining only representative exemplars and occurrence counts.
  3. *Trace Path Trimming*: Filters out normal 200 OK trace subtrees; retains only critical path spans experiencing errors or anomalous latency.
  4. *Topological Context Prioritization*: Places root-cause candidate nodes and entrypoint nodes at the head of the context window.
- **Information Prioritization Sequence**:
  $$\text{Business Risk} \longrightarrow \text{Customer Impact} \longrightarrow \text{Root-Cause Candidates} \longrightarrow \text{Anomalous Traces} \longrightarrow \text{Error Logs} \longrightarrow \text{Metric Deltas}$$
- **Why AI Should Consume Summarized Evidence Instead of Raw Telemetry**:
  - *Token Window Efficiency*: Raw telemetry spans thousands of log lines and metric frames, rapidly exceeding LLM context windows and causing high latency/cost.
  - *Noise Elimination*: 95%+ of raw telemetry during an incident consists of secondary noise; summarization isolates signal from noise.
  - *Deterministic Reasoning*: Providing pre-aggregated statistical baselines prevents LLM hallucination and arithmetic errors during root-cause inference.

---

## 4. End-to-End Data Flow Pipeline

```text
[Raw Telemetry Input]
        │
        ▼
1. INGESTION ----------> Telemetry Collector receives external stream
        │
        ▼
2. VALIDATION ---------> Telemetry Validator checks schema, integrity & hygiene (rejects/DLQ if invalid)
        │
        ▼
3. NORMALIZATION ------> Telemetry Normalizer converts to Canonical Metric / Trace Event
        │
        ▼
4. MAPPING ------------> Business Flow Mapper correlates event to Workspace -> Project -> Env -> Flow DAG
        │
        ▼
5. HEALTH EVAL --------> Service Health Engine updates Service Node state (HEALTHY/WARNING/CRITICAL/UNKNOWN)
        │
        ├──────► If State Change / Violation:
        │
        ▼
6. IMPACT ANALYSIS ----> Impact Analyzer computes DAG propagation reachability & Customer Impact Score (CIS)
        │
        ▼
7. RISK ENGINE --------> Business Risk Engine evaluates Business Risk Category (LOW/MEDIUM/HIGH/CRITICAL)
        │
        ▼
8. INCIDENT GENERATION -> Incident Generator creates/updates Incident record & manages lifecycle state
        │
        ▼
9. EVIDENCE CAPTURE ---> Evidence Store snapshots metric windows, trace spans, logs & graph topology
        │
        ▼
10. SUMMARIZATION ------> Evidence Summarizer compresses forensic data into deterministic AI Evidence Package
        │
        ▼
[AI Decision Engine Outbound]
```

---

## 5. Event Pipeline Specifications

### 5.1 Inbound Events
The BFIE accepts four fundamental inbound event types:
1. **Metric Event**: Quantitative time-series data containing metric name, service identifier, numeric value, unit, and timestamp.
2. **Trace Span Event**: Distributed tracing telemetry containing trace ID, span ID, parent span ID, service name, operation, duration, and status code.
3. **Log Event**: Structured log entries containing severity level, message text, service ID, and stack trace payloads.
4. **Synthetic Probe Event**: Periodic synthetic health check probe results indicating HTTP status, ping latency, or payload assertion outcomes.

### 5.2 Internal Validation & Risk Events
1. **`TelemetryValidated`**: Emitted when a packet passes hygiene rules and proceeds to normalization.
2. **`TelemetryRejected`**: Emitted when a packet breaches validation rules; routed to Dead-Letter Queue.
3. **`BusinessRiskEvaluated`**: Emitted when Impact Analyzer and Risk Engine complete risk categorization.

### 5.3 Outbound Events
The BFIE emits structured outbound domain events consumed by downstream UI notifications, audit logs, and the AI Decision Engine:
1. **`BusinessFlowHealthChanged`**: Emitted when a Business Flow's aggregated health state shifts.
2. **`IncidentDetected`**: Emitted when a new incident is created due to SLA breach or critical node failure.
3. **`BusinessRiskEscalated`**: Emitted when risk level escalates (e.g., `MEDIUM` $\rightarrow$ `HIGH`).
4. **`AIEvidencePackageReady`**: Emitted when Evidence Summarizer completes compiling the AI-ready payload.
5. **`IncidentResolved`**: Emitted when service health metrics return to acceptable baseline parameters for the required stabilization window.

---

## 6. Business Flow Mapping Strategy

Attaching telemetry to a Business Flow requires resolving an un-annotated technical telemetry signal to a specific node within a multi-tenant business flow DAG topology. The BFIE executes a multi-tiered resolution algorithm:

```text
                                [ Incoming Signal ]
                                         │
                                         ▼
                      Has Explicit Flow Tag Header? (X-RootGuard-Flow-ID)
                                     /       \
                               (Yes)/         \(No)
                                   ▼           ▼
                    [Direct Flow Match]    Match Service Endpoint URI & Env ID
                                                   /       \
                                             (Yes)/         \(No)
                                                 ▼           ▼
                                 [Endpoint Match]     Match Service Name & Project ID
                                                             /       \
                                                       (Yes)/         \(No)
                                                           ▼           ▼
                                           [Service Name Match]   [Unassigned Metric Pool]
```

1. **Explicit Context Propagation (Highest Precedence)**: Incoming HTTP requests, gRPC metadata, or distributed tracing headers containing explicit tags (`X-RootGuard-Flow-ID`, `X-RootGuard-Tenant-ID`) directly bind the payload to the corresponding Business Flow.
2. **Endpoint Uniform Resource Identifier Match**: In the absence of explicit headers, the mapper matches incoming request target URIs against the `endpoint_url` properties configured on nodes in the Environment.
3. **Service Entity Association**: Telemetry tagged with a recognized `service_id` or `service_name` is mapped to all nodes representing that service within active Project Business Flows.
4. **Unassigned Telemetry Handling**: Signals that cannot be associated with any active Business Flow topology are routed to an isolation pool for telemetry health tracking without triggering false business flow alarms.

---

## 7. Service Health Model

Each service node within a Business Flow DAG exists in exactly one of four deterministic health states.

```text
    +-------------------------------------------------------------+
    |                          HEALTHY                            |
    +-------------------------------------------------------------+
         │                                           ▲
         │ SLA Latency Budget > 80%                  │ All Metrics Recovered
         │ OR Error Rate > Warning Threshold         │ for Stabilization Window
         ▼                                           │
    +-------------------------------------------------------------+
    |                          WARNING                            |
    +-------------------------------------------------------------+
         │                                           │
         │ SLA Latency Budget > 100%                 │ Metrics Drop Below
         │ OR Error Rate > Critical Threshold        │ Critical Threshold
         ▼                                           ▼
    +-------------------------------------------------------------+
    |                          CRITICAL                           |
    +-------------------------------------------------------------+
```

### 7.1 Health States
- **`HEALTHY`**: All service metrics operate well within configured SLA budgets.
- **`WARNING`**: Service metrics exceed warning thresholds (e.g., latency consumes $>80\%$ of SLA limit or error rate exceeds $2\%$). The service remains functional, but buffer capacity is depleted.
- **`CRITICAL`**: Service metrics breach hard SLA limits (e.g., latency $>100\%$ of budget or error rate $>5\%$), or synthetic probes report total unresponsiveness.
- **`UNKNOWN`**: Telemetry heartbeat is missing for a duration exceeding the configured timeout window (e.g., no telemetry received for $>180$ seconds).

### 7.2 State Transition & Hysteresis Rules
To eliminate metric flap (rapid toggling between states due to momentary spikes), health transitions enforce **hysteretic time windows**:
- **Degradation Transition (`HEALTHY` $\rightarrow$ `WARNING` / `CRITICAL`)**: Triggers instantly upon sustained violation across $N$ consecutive evaluation cycles.
- **Recovery Transition (`CRITICAL` / `WARNING` $\rightarrow$ `HEALTHY`)**: Requires sustained compliance across a **Stabilization Window** (e.g., 60 consecutive seconds without violation) before clearing the degraded status.

---

## 8. Impact Analysis & Propagation Model

### 8.1 Directed Acyclic Graph (DAG) Failure Propagation
When a node in a Business Flow DAG degrades, the Impact Analyzer computes the directional impact:

```text
  [ Customer Node ] (Third Party)
         │
         ▼
  [ API Gateway ] (Node A - HEALTHY)
         │
         ▼
  [ Checkout Service ] (Node B - WARNING)
        / \
       /   \
      ▼     ▼
  [Payment]  [Inventory] (Node D - CRITICAL failure)
```

- **Upstream Blast Radius**: Traverses backward along incoming edge dependencies to identify which entrypoint nodes (e.g., API Gateways, Web Frontends) and customer touchpoints are impaired by the failure of Node D.
- **Downstream Cascade Risk**: Traverses forward along outgoing edges to predict which secondary services (e.g., Notification Services, Analytics Pipelines) will experience starvation or timeout errors.

### 8.2 Customer Impact Score (CIS) Calculation
The **Customer Impact Score (CIS)** is a scalar value between $0.0$ and $100.0$ quantifying real-time user impairment:

$$\text{CIS} = \min\left(100, \sum_{i \in \text{Nodes}} W_{\text{crit}}(i) \times S_{\text{health}}(i) \times D_{\text{position}}(i)\right)$$

Where $W_{\text{crit}}(i)$ represents node criticality weight (`MISSION_CRITICAL`: 4.0, `HIGH`: 2.5, `MEDIUM`: 1.0, `LOW`: 0.25), $S_{\text{health}}(i)$ is the degradation coefficient (`HEALTHY`: 0.0, `WARNING`: 0.3, `CRITICAL`: 1.0, `UNKNOWN`: 0.5), and $D_{\text{position}}(i)$ is the topological position multiplier.

---

## 9. Business Risk Calculation & Impact Distinction

The **Business Risk Engine** evaluates system state beyond technical metrics to quantify organizational exposure:

```text
+-----------------------+      +-----------------------+      +-----------------------+
|  TECHNICAL IMPACT     |      |  BUSINESS EXPOSURE    |      |  BUSINESS RISK LEVEL  |
|  - Latency: 1200ms    | ───► |  - Flow: ShopFlow     | ───► |                       |
|  - Error Rate: 6.8%   |      |  - SLA Penalty: Active|      |     CRITICAL RISK     |
|  - Node: Payment Svc  |      |  - Revenue Impact: High|     |                       |
+-----------------------+      +-----------------------+      +-----------------------+
```

### Distinction Between Technical Impact and Business Risk
| Aspect | Technical Impact | Business Risk |
| :--- | :--- | :--- |
| **Domain** | Systems Engineering & Infrastructure | Executive & Operational Governance |
| **Primary Unit** | Latency (ms), Error Rate (%), CPU (%) | Financial Loss ($), SLA Breaches (#), CIS Score |
| **Question Addressed**| *"What technical component is broken?"* | *"What business capability is impaired and what is the cost?"* |
| **Action Trigger** | Internal engineering alert | Executive escalation & automated mitigation response |

---

## 10. Incident Lifecycle Management

```text
  [ Telemetry Violation & Risk Assessment ]
                     │
                     ▼
              +--------------+
              |  DETECTED    |  (Validation passed, initial CIS & Business Risk computed)
              +--------------+
                     │
                     ▼
              +--------------+
              |  ANALYZING   |  (Evidence Store captures snapshots; Summarizer compiles AI payload)
              +--------------+
                     │
                     ▼
              +--------------+
              |  CONFIRMED   |  (Validated by AI Decision Engine or Human Operator)
              +--------------+
                     │
                     ▼
              +--------------+
              |  RESOLVED    |  (Telemetry metrics return to HEALTHY for stabilization window)
              +--------------+
                     │
                     ▼
              +--------------+
              |   CLOSED     |  (Post-incident review complete & evidence package archived)
              +--------------+
```

### 10.1 Lifecycle States
1. **`DETECTED`**: The Telemetry Validator and Health Engine identify an SLA breach. Business Risk Engine classifies initial risk level.
2. **`ANALYZING`**: Impact Analyzer maps DAG propagation. Evidence Store snapshots raw data, and Evidence Summarizer compiles the deterministic AI Evidence Package.
3. **`CONFIRMED`**: The incident is validated by the AI Decision Engine or acknowledged by an operator. Active notification workflows engage.
4. **`RESOLVED`**: All affected nodes return to `HEALTHY` status and maintain compliance throughout the stabilization window.
5. **`CLOSED`**: Post-incident review is complete, evidence package is archived, and the lifecycle terminates.

---

## 11. Evidence Summarization & AI Layer Integration

### 11.1 Evidence Summarizer Output Payload Schema
The Evidence Summarizer converts raw evidence into a structured, deterministic AI Payload:

```text
+-----------------------------------------------------------------+
|               DETERMINISTIC AI EVIDENCE PACKAGE                 |
+-----------------------------------------------------------------+
|  1. BUSINESS CONTEXT                                            |
|     - Workspace ID / Project ID / Environment ID / Flow ID      |
|     - Flow Name & Status: "ShopFlow E-Commerce (CRITICAL)"      |
|                                                                 |
|  2. RISK & IMPACT ASSESSMENT                                    |
|     - Business Risk Level: CRITICAL                             |
|     - Customer Impact Score (CIS): 88.5 / 100.0                |
|     - SLA Violation Status: BREACHED (Payment Svc > 300ms SLA)  |
|                                                                 |
|  3. TOPOLOGY & CANDIDATE RANKING                                |
|     - Primary Suspect Node: "Payment Service" (CRITICAL)        |
|     - Affected Upstream Nodes: ["Checkout Service", "Gateway"]  |
|     - Unaffected Downstream Nodes: ["Notification Service"]     |
|                                                                 |
|  4. SUMMARIZED METRIC DELTAS                                    |
|     - Payment Svc Latency: Baseline 120ms -> Current 1450ms     |
|     - Payment Svc Error Rate: Baseline 0.1% -> Current 8.4%     |
|                                                                 |
|  5. CLUSTERED ERROR LOG EXEMPLARS                               |
|     - Signature #1 (42 occurrences): "ConnectionTimeout: DB"  |
|                                                                 |
|  6. CRITICAL TRACE PATH                                         |
|     - Span ID: #tr-9921 -> Payment Svc HTTP 504 (1450ms)        |
+-----------------------------------------------------------------+
```

### 11.2 Interaction Flow with AI Decision Engine
```text
[ Evidence Summarizer ] ──► (Deterministic AI Evidence Package) ──► [ AI Decision Engine ]
                                                                             │
                                                                             ▼
                                                                - Synthesizes Root Cause
                                                                - Recommends Remediation
                                                                - Drafts Incident Summary
```

---

## 12. Telemetry Extensibility & Adapter Architecture

To support future telemetry sources (Datadog, New Relic, AWS CloudWatch, Jaeger, custom HTTP hooks) without modifying the core BFIE logic, the engine utilizes a **Pluggable Telemetry Adapter Architecture**.

```text
+---------------------+    +---------------------+    +---------------------+
| Prometheus Adapter  |    | OpenTelemetry (OTLP)|    | Custom Webhook Provider|
+---------------------+    +---------------------+    +---------------------+
          \                           │                           /
           \                          │                          /
            ▼                         ▼                         ▼
+-------------------------------------------------------------------+
|               UNIFIED TELEMETRY ADAPTER INTERFACE                 |
+-------------------------------------------------------------------+
                                  │
                                  ▼  (Emits Raw Telemetry Streams)
+-------------------------------------------------------------------+
|                  TELEMETRY COLLECTOR & VALIDATOR                  |
+-------------------------------------------------------------------+
                                  │
                                  ▼  (Proceeds to BFIE Core Pipeline)
+-------------------------------------------------------------------+
|            BUSINESS FLOW INTELLIGENCE ENGINE (BFIE)               |
+-------------------------------------------------------------------+
```

### Adapter Responsibilities
1. **Protocol Ingestion**: Handles vendor-specific transport protocols (gRPC, HTTP POST, Prometheus pull scrapes).
2. **Field Translation**: Maps vendor metric names to canonical RootGuard telemetry primitives (`latency_ms`, `error_count`, `request_count`).
3. **Authentication & Tenant Binding**: Validates incoming vendor tokens and binds incoming payloads to the correct RootGuard Organization tenant.

Adding a new telemetry provider requires creating a new Adapter module implementing the Unified Adapter Interface; the core BFIE pipeline remains completely untouched.
