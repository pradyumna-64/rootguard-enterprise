# Sprint 4.2.1 – Business Flow Mapper Technical Specification

> **RootGuard Enterprise Architectural Specification**  
> **Status:** Approved Architectural Specification (Clarified for Implementation)  
> **Sprint:** 4.2.1 – Business Flow Mapper (Architecture & Technical Design)  
> **Target Layer:** Telemetry & Business Flow Intelligence Layer  

---

## 1. Component Overview

### 1.1 Purpose
The **Business Flow Mapper** is the core contextualization component of the RootGuard Business Flow Intelligence Engine (BFIE). Its sole purpose is to receive validated, normalized telemetry events and map them to their parent **Business Flow** graph topology, identifying the specific microservice node, its position within the Directed Acyclic Graph (DAG), its criticality, entry point status, and structural dependencies.

### 1.2 Responsibilities
1. **Service & Environment Resolution**: Resolve the low-level `Service` entity and its parent `Environment` from telemetry event identifiers.
2. **Business Flow Association**: Query and correlate active `BusinessFlow` DAG topologies associated with the target environment.
3. **Graph Node Identification**: Correlate pre-parsed DAG topology nodes to locate the exact node matching the incoming telemetry service.
4. **Adjacency & Dependency Computation**: Analyze graph edges to determine node in-degree (entry point detection), upstream parent nodes, and downstream child nodes.
5. **Context Packaging**: Construct and emit an immutable `BusinessFlowContext` DTO for downstream evaluation.

### 1.3 Position in BFIE Pipeline

```text
+-----------------------+
|   Telemetry Event     |  (Sprint 4.1 Ingestion & Validation)
+-----------------------+
            │
            ▼
+-----------------------+
| Business Flow Mapper  |  <--- [Sprint 4.2.1 IN SCOPE]
+-----------------------+
            │
            ▼
+-----------------------+
| Service Health Engine |  (Sprint 4.2.2 - Deterministic Health Evaluation)
+-----------------------+
            │
            ▼
+-----------------------+
|    Impact Analyzer    |  (Sprint 4.2.3 - Failure Propagation)
+-----------------------+
            │
            ▼
+-----------------------+
| Business Risk Engine  |  (Sprint 4.3 - Customer Impact Scoring)
+-----------------------+
```

### 1.4 Design Goals
- **Single Responsibility**: Focus exclusively on resolving business flow topology context without side effects.
- **High Throughput & Sub-Millisecond Latency**: Sub-0.5ms graph resolution via pre-parsed in-memory DAG compilation.
- **Deterministic Mapping**: Guarantee identical context generation given identical telemetry inputs and topology configurations.
- **Resilient Fallback**: Gracefully handle unmapped services, missing flows, or corrupt graph layouts without crashing the pipeline.

### 1.5 Non-Goals
The Business Flow Mapper **must NOT**:
- Calculate service health states (`HEALTHY`, `WARNING`, `CRITICAL`).
- Evaluate SLA latency violations or error rate budgets.
- Compute Customer Impact Scores (CIS) or Business Exposure categories.
- Create or manage Incidents.
- Generate AI remediation recommendations.

---

## 2. Component Inputs & Missing Service Behavior

### 2.1 Primary Input DTO: `TelemetryEvent`
| Field | Type | Required | Description |
| :--- | :--- | :---: | :--- |
| `id` | `UUID` | Yes | Unique telemetry event identifier |
| `organization_id` | `UUID` | Yes | Tenant organization identifier |
| `source_id` | `UUID` | Yes | Ingestion source identifier |
| `service_id` | `UUID` | Optional* | Target Service ID (*required for mapped telemetry*) |
| `event_type` | `str` | Yes | Telemetry classification (`METRIC`, `TRACE`, `LOG`, `SYNTHETIC`) |
| `metric_name` | `str` | Optional | Name of telemetry metric (e.g. `http_request_duration_ms`) |
| `latency_ms` | `float` | Optional | Recorded latency in milliseconds |
| `error_count` | `int` | Optional | Error count in telemetry sample |
| `request_count` | `int` | Optional | Request count in telemetry sample |
| `status_code` | `int` | Optional | HTTP status code |
| `timestamp` | `datetime` | Yes | Event occurrence timestamp (UTC) |

### 2.2 Missing Service Behavior
When a `TelemetryEvent` cannot be resolved to a valid `Service` record (e.g. `service_id` is null or does not exist in the database):
1. The Mapper raises a `ServiceResolutionError` exception.
2. The Ingestion Gatekeeper intercepts `ServiceResolutionError`, logs a structured security warning, and routes the raw telemetry payload to the `dead_letter_telemetry` table (DLQ) with code `MISSING_SERVICE_ID` or `UNKNOWN_SERVICE`.
3. The Mapper outputs `None`, halting downstream health evaluation for that specific invalid event.

### 2.3 Domain Entities & Repositories
- **`Service` Entity**: Contains `id`, `environment_id`, `name`, `service_type`, `criticality`, `health_status`.
- **`Environment` Entity**: Contains `id`, `project_id`, `name`, `environment_type`, `region`.
- **`BusinessFlow` Entity**: Contains `id`, `environment_id`, `name`, `version`, `sla_max_latency_ms`, `is_active`, `graph_layout_json`.
- **`ServiceRepository`**: Data access interface for `services` table.
- **`EnvironmentRepository`**: Data access interface for `environments` table.
- **`BusinessFlowRepository`**: Data access interface for `business_flows` table.

---

## 3. Component Outputs & Multi-Flow Ownership

### 3.1 Multiple Business Flow Ownership Strategy
A single `Service` (e.g. `API Gateway` or `Payment Service`) may participate in **multiple Business Flows** within the same environment (e.g. both `Checkout Flow` and `Subscription Flow`).

**Mapping Strategy**:
1. The Mapper queries all active Business Flows in the environment and correlates all DAG topologies containing the service.
2. The primary active flow (highest priority / version) is mapped to the primary fields (`business_flow_id`, `business_flow_name`, `flow_sla_max_latency_ms`).
3. Additional participating flow IDs and names are populated in `associated_flow_ids: List[UUID]` and `associated_flow_names: List[str]`. This provides downstream engines (Service Health & Risk Engines) with complete multi-flow impact exposure without duplicating events.

### 3.2 Output DTO: `BusinessFlowContext`

```python
class BusinessFlowContext(BaseModel):
    """Contextualized Business Flow metadata packaging for downstream BFIE components."""
    
    # Event & Tenant Identity
    event_id: UUID
    organization_id: UUID
    source_id: UUID
    
    # Environment Scope
    environment_id: UUID
    environment_name: str
    environment_type: str  # DEV, STAGING, PROD
    
    # Service Scope
    service_id: UUID
    service_name: str
    service_type: str  # MICROSERVICE, API_GATEWAY, DATABASE, THIRD_PARTY
    
    # Primary Business Flow Scope
    business_flow_id: UUID
    business_flow_name: str
    business_flow_version: int
    flow_sla_max_latency_ms: float
    
    # Multi-Flow Association Scope
    associated_flow_ids: List[UUID] = []
    associated_flow_names: List[str] = []
    
    # Graph Node Topology Scope
    node_id: str  # Node identifier in graph_layout_json (e.g. 'node-checkout')
    node_name: str  # Display name in canvas (e.g. 'Checkout Service')
    node_criticality: str  # LOW, MEDIUM, HIGH, MISSION_CRITICAL
    is_entry_point: bool  # True if node in-degree == 0 (e.g. Customer, Edge Gateway)
    node_sla_latency_ms: Optional[float] = None
    
    # Adjacency Relationships
    upstream_node_ids: List[str] = []
    downstream_node_ids: List[str] = []
    
    # Execution Metadata
    mapping_status: str  # FULLY_MAPPED, UNMAPPED_FLOW, DEGRADED_NODE
    mapped_at: datetime
```

---

## 4. Graph Parsing & Performance Architecture

### 4.1 Graph Parsing Strategy (One-Time Compiled DAG)
- `graph_layout_json` is **never deserialized per telemetry event**.
- Upon loading or cache insertion, the JSON payload is parsed **once** into an in-memory `CompiledDAGGraph` data structure:
  ```python
  class CompiledDAGGraph:
      flow_id: UUID
      flow_name: str
      version: int
      sla_max_latency_ms: float
      node_map: Dict[UUID, CompiledNode]  # service_id -> CompiledNode
      adjacencies: Dict[str, AdjacencyInfo]  # node_id -> (in_degree, upstream_ids, downstream_ids)
  ```
- Telemetry event lookups query pre-compiled dictionary maps in **O(1)** constant time.

### 4.2 LRU Cache Design & Concurrency
- **Cache Key**: `(environment_id, service_id)`
- **Cache Size**: Maximum **10,000 entries** (LRU eviction policy via `cachetools.LRUCache` or `collections.OrderedDict`).
- **TTL Expiration**: **60 seconds** time-to-live safety sweep.
- **Invalidation Strategy**:
  - **Explicit Purge**: Triggered immediately upon `BUSINESS_FLOW_UPDATED`, `BUSINESS_FLOW_DELETED`, `SERVICE_UPDATED`, or `SERVICE_DELETED` events via cache manager method `invalidate(environment_id)`.
  - **Version Validation**: Cache entries store `flow_version`. If DB version differs, entry is updated.
- **Concurrency & Thread Safety**:
  - Cache access is protected by an asynchronous lock (`asyncio.Lock`) / read-write mutex (`threading.RLock`) to guarantee safe concurrent reads and atomic cache updates during high-throughput event bursts.

### 4.3 Performance Target Clarification
- **Architectural Benchmark Target**: **5,000+ events/second** per worker node.
- **Latency Budget**: Sub-0.5ms resolution time per event when served from the LRU topology cache.

---

## 5. Database Access & Indexing Specification

### 5.1 Tables & Queries
```python
# Service Query
SELECT id, environment_id, name, service_type, criticality, health_status, endpoint_url 
FROM services WHERE id = :service_id;

# Environment Query
SELECT id, project_id, name, environment_type, region 
FROM environments WHERE id = :environment_id;

# Business Flow Query
SELECT id, environment_id, name, description, sla_max_latency_ms, version, status, is_active, graph_layout_json 
FROM business_flows WHERE environment_id = :environment_id AND is_active = true;
```

### 5.2 Required Database Indexes
- `ix_services_id` ON `services(id)`
- `ix_services_environment_id` ON `services(environment_id)`
- `ix_environments_id` ON `environments(id)`
- `ix_business_flows_environment_id` ON `business_flows(environment_id)`
- `ix_business_flows_is_active` ON `business_flows(is_active)`

---

## 6. Business Flow Versioning & Cache Consistency

1. **Version Invalidation**:
   - Each `BusinessFlow` maintains an integer `version` field (e.g. `v1`, `v2`, `v3`).
   - When a flow layout is modified in Flow Studio, `BusinessFlow.version` increments and `graph_layout_json` updates.
2. **Consistency Protocol**:
   - The Flow Studio service emits an in-memory cache invalidation event upon flow update.
   - Cache entry for `(environment_id, service_id)` is evicted.
   - The subsequent telemetry event fetches the newest `version` from PostgreSQL, compiles the new `CompiledDAGGraph`, and updates the cache.
   - Eventual consistency is achieved within **< 5 milliseconds**.

---

## 7. Data Structures & JSON Payload Specifications

### 7.1 Request DTO: `BusinessFlowMappingRequest`
```json
{
  "event_id": "c1ec7e7c-82e1-44a6-99dc-137c13029df1",
  "organization_id": "0b7ec8db-4409-4e16-bba1-71cd7e913e71",
  "source_id": "28d6a981-67ce-4a61-a543-e1458fb0f392",
  "service_id": "bd3c8884-236d-46f5-b0bb-28a7e05d484c",
  "event_type": "METRIC",
  "metric_name": "http_request_duration_ms",
  "latency_ms": 150.0,
  "error_count": 0,
  "request_count": 1,
  "status_code": 200,
  "timestamp": "2026-08-05T20:30:00Z"
}
```

### 7.2 Output DTO: `BusinessFlowContext`
```json
{
  "event_id": "c1ec7e7c-82e1-44a6-99dc-137c13029df1",
  "organization_id": "0b7ec8db-4409-4e16-bba1-71cd7e913e71",
  "source_id": "28d6a981-67ce-4a61-a543-e1458fb0f392",
  "environment_id": "2ab247e8-46b7-4e8a-8e94-5326c64fbbbc",
  "environment_name": "Development",
  "environment_type": "DEV",
  "service_id": "bd3c8884-236d-46f5-b0bb-28a7e05d484c",
  "service_name": "Checkout Service",
  "service_type": "MICROSERVICE",
  "business_flow_id": "d10b7f8a-7a07-4ad2-8613-1ffa14532ff0",
  "business_flow_name": "E-Commerce Checkout",
  "business_flow_version": 3,
  "flow_sla_max_latency_ms": 1000.0,
  "associated_flow_ids": [
    "d10b7f8a-7a07-4ad2-8613-1ffa14532ff0"
  ],
  "associated_flow_names": [
    "E-Commerce Checkout"
  ],
  "node_id": "node-checkout",
  "node_name": "Checkout Service",
  "node_criticality": "MISSION_CRITICAL",
  "is_entry_point": false,
  "node_sla_latency_ms": 250.0,
  "upstream_node_ids": [
    "node-api-gateway"
  ],
  "downstream_node_ids": [
    "node-payment",
    "node-inventory"
  ],
  "mapping_status": "FULLY_MAPPED",
  "mapped_at": "2026-08-05T20:30:00.045Z"
}
```

---

## 8. Error Handling & Edge Cases

| Exception / Error Scenario | Error Code | Mapper Behavior | Downstream Impact |
| :--- | :--- | :--- | :--- |
| **Missing `service_id` in Event** | `MISSING_SERVICE_ID` | Raises `ServiceResolutionError`; routes payload to DLQ. | Event halted; DLQ record created. |
| **Unknown `service_id` (Not in DB)** | `UNKNOWN_SERVICE` | Raises `ServiceResolutionError`; routes payload to DLQ. | Event halted; DLQ record created. |
| **Unknown `environment_id`** | `UNKNOWN_ENVIRONMENT` | Log error; emit context with `UNMAPPED_ENVIRONMENT`. | Processed as unmapped raw telemetry. |
| **No Active Business Flow** | `NO_FLOW_ASSOCIATED` | Emit fallback context with `mapping_status = UNMAPPED_BUSINESS_FLOW`. | Bypasses Flow Health Engine. |
| **Corrupted `graph_layout_json`** | `CORRUPTED_DAG_LAYOUT` | Log error; fall back to Service-level context matching. | Processed without graph adjacency. |
| **Duplicate Node Names in DAG** | `DUPLICATE_NODE_MATCH` | Matches first node by `service_id` primary key. | Warning logged; deterministic match. |
| **Node Missing Metadata** | `INCOMPLETE_NODE_META` | Inherit default values (`criticality = MEDIUM`). | Context populated with safe defaults. |

---

## 9. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Telemetry as Telemetry Event Stream
    participant Mapper as Business Flow Mapper
    participant SvcRepo as Service Repository
    participant EnvRepo as Environment Repository
    participant FlowRepo as Business Flow Repository
    participant Cache as Topology Memory Cache
    participant Context as BusinessFlowContext DTO

    Telemetry->>Mapper: map_event(event)
    Mapper->>SvcRepo: get_by_id(event.service_id)
    SvcRepo-->>Mapper: Service Entity (environment_id)
    
    Mapper->>EnvRepo: get_by_id(service.environment_id)
    EnvRepo-->>Mapper: Environment Entity
    
    Mapper->>Cache: check_cache(env_id, service_id)
    alt Cache Hit (O(1) Pre-compiled DAG)
        Cache-->>Mapper: CompiledDAGGraph & Adjacencies
    else Cache Miss
        Mapper->>FlowRepo: list_by_environment(env_id, is_active=true)
        FlowRepo-->>Mapper: List[BusinessFlow]
        Mapper->>Mapper: Compile CompiledDAGGraph & Pre-compute Adjacencies
        Mapper->>Cache: update_cache(env_id, service_id, CompiledDAGGraph)
    end
    
    Mapper->>Context: Construct BusinessFlowContext(...)
    Context-->>Mapper: BusinessFlowContext DTO
    Mapper-->>Telemetry: Return Mapped Context
```

---

## 10. Development Verification API Specification

- **HTTP Method**: `POST`
- **Path**: `/api/v1/telemetry/mapper/verify`
- **Request Body**: `{"service_id": "bd3c8884-236d-46f5-b0bb-28a7e05d484c", "event_type": "METRIC", "metric_name": "http_request_duration_ms", "latency_ms": 180.0}`
- **Response (`200 OK`)**: Returns full JSON `BusinessFlowContext`.

---

## 11. Unit Testing Strategy & Acceptance Criteria

### 11.1 Test Matrix
- **Happy Path**: Valid event with compiled DAG returns `FULLY_MAPPED` context.
- **Entry Point Detection**: `Customer` node returns `is_entry_point == True`.
- **Multi-Flow Association**: Shared `Payment Service` returns `associated_flow_ids` for all participating flows.
- **Cache Eviction**: Updating `BusinessFlow.version` purges LRU entry and re-compiles DAG.
- **Missing Service**: Null or invalid `service_id` raises `ServiceResolutionError` and creates DLQ entry.
- **Target Coverage**: **>= 95%**.

### 11.2 Acceptance Criteria
1. **Single Responsibility**: Mapper handles *only* context mapping; zero health/CIS/risk calculation logic.
2. **Pre-compiled DAG Performance**: Sub-0.5ms mapping time per event via one-time compiled DAG in LRU cache.
3. **Multi-Flow Awareness**: Correctly maps primary flow and populates `associated_flow_ids` for shared microservices.
4. **Resilient Failure & DLQ**: Unmapped services route to DLQ with `MISSING_SERVICE_ID` without pipeline crashes.
5. **Thread Safety**: Concurrent events access LRU cache under lock protection without race conditions.
6. **Version Consistency**: Updating flow version immediately purges stale cache entries.
