# Technical Specification – Sprint 5.3: Remediation Planner

## 1. Executive Summary & Component Purpose

The **Remediation Planner** is the third operational module of the **RootGuard Enterprise AI Decision Engine** (Sprint 5.3). 

Its primary purpose is to consume the immutable `ReasoningResult` DTO produced by the **AI Reasoning Engine** (Sprint 5.2) and synthesize a structured, deterministic, prioritized, and risk-assessed **`RemediationPlan`** DTO. 

The Remediation Planner bridges automated root cause diagnostics with operational recovery by prescribing concrete, step-by-step mitigation, stabilization, and resolution playbooks.

> [!IMPORTANT]
> ### DETERMINISTIC TEMPLATE-DRIVEN PLANNING MANDATE
> Unlike Sprint 5.2 (which utilizes bounded LLM reasoning for diagnostic correlation), Sprint 5.3 is **100% deterministic and template-driven**. It uses **ZERO generative AI** during remediation planning. Given identical diagnostic input (`ReasoningResult`), the Remediation Planner guarantees **100% reproducible output**, ensuring auditability for enterprise compliance.

> [!CAUTION]
> ### STRICT ARCHITECTURAL BOUNDARY: PLANNING ONLY (ZERO EXECUTION MANDATE)
> The Remediation Planner operates strictly as a **deterministic recommendation engine**.
> 
> **PERMITTED (MAY):**
> - Generate structured remediation plans
> - Prioritize remediation actions
> - Recommend rollback strategies
> - Estimate execution duration & impact
> - Recommend action owners & team assignments
> - Recommend required approval levels
>
> **PROHIBITED (MUST NOT):**
> - Execute shell commands or local scripts
> - Restart containers or pods
> - Scale Kubernetes deployments or node pools
> - Modify infrastructure or cloud resources
> - Deploy code patches or playbooks
> - Trigger CI/CD pipelines or webhooks
> - Call cloud provider APIs (AWS, GCP, Azure)
> - Perform autonomous or self-healing execution loops
>
> Its sole responsibility is assembling an immutable, human-auditable, schema-validated `RemediationPlan` DTO suitable for review by SREs, Incident Commanders, or downstream human-in-the-loop authorization gates.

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
┌─────────────────────────────────────────────────────────────┐
│               Sprint 5.3: REMEDIATION PLANNER               │
│                                                             │
│ ┌──────────────────────────┐   ┌──────────────────────────┐ │
│ │ Playbook Template Engine │   │   Action Prioritizer &   │ │
│ │ (Fault-Category Matched) │   │ Time-Horizon Classifier  │ │
│ └────────────┬─────────────┘   └────────────┬─────────────┘ │
│              └──────────────┬───────────────┘               │
│                             ▼                               │
│              ┌─────────────────────────────┐                │
│              │ Risk & Rollback Evaluator   │                │
│              └──────────────┬──────────────┘                │
└─────────────────────────────┼───────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│               RemediationPlan (Immutable DTO)               │
│                                                             │
│  - metadata (plan_id, version, plan_generation_strategy=   │
│    TEMPLATE_BASED, deterministic=True, execution_mode=MANUAL│
│  - playbook_matching (matched_playbook, playbook_version,   │
│    playbook_confidence)                                     │
│  - immediate_actions  (0 - 15 min mitigation)               │
│  - short_term_actions (15 - 60 min stabilization)           │
│  - long_term_actions  (> 60 min permanent resolution)       │
│  - rollback_strategy & structured_validation_criteria       │
│  - overall_plan_confidence (derived deterministically)      │
│  - future extensibility placeholders (initially None)       │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. Data Contracts & Schemas

### 3.1 Enumerations

#### `ActionType`
Deterministic action classification enum:
- `CONTAINMENT`: Immediate blast radius containment.
- `RECOVERY`: System or component recovery step.
- `SCALING`: Resource limit expansion or horizontal scaling recommendation.
- `ROLLBACK`: Deployment or configuration rollback recommendation.
- `CONFIGURATION`: Feature flag or configuration tuning recommendation.
- `OBSERVABILITY`: Logging, tracing, or heap dump collection recommendation.
- `VALIDATION`: Post-mitigation telemetry verification.
- `COMMUNICATION`: Stakeholder or status page notification step.
- `PREVENTION`: Long-term preventative architecture recommendation.

#### `ActionTimeHorizon`
- `IMMEDIATE`: Rapid containment actions (0–15 mins).
- `SHORT_TERM`: System stabilization and capacity expansion (15–60 mins).
- `LONG_TERM`: Root cause fixes and post-mortem resolution (> 60 mins).

#### `ActionRiskLevel`
- `LOW`: Zero-downtime, read-only, or non-destructive action.
- `MEDIUM`: Controlled operational state change.
- `HIGH`: Impactful change requiring verification.
- `CRITICAL`: High-risk state mutation requiring explicit executive authorization.

#### `ApprovalLevel`
- `NONE`: Pre-approved policy action.
- `TEAM_LEAD`: Team lead sign-off required.
- `SRE_MANAGER`: SRE manager approval required.
- `DIRECTOR`: Director-level approval required.
- `EXECUTIVE`: Executive sign-off required for high-risk changes.

#### `ExecutionMode`
- `MANUAL`: Human-in-the-loop manual execution (Default).
- `SEMI_AUTOMATED`: Pre-approved automated script with human confirmation gate.
- `AUTOMATED`: Automated execution (Reserved for future engine).

#### `RemediationStatus`
- `READY`: Remediation plan assembled successfully.
- `TEMPLATE_FALLBACK`: Plan generated using baseline category template.
- `VALIDATION_FAILED`: Plan failed safety validation rules.
- `FAILED`: Pipeline error during planning.

---

### 3.2 Sub-Models & DTO Schemas

#### `StructuredVerificationCriteria`
```python
class StructuredVerificationCriteria(BaseModel):
    metric: str                               # e.g., "latency_p95_ms", "error_rate_pct", "health_score"
    comparison: str                           # "<", ">", "==", "<=", ">="
    expected_value: float
    observation_window_minutes: float = 5.0
    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `StructuredRollbackValidation`
```python
class StructuredRollbackValidation(BaseModel):
    validation_id: str
    target_metric: str                         # e.g., "health_score"
    operator: str                              # ">", "<"
    threshold_value: float                     # e.g., 85.0
    description: str                           # e.g., "Health Score must exceed 85.0"
    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `RemediationAction`
```python
class RemediationAction(BaseModel):
    action_id: str                             # e.g., "RM-0001", "RM-0002"
    action_type: ActionType
    time_horizon: ActionTimeHorizon
    execution_order: int                       # Sequential step order (1, 2, 3...)
    priority_rank: int                         # Criticality rank (1 = Highest)
    title: str
    description: str
    target_component: str
    fault_category: FaultCategory
    risk_level: ActionRiskLevel
    approval_level: ApprovalLevel
    estimated_duration_minutes: float
    required_teams: List[str]
    dependencies: List[str]                    # Action IDs that must complete first
    rollback_procedure: str
    safety_preconditions: List[str]
    verification_criteria: StructuredVerificationCriteria
    expected_health_gain: float                # Expected health score delta (+0.0 to +100.0)
    expected_service_improvement: str          # Quantified human-readable benefit statement

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `RollbackStrategy`
```python
class RollbackStrategy(BaseModel):
    strategy_name: str
    trigger_conditions: List[str]
    rollback_steps: List[str]
    validation_criteria: List[StructuredRollbackValidation]
    estimated_rollback_duration_minutes: float
    data_safety_impact: str

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

#### `PlanRiskAssessment`
```python
class PlanRiskAssessment(BaseModel):
    overall_plan_risk: ActionRiskLevel
    highest_risk_action_id: str
    blast_radius_risk_score: float = Field(ge=0.0, le=100.0)
    requires_maintenance_window: bool
    risk_mitigation_notes: str

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

---

### 3.3 Root Canonical Output DTO: `RemediationPlan`

```python
class RemediationPlan(BaseModel):
    # --- Plan Metadata ---
    plan_id: UUID
    reasoning_id: UUID
    incident_id: UUID
    service_id: UUID
    context_hash: str
    plan_version: str = "1.0.0"
    planner_version: str = "5.3.0"
    generated_at: datetime
    execution_mode: ExecutionMode = ExecutionMode.MANUAL
    plan_status: RemediationStatus = RemediationStatus.READY

    # --- Architectural Enhancement 1: Deterministic Plan Metadata ---
    plan_generation_strategy: Literal["TEMPLATE_BASED"] = "TEMPLATE_BASED"
    deterministic: bool = True

    # --- Architectural Enhancement 2: Playbook Matching Metadata ---
    matched_playbook: str                      # e.g., "LATENCY_SPIKE"
    playbook_version: str = "1.2.0"            # e.g., "1.2.0"
    playbook_confidence: float = Field(ge=0.0, le=100.0) # e.g., 98.7

    primary_fault_category: FaultCategory
    target_service_name: str

    # --- Categorized Action Collections ---
    immediate_actions: List[RemediationAction]      # Priority 1: 0-15 mins
    short_term_actions: List[RemediationAction]     # Priority 2: 15-60 mins
    long_term_actions: List[RemediationAction]      # Priority 3: > 60 mins

    # --- Strategy & Risk ---
    rollback_strategy: RollbackStrategy
    risk_assessment: PlanRiskAssessment

    # --- Plan Metrics & Summaries ---
    total_actions: int
    immediate_actions_count: int
    short_term_actions_count: int
    long_term_actions_count: int
    estimated_total_duration_minutes: float
    highest_priority: int                           # 1 = Highest priority action rank
    highest_risk: ActionRiskLevel

    overall_plan_confidence: float = Field(ge=0.0, le=100.0)
    planning_duration_ms: float
    planned_at: datetime

    # --- Reserved Future Extensibility Placeholders (Initially None) ---
    execution_history: Optional[List[Dict[str, Any]]] = None
    approvals: Optional[List[Dict[str, Any]]] = None
    execution_results: Optional[Dict[str, Any]] = None
    automation_metadata: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(frozen=True, from_attributes=True)
```

---

## 4. Overall Plan Confidence & Playbook Matching Derivation

The `overall_plan_confidence` score ($[0.0, 100.0]$) is computed deterministically from four weighted inputs:

$$\text{overall\_plan\_confidence} = 0.35 \times C_{\text{reasoning}} + 0.25 \times C_{\text{completeness}} + 0.25 \times C_{\text{groundedness}} + 0.15 \times C_{\text{playbook}}$$

Where:
1. $C_{\text{reasoning}}$ = Reasoning Engine confidence score from Sprint 5.2 ($[0.0, 100.0]$).
2. $C_{\text{completeness}}$ = DecisionContext completeness score from Sprint 5.1 ($[0.0, 100.0]$).
3. $C_{\text{groundedness}}$ = Groundedness score from Sprint 5.2 Hallucination Assessment ($[0.0, 100.0]$).
4. $C_{\text{playbook}}$ = `playbook_confidence` ($98.7$ for exact fault category match, $75.0$ for fallback template).

---

## 5. Playbook Template Catalog & Matching Metadata

The Remediation Planner maintains a deterministic library of category-specific playbook templates:

| Incident Fault Category | Matched Playbook Key | Playbook Version | Playbook Confidence | Default Risk Level |
| :--- | :--- | :--- | :--- | :--- |
| **`LATENCY_SPIKE`** | `LATENCY_SPIKE` | `1.2.0` | `98.7` | **`MEDIUM`** |
| **`ERROR_RATE_EXPLOSION`** | `ERROR_RATE_EXPLOSION` | `1.2.0` | `98.5` | **`HIGH`** |
| **`DEPENDENCY_FAILURE`** | `DEPENDENCY_FAILURE` | `1.1.0` | `96.0` | **`MEDIUM`** |
| **`RESOURCE_EXHAUSTION`** | `RESOURCE_EXHAUSTION` | `1.2.0` | `97.8` | **`HIGH`** |
| **`CONFIGURATION_DRIFT`** | `CONFIGURATION_DRIFT` | `1.0.0` | `99.0` | **`LOW`** |
| **`CAPACITY_SATURATION`** | `CAPACITY_SATURATION` | `1.1.0` | `96.5` | **`MEDIUM`** |
| **`UNKNOWN`** | `GENERAL_DIAGNOSTIC_FALLBACK` | `1.0.0` | `75.0` | **`LOW`** |

---

## 6. Prioritization & Time-Horizon Classification Algorithm

1. **Category Matching**: Match `ReasoningResult.primary_root_cause.fault_category` against the Playbook Catalog. Populate `matched_playbook`, `playbook_version`, and `playbook_confidence`.
2. **Action ID Generation**: Assign sequential identifiers `RM-0001`, `RM-0002`, etc., setting `execution_order` and `priority_rank`.
3. **Time-Horizon Bucketing**:
   - **Immediate ($0 - 15$ mins)**: Focus strictly on stopping customer-facing downtime and reducing blast radius.
   - **Short-Term ($15 - 60$ mins)**: Focus on stabilizing node health and expanding capacity.
   - **Long-Term ($> 60$ mins)**: Focus on permanent code fixes, architectural improvements, and post-mortem actions.
4. **Approval Level Assignment**:
   - High blast radius score ($> 75.0$) or `HIGH`/`CRITICAL` action risk assigns `SRE_MANAGER`, `DIRECTOR`, or `EXECUTIVE`.

---

## 7. Extended Verification Endpoint (`POST /api/v1/ai/remediation/verify`)

Registered in Swagger OpenAPI under tags `["AI Decision Engine", "Remediation Planner"]`:

### Request Payload: `RemediationVerifyRequest`
```python
class RemediationVerifyRequest(BaseModel):
    service_id: UUID
    fault_category: Optional[FaultCategory] = FaultCategory.LATENCY_SPIKE
    latency_ms: Optional[float] = 950.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True
```

### Response Payload: `RemediationVerifyResponse`
```python
class RemediationVerifyResponse(BaseModel):
    success: bool = True
    plan_created: bool = True
    planning_duration_ms: float
    plan_size_bytes: int
    overall_plan_confidence: float
    highest_priority_action: str             # e.g., "RM-0001: Rate Limit Ingress Traffic"
    total_actions: int
    execution_mode: ExecutionMode            # MANUAL
    planner_version: str = "5.3.0"

    # --- Architectural Enhancements 1 & 2 Verification Extensions ---
    plan_generation_strategy: Literal["TEMPLATE_BASED"] = "TEMPLATE_BASED"
    deterministic: bool = True
    matched_playbook: str                    # e.g., "LATENCY_SPIKE"
    playbook_version: str                    # e.g., "1.2.0"
    playbook_confidence: float               # e.g., 98.7

    remediation_plan: Optional[RemediationPlan] = None
```

---

## 8. Summary of Non-Execution Safeguards

> [!IMPORTANT]
> The Remediation Planner contains **NO executable code blocks, shell runners, subprocess calls, API clients, or remote deployment hooks**. All actions are expressed as structured metadata strings (`title`, `description`, `rollback_procedure`, `safety_preconditions`, `verification_criteria`). Automated or manual execution of these steps is strictly delegated to future downstream systems outside of Sprint 5.3.
