"""Remediation Planner Service (Sprint 5.3 AI Decision Engine).

Core deterministic, template-driven remediation planning subsystem.
Consumes immutable ReasoningResult (Sprint 5.2) and DecisionContext (Sprint 5.1),
matches category-specific playbooks, prioritizes actions across 3 time horizons,
computes overall plan confidence, and outputs an immutable RemediationPlan DTO.

ENFORCED ARCHITECTURAL BOUNDARY: PLANNING ONLY (Zero execution, zero shell/k8s/terraform calls).
"""

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
from uuid import UUID, uuid4

from app.schemas.ai import (
    ActionRiskLevel,
    ActionTimeHorizon,
    ActionType,
    ApprovalLevel,
    DecisionContext,
    ExecutionMode,
    FaultCategory,
    PlanRiskAssessment,
    ReasoningResult,
    RemediationAction,
    RemediationPlan,
    RemediationPlanStatus,
    RollbackStrategy,
    StructuredRollbackValidation,
    StructuredVerificationCriteria,
)

logger = logging.getLogger(__name__)


class RemediationPlannerService:
    """Core Remediation Planning orchestrator (Sprint 5.3).
    
    EXPLICITLY ENFORCES ARCHITECTURAL BOUNDARY:
    - 100% Deterministic & Template-Driven. Zero Generative AI.
    - Zero Infrastructure Execution (No shell, Kubernetes, Terraform, or cloud calls).
    """

    PLANNER_VERSION = "5.3.0"
    PLAN_VERSION = "1.0.0"

    # Deterministic Playbook Catalog Metadata
    PLAYBOOK_CATALOG = {
        FaultCategory.LATENCY_SPIKE: {
            "key": "LATENCY_SPIKE",
            "version": "1.2.0",
            "confidence": 98.7,
            "default_risk": ActionRiskLevel.MEDIUM,
        },
        FaultCategory.ERROR_RATE_EXPLOSION: {
            "key": "ERROR_RATE_EXPLOSION",
            "version": "1.2.0",
            "confidence": 98.5,
            "default_risk": ActionRiskLevel.HIGH,
        },
        FaultCategory.DEPENDENCY_FAILURE: {
            "key": "DEPENDENCY_FAILURE",
            "version": "1.1.0",
            "confidence": 96.0,
            "default_risk": ActionRiskLevel.MEDIUM,
        },
        FaultCategory.RESOURCE_EXHAUSTION: {
            "key": "RESOURCE_EXHAUSTION",
            "version": "1.2.0",
            "confidence": 97.8,
            "default_risk": ActionRiskLevel.HIGH,
        },
        FaultCategory.CONFIGURATION_DRIFT: {
            "key": "CONFIGURATION_DRIFT",
            "version": "1.0.0",
            "confidence": 99.0,
            "default_risk": ActionRiskLevel.LOW,
        },
        FaultCategory.CAPACITY_SATURATION: {
            "key": "CAPACITY_SATURATION",
            "version": "1.1.0",
            "confidence": 96.5,
            "default_risk": ActionRiskLevel.MEDIUM,
        },
        FaultCategory.UNKNOWN: {
            "key": "GENERAL_DIAGNOSTIC_FALLBACK",
            "version": "1.0.0",
            "confidence": 75.0,
            "default_risk": ActionRiskLevel.LOW,
        },
    }

    def determine_approval_level(self, risk_level: ActionRiskLevel, blast_radius_score: float) -> ApprovalLevel:
        """Determines required approval level based on risk and blast radius."""
        if blast_radius_score >= 80.0 or risk_level == ActionRiskLevel.CRITICAL:
            return ApprovalLevel.EXECUTIVE
        elif blast_radius_score >= 60.0 or risk_level == ActionRiskLevel.HIGH:
            return ApprovalLevel.DIRECTOR
        elif risk_level == ActionRiskLevel.MEDIUM:
            return ApprovalLevel.SRE_MANAGER
        elif risk_level == ActionRiskLevel.LOW:
            return ApprovalLevel.TEAM_LEAD
        return ApprovalLevel.NONE

    def build_playbook_actions(
        self,
        fault_category: FaultCategory,
        target_service: str,
        blast_radius_score: float,
    ) -> Tuple[List[RemediationAction], List[RemediationAction], List[RemediationAction]]:
        """Generates deterministic remediation actions for Immediate, Short-Term, and Long-Term horizons."""
        immediate: List[RemediationAction] = []
        short_term: List[RemediationAction] = []
        long_term: List[RemediationAction] = []

        counter = 1

        def make_action(
            a_type: ActionType,
            horizon: ActionTimeHorizon,
            priority: int,
            title: str,
            desc: str,
            risk: ActionRiskLevel,
            dur_mins: float,
            teams: List[str],
            deps: List[str],
            rollback: str,
            preconds: List[str],
            verif_metric: str,
            verif_op: str,
            verif_val: float,
            health_gain: float,
            service_imprv: str,
        ) -> RemediationAction:
            nonlocal counter
            act_id = f"RM-{counter:04d}"
            counter += 1
            appr = self.determine_approval_level(risk, blast_radius_score)

            return RemediationAction(
                action_id=act_id,
                action_type=a_type,
                time_horizon=horizon,
                execution_order=counter - 1,
                priority_rank=priority,
                title=title,
                description=desc,
                target_component=target_service,
                fault_category=fault_category,
                risk_level=risk,
                approval_level=appr,
                estimated_duration_minutes=dur_mins,
                required_teams=teams,
                dependencies=deps,
                rollback_procedure=rollback,
                safety_preconditions=preconds,
                verification_criteria=StructuredVerificationCriteria(
                    metric=verif_metric,
                    comparison=verif_op,
                    expected_value=verif_val,
                    observation_window_minutes=5.0,
                ),
                expected_health_gain=health_gain,
                expected_service_improvement=service_imprv,
            )

        if fault_category == FaultCategory.LATENCY_SPIKE:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.CONTAINMENT, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Enable Ingress Rate Limiting on {target_service}",
                    f"Throttle non-critical HTTP traffic to {target_service} to protect core payment operations.",
                    ActionRiskLevel.LOW, 5.0, ["SRE", "Traffic Eng"], [],
                    "Disable rate limiting policy via API Gateway dashboard.",
                    ["API Gateway healthy", "Metrics stream active"],
                    "latency_current_ms", "<", 500.0, 25.0,
                    f"Reduces P95 latency by ~400ms on {target_service}"
                )
            )
            immediate.append(
                make_action(
                    ActionType.OBSERVABILITY, ActionTimeHorizon.IMMEDIATE, 2,
                    f"Flush Edge CDN & Micro-Cache for {target_service}",
                    "Clear stale cache keys causing upstream cache miss stampedes.",
                    ActionRiskLevel.LOW, 3.0, ["CDN Ops"], [],
                    "Re-enable edge cache TTL", ["Edge POP connection active"],
                    "health_score", ">", 75.0, 15.0,
                    "Improves cache hit ratio to > 90%"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.SCALING, ActionTimeHorizon.SHORT_TERM, 3,
                    f"Scale Out Pod Replicas for {target_service} (+50%)",
                    "Horizontally scale worker deployment count to absorb high incoming load.",
                    ActionRiskLevel.MEDIUM, 15.0, ["Platform Ops"], ["RM-0001"],
                    "Scale replica count back to baseline", ["Cluster node capacity available"],
                    "throughput_rpm", ">", 1200.0, 30.0,
                    "Increases processing throughput by +50%"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 4,
                    f"Optimize Query Execution & Implement Async Queue in {target_service}",
                    "Refactor synchronous database calls into asynchronous background job processing.",
                    ActionRiskLevel.MEDIUM, 120.0, ["Backend Devs"], [],
                    "Revert feature flag for async queue", ["Staging verification pass"],
                    "error_rate_pct", "<", 1.0, 30.0,
                    "Permanently eliminates DB connection saturation"
                )
            )

        elif fault_category == FaultCategory.ERROR_RATE_EXPLOSION:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.ROLLBACK, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Rollback Recent Deployment / Canary on {target_service}",
                    "Revert service deployment to previous known stable image digest.",
                    ActionRiskLevel.HIGH, 10.0, ["Release SRE"], [],
                    "Re-deploy target release tag", ["Container registry accessible"],
                    "error_rate_pct", "<", 1.0, 45.0,
                    "Reduces 5xx error rate from current spike to < 1.0%"
                )
            )
            immediate.append(
                make_action(
                    ActionType.CONTAINMENT, ActionTimeHorizon.IMMEDIATE, 2,
                    f"Trip Circuit Breaker on Failing Endpoint in {target_service}",
                    "Isolate failing downstream RPC endpoints to prevent error propagation.",
                    ActionRiskLevel.MEDIUM, 5.0, ["SRE"], [],
                    "Reset circuit breaker to CLOSED state", ["Mesh control plane active"],
                    "error_rate_pct", "<", 2.0, 20.0,
                    "Prevents cascading failure across upstream dependencies"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.RECOVERY, ActionTimeHorizon.SHORT_TERM, 3,
                    f"Divert Ingress Traffic to Secondary Healthy Region for {target_service}",
                    "Execute DNS failover to standby healthy multi-region cluster.",
                    ActionRiskLevel.HIGH, 25.0, ["Cloud Network Eng"], ["RM-0001"],
                    "Revert DNS routing weights", ["Secondary region health > 90.0"],
                    "health_score", ">", 85.0, 25.0,
                    "Restores global availability to 99.99%"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 4,
                    f"Patch Code Defect & Expand Test Coverage for {target_service}",
                    "Deploy hotfix patching unhandled null pointer exception identified in traces.",
                    ActionRiskLevel.MEDIUM, 180.0, ["Core Eng"], [],
                    "Revert git pull request", ["CI pipeline green"],
                    "health_score", ">", 95.0, 10.0,
                    "Ensures zero recurrence of code defect"
                )
            )

        elif fault_category == FaultCategory.DEPENDENCY_FAILURE:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.CONTAINMENT, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Enable Degraded Mock Fallback Mode for {target_service}",
                    "Bypass failing external third-party API and return cached/mock payload.",
                    ActionRiskLevel.LOW, 5.0, ["Backend Ops"], [],
                    "Disable fallback feature flag", ["Fallback cache warm"],
                    "latency_current_ms", "<", 400.0, 35.0,
                    "Restores core customer flow using degraded fallback"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.CONFIGURATION, ActionTimeHorizon.SHORT_TERM, 2,
                    f"Increase Retry Backoff & Timeout Thresholds in {target_service}",
                    "Tune HTTP client timeouts from 10s to 2s with exponential backoff to reduce thread blocking.",
                    ActionRiskLevel.LOW, 15.0, ["SRE"], ["RM-0001"],
                    "Revert config map setting", ["Config map synced"],
                    "health_score", ">", 80.0, 25.0,
                    "Unblocks worker thread pool congestion"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 3,
                    f"Provision Multi-Vendor Fallback Service for {target_service}",
                    "Integrate secondary cloud vendor service provider for automatic failover.",
                    ActionRiskLevel.MEDIUM, 240.0, ["Architecture Team"], [],
                    "Disable secondary vendor route", ["Secondary vendor contract active"],
                    "health_score", ">", 95.0, 30.0,
                    "Provides 100% redundancy against third-party outages"
                )
            )

        elif fault_category == FaultCategory.RESOURCE_EXHAUSTION:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.RECOVERY, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Graceful Rolling Restart of Degraded Instances for {target_service}",
                    "Perform sequential rolling restart of instances to clear memory leaks & deadlock states.",
                    ActionRiskLevel.MEDIUM, 10.0, ["SRE"], [],
                    "Cancel rolling restart", ["Min availability threshold met"],
                    "health_score", ">", 80.0, 40.0,
                    "Reclaims exhausted JVM heap / RAM memory"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.SCALING, ActionTimeHorizon.SHORT_TERM, 2,
                    f"Increase CPU & Memory Limits for {target_service} (+100%)",
                    "Update resource specifications from 2GB RAM / 1 vCPU to 4GB RAM / 2 vCPU.",
                    ActionRiskLevel.MEDIUM, 20.0, ["Platform Eng"], ["RM-0001"],
                    "Revert resource manifest limits", ["Node pool capacity available"],
                    "health_score", ">", 90.0, 35.0,
                    "Doubles headroom for peak throughput spikes"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 3,
                    f"Profile Memory Leaks & Optimize Garbage Collection in {target_service}",
                    "Analyze heap dumps, fix unclosed file handles, tune GC algorithm (G1GC / ZGC).",
                    ActionRiskLevel.LOW, 180.0, ["Core Devs"], [],
                    "Revert JVM flag changes", ["Load test passed"],
                    "health_score", ">", 98.0, 25.0,
                    "Permanently eliminates memory leak footprint"
                )
            )

        elif fault_category == FaultCategory.CONFIGURATION_DRIFT:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.CONFIGURATION, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Revert Latest ConfigMap / Feature Flag Revision on {target_service}",
                    "Rollback unverified environment configuration change to last known good revision.",
                    ActionRiskLevel.LOW, 5.0, ["SRE"], [],
                    "Re-apply new configuration revision", ["Config repository sync"],
                    "health_score", ">", 90.0, 50.0,
                    "Instantly restores correct operational parameters"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.VALIDATION, ActionTimeHorizon.SHORT_TERM, 2,
                    f"Verify Environment Consistency Across All Nodes for {target_service}",
                    "Audit environment variables, secrets, and feature flags across all running pods.",
                    ActionRiskLevel.LOW, 15.0, ["SecOps"], ["RM-0001"],
                    "Re-run audit daemon", ["Cluster audit agent healthy"],
                    "health_score", ">", 95.0, 20.0,
                    "Ensures zero configuration variance across cluster"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 3,
                    f"Implement GitOps Automated Config Drift Detection for {target_service}",
                    "Deploy automated reconciliation controller to prevent manual out-of-band config changes.",
                    ActionRiskLevel.LOW, 120.0, ["DevOps"], [],
                    "Disable GitOps sync controller", ["ArgoCD/Flux operational"],
                    "health_score", ">", 99.0, 30.0,
                    "Guarantees 100% immutable GitOps compliance"
                )
            )

        elif fault_category == FaultCategory.CAPACITY_SATURATION:
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.CONTAINMENT, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Throttle Low-Priority Background Batch Processing in {target_service}",
                    "Pause background data sync and reporting workers to prioritize customer transactions.",
                    ActionRiskLevel.LOW, 5.0, ["SRE"], [],
                    "Resume background worker queues", ["Job queue connected"],
                    "health_score", ">", 75.0, 30.0,
                    "Frees up 40% CPU capacity for user traffic"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.SCALING, ActionTimeHorizon.SHORT_TERM, 2,
                    f"Expand DB Connection Pool Limits (+100%) for {target_service}",
                    "Increase max database pool connections from 50 to 100 on primary database cluster.",
                    ActionRiskLevel.MEDIUM, 15.0, ["DBA Team"], ["RM-0001"],
                    "Revert DB max connections limit", ["DB server RAM available"],
                    "latency_p95_ms", "<", 450.0, 40.0,
                    "Eliminates database connection waiting queues"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 3,
                    f"Provision Higher Infrastructure Capacity Tier for {target_service}",
                    "Upgrade database instance class and add horizontal read replicas.",
                    ActionRiskLevel.MEDIUM, 150.0, ["Cloud Infrastructure"], [],
                    "Deprovision extra replicas", ["Terraform manifest updated"],
                    "health_score", ">", 98.0, 30.0,
                    "Provides 3x capacity buffer for future sales events"
                )
            )

        else:  # UNKNOWN / General Fallback
            # Immediate (0-15m)
            immediate.append(
                make_action(
                    ActionType.OBSERVABILITY, ActionTimeHorizon.IMMEDIATE, 1,
                    f"Capture Diagnostic Thread Dumps & Heap Snapshots for {target_service}",
                    "Trigger detailed diagnostic logging and heap snapshot collection for root cause investigation.",
                    ActionRiskLevel.LOW, 5.0, ["SRE"], [],
                    "Disable diagnostic log level", ["Storage space available"],
                    "health_score", ">", 50.0, 10.0,
                    "Provides deep diagnostic telemetry for SRE investigation"
                )
            )

            # Short-Term (15-60m)
            short_term.append(
                make_action(
                    ActionType.CONTAINMENT, ActionTimeHorizon.SHORT_TERM, 2,
                    f"Isolate Degraded Instance Node for {target_service}",
                    "Cordon degraded worker node and route traffic to healthy sibling nodes.",
                    ActionRiskLevel.MEDIUM, 20.0, ["Platform SRE"], ["RM-0001"],
                    "Uncordon worker node", ["Node status checked"],
                    "health_score", ">", 70.0, 25.0,
                    "Prevents degraded node from serving bad traffic"
                )
            )

            # Long-Term (>60m)
            long_term.append(
                make_action(
                    ActionType.PREVENTION, ActionTimeHorizon.LONG_TERM, 3,
                    f"Conduct SRE Deep-Dive Post-Mortem Analysis for {target_service}",
                    "Perform timeline reconstruction, identify missing observability metrics, and add alerts.",
                    ActionRiskLevel.LOW, 120.0, ["SRE Team", "Dev Team"], [],
                    "N/A", ["Post-mortem template created"],
                    "health_score", ">", 90.0, 45.0,
                    "Improves system observability and fault prevention"
                )
            )

        return immediate, short_term, long_term

    def calculate_overall_plan_confidence(
        self,
        reasoning_confidence: float,
        context_completeness: float,
        groundedness_score: float,
        playbook_confidence: float,
    ) -> float:
        """Calculates overall plan confidence score using deterministic weighted formula.
        
        Formula:
          35% Reasoning Confidence
        + 25% Context Completeness
        + 25% Groundedness Score
        + 15% Playbook Confidence
        """
        score = (
            (0.35 * reasoning_confidence)
            + (0.25 * context_completeness)
            + (0.25 * groundedness_score)
            + (0.15 * playbook_confidence)
        )
        return round(min(max(score, 0.0), 100.0), 2)

    def generate_remediation_plan(
        self,
        reasoning_result: ReasoningResult,
        decision_context: DecisionContext,
    ) -> RemediationPlan:
        """Main entry point executing deterministic playbook matching, action prioritization, and RemediationPlan assembly."""
        start_time = time.perf_counter()

        fault_cat = reasoning_result.primary_root_cause.fault_category
        target_service = reasoning_result.primary_root_cause.affected_component or decision_context.service_topology.service_name

        # Playbook Selection
        pb_info = self.PLAYBOOK_CATALOG.get(fault_cat, self.PLAYBOOK_CATALOG[FaultCategory.UNKNOWN])
        matched_playbook = pb_info["key"]
        playbook_version = pb_info["version"]
        playbook_confidence = pb_info["confidence"]
        default_risk = pb_info["default_risk"]

        blast_radius_score = decision_context.impact_blast_radius.blast_radius_score

        # Generate Action Collections
        immediate, short_term, long_term = self.build_playbook_actions(
            fault_cat, target_service, blast_radius_score
        )

        all_actions = immediate + short_term + long_term
        tot_actions = len(all_actions)
        imm_count = len(immediate)
        st_count = len(short_term)
        lt_count = len(long_term)

        tot_duration = sum(a.estimated_duration_minutes for a in all_actions)
        highest_priority = min(a.priority_rank for a in all_actions) if all_actions else 1

        # Highest Risk calculation
        risk_map = {
            ActionRiskLevel.LOW: 1,
            ActionRiskLevel.MEDIUM: 2,
            ActionRiskLevel.HIGH: 3,
            ActionRiskLevel.CRITICAL: 4,
        }
        highest_risk_num = max(risk_map[a.risk_level] for a in all_actions) if all_actions else 1
        num_to_risk = {v: k for k, v in risk_map.items()}
        highest_risk = num_to_risk[highest_risk_num]
        highest_risk_action_id = next(a.action_id for a in all_actions if a.risk_level == highest_risk)

        # Rollback Strategy Construction
        rollback_validations = [
            StructuredRollbackValidation(
                validation_id="RB-VAL-001",
                target_metric="health_score",
                operator=">",
                threshold_value=85.0,
                description="Health score must recover above 85.0/100"
            ),
            StructuredRollbackValidation(
                validation_id="RB-VAL-002",
                target_metric="error_rate_pct",
                operator="<",
                threshold_value=1.0,
                description="Error rate must fall below 1.0%"
            ),
            StructuredRollbackValidation(
                validation_id="RB-VAL-003",
                target_metric="latency_p95_ms",
                operator="<",
                threshold_value=decision_context.health_sla.latency_p95_ms or 500.0,
                description="P95 latency must return within SLA threshold"
            ),
        ]

        rollback_strategy = RollbackStrategy(
            strategy_name=f"Automated Rollback Strategy for {matched_playbook}",
            trigger_conditions=[
                "Health score degrades below 50.0 after action execution",
                "Error rate exceeds 10.0% during observation window",
                "Manual abort triggered by Incident Commander",
            ],
            rollback_steps=[
                f"Execute action-specific rollback procedure for targeted action",
                f"Revert network routing weights to last known healthy snapshot",
                f"Notify on-call SRE lead and log audit event",
            ],
            validation_criteria=rollback_validations,
            estimated_rollback_duration_minutes=15.0,
            data_safety_impact="ZERO_DATA_LOSS_GUARANTEED",
        )

        risk_assessment = PlanRiskAssessment(
            overall_plan_risk=highest_risk,
            highest_risk_action_id=highest_risk_action_id,
            blast_radius_risk_score=blast_radius_score,
            requires_maintenance_window=(highest_risk in [ActionRiskLevel.HIGH, ActionRiskLevel.CRITICAL]),
            risk_mitigation_notes=f"Plan prioritized for {target_service} with {imm_count} immediate mitigation actions.",
        )

        # Confidence Calculation
        overall_plan_confidence = self.calculate_overall_plan_confidence(
            reasoning_confidence=reasoning_result.confidence_score,
            context_completeness=decision_context.metadata.completeness_score,
            groundedness_score=reasoning_result.hallucination_assessment.groundedness_score,
            playbook_confidence=playbook_confidence,
        )

        end_time = time.perf_counter()
        planning_duration_ms = round((end_time - start_time) * 1000.0, 3)

        plan = RemediationPlan(
            plan_id=uuid4(),
            reasoning_id=reasoning_result.reasoning_id,
            incident_id=reasoning_result.incident_id,
            service_id=reasoning_result.service_id,
            context_hash=decision_context.metadata.context_hash,
            plan_version=self.PLAN_VERSION,
            planner_version=self.PLANNER_VERSION,
            generated_at=datetime.now(timezone.utc),
            execution_mode=ExecutionMode.MANUAL,
            plan_status=RemediationPlanStatus.READY,
            plan_generation_strategy="TEMPLATE_BASED",
            deterministic=True,
            matched_playbook=matched_playbook,
            playbook_version=playbook_version,
            playbook_confidence=playbook_confidence,
            primary_fault_category=fault_cat,
            target_service_name=target_service,
            immediate_actions=immediate,
            short_term_actions=short_term,
            long_term_actions=long_term,
            rollback_strategy=rollback_strategy,
            risk_assessment=risk_assessment,
            total_actions=tot_actions,
            immediate_actions_count=imm_count,
            short_term_actions_count=st_count,
            long_term_actions_count=lt_count,
            estimated_total_duration_minutes=round(tot_duration, 1),
            highest_priority=highest_priority,
            highest_risk=highest_risk,
            overall_plan_confidence=overall_plan_confidence,
            planning_duration_ms=planning_duration_ms,
            planned_at=datetime.now(timezone.utc),
            # Reserved Future Extensibility Placeholders (Initially None)
            execution_history=None,
            approvals=None,
            execution_results=None,
            automation_metadata=None,
        )

        return plan
