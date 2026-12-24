import type {
  RemediationPlan,
  RemediationPlanStatus,
  RemediationActionItem,
  RemediationActionType,
  RemediationActionStatus,
  RemediationRiskLevel,
  ValidationCriterion,
} from "@/types/remediation";
import type { UserProfile } from "@/lib/api-client";

export interface BackendRemediationPlanDTO {
  plan_id?: string;
  incident_id?: string;
  rca_session_id?: string;
  service_name?: string;
  execution_mode?: string;
  overall_plan_confidence?: number;
  matched_playbook?: {
    playbook_id: string;
    title: string;
    category: string;
  };
  immediate_actions?: Array<{
    action_id: string;
    title: string;
    description: string;
    risk_level: string;
    approval_level: string;
    automated: boolean;
  }>;
  short_term_actions?: Array<{
    action_id: string;
    title: string;
    description: string;
    risk_level: string;
  }>;
  rollback_procedures?: Array<{
    step_number: number;
    title: string;
    command_summary: string;
  }>;
}

export interface BackendExecutionStateDTO {
  execution_id?: string | null;
  incident_id: string;
  remediation_plan_id?: string | null;
  governance_request_id?: string | null;
  status: string; // "SUCCESS", "EXECUTING", "VERIFYING", "PENDING", "QUEUED", "FAILED", "FAILED_ROLLBACK", "NONE", etc.
  current_step: number;
  total_steps: number;
  step_details?: any[] | null;
  health_verification_status?: string | null; // "PASSED", "FAILED", "PENDING", "UNVERIFIED"
  health_score_post?: number | null;
  incident_status?: string | null;
  p99_latency_ms?: number | null;
  error_rate?: number | null;
  governance_status?: string | null;
  reviewer?: string | null;
  completed_at?: string | null;
  retry_count?: number | null;
  max_retries?: number | null;
  last_error?: string | null;
  started_at?: string | null;
  verification_started_at?: string | null;
  verification_deadline_at?: string | null;
}

export interface BackendExecutionRecordDTO {
  id: string;
  organization_id: string;
  incident_id: string;
  remediation_plan_id: string;
  governance_request_id: string;
  status: string;
  current_step: number;
  total_steps: number;
  step_details?: any[] | null;
  execution_logs?: string | null;
  health_verification_status?: string | null;
  health_score_post?: number | null;
  verification_started_at?: string | null;
  verification_deadline_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  last_heartbeat?: string | null;
  last_error?: string | null;
  retry_count: number;
  max_retries: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface RetryEligibilityResult {
  eligible: boolean;
  reason?: string;
}

const ADMIN_ROLE_CODES = new Set(["org_admin", "owner", "admin"]);
const RETRY_PERMISSION_CODES = new Set([
  "remediation:execute",
  "remediation.execute",
  "remediation:retry",
  "remediation.retry",
  "remediation:write",
  "remediation.write",
]);

/** Mirror backend RequirePermission('remediation:execute') + has_demo_viewer_restriction for UI gating only. */
export function hasDemoViewerMembership(user: UserProfile | null | undefined): boolean {
  if (!user) return false;
  if (Array.isArray(user.memberships) && user.memberships.length > 0) {
    return user.memberships.some(
      (m) => (m.role?.code || "").trim().toLowerCase() === "demo_viewer"
    );
  }
  return (user.role || "").trim().toLowerCase() === "demo_viewer";
}

export function getRetryEligibility(params: {
  user: UserProfile | null | undefined;
  activeOrgId?: string | null;
  plan: RemediationPlan | null | undefined;
  governanceSignOffLevel?: string | null;
}): RetryEligibilityResult {
  const { user, activeOrgId, plan, governanceSignOffLevel } = params;

  if (!user) {
    return { eligible: false, reason: "Sign in to retry remediation executions." };
  }

  // Matches backend deps.py: has_demo_viewer_restriction() executes before is_superuser shortcut.
  if (hasDemoViewerMembership(user)) {
    return { eligible: false, reason: "Demo viewer accounts are strictly read-only." };
  }

  if (user.is_superuser !== true) {
    if (!activeOrgId) {
      return { eligible: false, reason: "Active organization context is required for retry." };
    }
    const memberships = Array.isArray(user.memberships) ? user.memberships : [];
    const activeMember = memberships.find((m) => m.organization_id === activeOrgId);
    if (!activeMember || !activeMember.role) {
      return { eligible: false, reason: "Not authorized for the active organization." };
    }
    if (
      activeMember.role.organization_id != null &&
      activeMember.role.organization_id !== activeOrgId
    ) {
      return { eligible: false, reason: "Role is not valid for the active organization." };
    }
    const roleCode = (activeMember.role.code || "").trim().toLowerCase();
    const isOrgAdmin = ADMIN_ROLE_CODES.has(roleCode);
    const hasRetryPerm = (activeMember.role.permissions || []).some((p) =>
      RETRY_PERMISSION_CODES.has((p.code || "").trim().toLowerCase())
    );
    if (!isOrgAdmin && !hasRetryPerm) {
      return {
        eligible: false,
        reason: "Missing required 'remediation:execute' permission in active organization.",
      };
    }
  }

  if (!plan || !plan.executionRecordId) {
    return { eligible: false, reason: "No backend execution record exists to retry." };
  }

  const execStatus = (plan.executionStatus || "").trim().toUpperCase();
  if (execStatus !== "FAILED" && execStatus !== "FAILED_ROLLBACK") {
    if (execStatus === "SUCCESS") {
      return { eligible: false, reason: "Execution already completed successfully." };
    }
    if (execStatus === "PENDING" || execStatus === "QUEUED" || execStatus === "EXECUTING" || execStatus === "VERIFYING") {
      return { eligible: false, reason: `Execution is currently active (${execStatus}).` };
    }
    return { eligible: false, reason: "Only FAILED or FAILED_ROLLBACK executions can be retried." };
  }

  const retryCount = plan.retryCount ?? 0;
  const maxRetries = plan.maxRetries ?? 3;
  if (retryCount >= maxRetries) {
    return {
      eligible: false,
      reason: `Maximum retry attempts (${retryCount}/${maxRetries}) exhausted.`,
    };
  }

  if ((governanceSignOffLevel || "").trim().toUpperCase() === "DUAL_PERSON") {
    return {
      eligible: false,
      reason: "DUAL_PERSON governance sign-off retries are currently blocked.",
    };
  }

  if (!plan.governanceRequestId || !plan.governanceRequestId.trim()) {
    return {
      eligible: false,
      reason: "Missing associated governance approval request.",
    };
  }

  const govStatus = (plan.governanceStatus || "").trim().toUpperCase();
  if (!govStatus) {
    return {
      eligible: false,
      reason: "Governance approval status is missing; APPROVED status is required before retrying.",
    };
  }
  if (govStatus === "REJECTED") {
    return {
      eligible: false,
      reason: "Associated governance request was REJECTED; retry is not permitted.",
    };
  }
  if (govStatus !== "APPROVED") {
    return {
      eligible: false,
      reason: `Associated governance approval request must be APPROVED (current: ${govStatus}).`,
    };
  }

  return { eligible: true };
}

function mapPlanStatusFromExecutionState(executionState?: BackendExecutionStateDTO | null): {
  planStatus: RemediationPlanStatus;
  canonicalExecStatus: string | undefined;
  isExecutionSuccess: boolean;
  isExecuting: boolean;
  isActiveExecution: boolean;
} {
  const rawExecStatus = (executionState?.status || "").trim().toUpperCase();
  const hasExecution = Boolean(executionState?.execution_id);

  if (rawExecStatus === "SUCCESS") {
    return {
      planStatus: "COMPLETED",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: true,
      isExecuting: false,
      isActiveExecution: false,
    };
  }
  if (rawExecStatus === "FAILED_ROLLBACK") {
    return {
      planStatus: "ROLLBACK_REQUIRED",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: false,
      isExecuting: false,
      isActiveExecution: false,
    };
  }
  if (rawExecStatus === "FAILED") {
    return {
      planStatus: "FAILED",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: false,
      isExecuting: false,
      isActiveExecution: false,
    };
  }
  if (rawExecStatus === "VERIFYING") {
    return {
      planStatus: "VERIFYING",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: false,
      isExecuting: true,
      isActiveExecution: true,
    };
  }
  if (rawExecStatus === "EXECUTING") {
    return {
      planStatus: "EXECUTION_SIMULATED",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: false,
      isExecuting: true,
      isActiveExecution: true,
    };
  }
  if ((rawExecStatus === "PENDING" || rawExecStatus === "QUEUED") && hasExecution) {
    return {
      planStatus: "PENDING",
      canonicalExecStatus: rawExecStatus,
      isExecutionSuccess: false,
      isExecuting: false,
      isActiveExecution: true,
    };
  }
  if (rawExecStatus === "NONE" || rawExecStatus === "PENDING" || rawExecStatus === "APPROVED" || rawExecStatus === "REJECTED" || !rawExecStatus) {
    return {
      planStatus: "READY_FOR_APPROVAL",
      canonicalExecStatus: rawExecStatus || undefined,
      isExecutionSuccess: false,
      isExecuting: false,
      isActiveExecution: false,
    };
  }

  // Unknown backend status fallback: never report success or active execution.
  return {
    planStatus: "DRAFT",
    canonicalExecStatus: rawExecStatus,
    isExecutionSuccess: false,
    isExecuting: false,
    isActiveExecution: false,
  };
}

function deriveCriterionStatus(
  executionState: BackendExecutionStateDTO | null | undefined,
  isExecutionSuccess: boolean,
  isActiveExecution: boolean
): ValidationCriterion["currentStatus"] {
  // Active PENDING/QUEUED/EXECUTING/VERIFYING executions must not be overridden by stale verification fields.
  if (isActiveExecution) {
    return "PENDING";
  }
  const verStatus = (executionState?.health_verification_status || "").trim().toUpperCase();
  if (isExecutionSuccess || verStatus === "PASSED") {
    return "PASSED";
  }
  if (verStatus === "UNVERIFIED") {
    return "UNVERIFIED";
  }
  if (verStatus === "FAILED" || (executionState?.status || "").trim().toUpperCase() === "FAILED_ROLLBACK") {
    return "FAILED";
  }
  return "PENDING";
}

function deriveExecutionActionStatus(params: {
  planStatus: RemediationPlanStatus;
  isExecutionSuccess: boolean;
  isExecuting: boolean;
  isActiveExecution: boolean;
  isApproved: boolean;
}): RemediationActionStatus {
  const { planStatus, isExecutionSuccess, isExecuting, isActiveExecution, isApproved } = params;
  if (isExecutionSuccess) {
    return "COMPLETED";
  }
  if (planStatus === "ROLLBACK_REQUIRED") {
    return "ROLLBACK_REQUIRED";
  }
  if (planStatus === "FAILED") {
    return "FAILED";
  }
  if (isExecuting || isActiveExecution) {
    return "EXECUTION_SIMULATED";
  }
  if (isApproved) {
    return "APPROVED";
  }
  return "PENDING_APPROVAL";
}

export function applyExecutionRecordToPlan(
  plan: RemediationPlan,
  record: BackendExecutionRecordDTO
): RemediationPlan {
  const nextState: BackendExecutionStateDTO = {
    execution_id: record.id,
    incident_id: record.incident_id,
    remediation_plan_id: record.remediation_plan_id,
    governance_request_id: record.governance_request_id,
    status: record.status,
    current_step: record.current_step,
    total_steps: record.total_steps,
    step_details: record.step_details,
    health_verification_status: record.health_verification_status,
    health_score_post: record.health_score_post,
    governance_status: plan.governanceStatus,
    completed_at: record.completed_at,
    retry_count: record.retry_count,
    max_retries: record.max_retries,
    last_error: record.last_error,
    started_at: record.started_at,
    verification_started_at: record.verification_started_at,
    verification_deadline_at: record.verification_deadline_at,
  };
  const { planStatus, canonicalExecStatus, isExecutionSuccess, isExecuting, isActiveExecution } =
    mapPlanStatusFromExecutionState(nextState);
  const nextVerStatus = deriveCriterionStatus(nextState, isExecutionSuccess, isActiveExecution);
  const hasHealthScore = record.health_score_post !== undefined && record.health_score_post !== null;
  const isApproved =
    plan.governanceStatus === "APPROVED" || isExecutionSuccess || isExecuting || isActiveExecution;
  const nextActionStatus = deriveExecutionActionStatus({
    planStatus,
    isExecutionSuccess,
    isExecuting,
    isActiveExecution,
    isApproved,
  });

  const updatedActions: RemediationActionItem[] = plan.actions.map((act) => ({
    ...act,
    status: nextActionStatus,
  }));

  const updatedCriteria: ValidationCriterion[] = plan.validationCriteria.map((c) => ({
    ...c,
    currentStatus: nextVerStatus,
  }));

  return {
    ...plan,
    status: planStatus,
    actions: updatedActions,
    validationCriteria: updatedCriteria,
    executionRecordId: record.id,
    executionStatus: canonicalExecStatus,
    governanceRequestId: record.governance_request_id,
    retryCount: record.retry_count,
    maxRetries: record.max_retries,
    lastError: record.last_error ?? undefined,
    startedAt: record.started_at ?? undefined,
    completedAt: record.completed_at ?? undefined,
    verificationStartedAt: record.verification_started_at ?? undefined,
    verificationDeadlineAt: record.verification_deadline_at ?? undefined,
    healthVerificationStatus: isActiveExecution
      ? canonicalExecStatus === "VERIFYING"
        ? "PENDING"
        : undefined
      : record.health_verification_status || undefined,
    healthScorePost: isActiveExecution
      ? undefined
      : hasHealthScore
      ? (record.health_score_post as number)
      : undefined,
    updatedAt: record.updated_at || new Date().toISOString(),
  };
}

export function mapBackendRemediationToFrontend(
  raw: BackendRemediationPlanDTO & { matched_playbook?: { playbook_id: string; title: string; category: string; rationale?: string } },
  incidentId: string = "INC-9041",
  serviceName: string = "",
  executionState?: BackendExecutionStateDTO | null
): RemediationPlan {
  const planId = raw.plan_id || `rem-plan-${incidentId.replace("INC-", "")}`;
  const rcaSessionId = raw.rca_session_id || `rca-session-${incidentId.replace("INC-", "")}`;
  const svcName = raw.service_name || serviceName || (incidentId === "INC-9041" ? "payment-gateway" : "my-checkout-service");

  // Determine runtime execution status faithfully from canonical backend status
  const {
    planStatus: computedPlanStatus,
    canonicalExecStatus,
    isExecutionSuccess,
    isExecuting,
    isActiveExecution,
  } = mapPlanStatusFromExecutionState(executionState);
  const isApproved =
    executionState?.governance_status === "APPROVED" || isExecutionSuccess || isExecuting || isActiveExecution;

  const immediateActions: RemediationActionItem[] = (raw.immediate_actions || []).map((act, idx) => {
    let actStatus: RemediationActionStatus = "PENDING_APPROVAL";
    if (isExecutionSuccess) {
      actStatus = "COMPLETED";
    } else if (isExecuting) {
      actStatus = "EXECUTION_SIMULATED";
    } else if (computedPlanStatus === "ROLLBACK_REQUIRED") {
      actStatus = "ROLLBACK_REQUIRED";
    } else if (isApproved || act.automated) {
      actStatus = "APPROVED";
    }

    return {
      id: act.action_id || `act-0${idx + 1}`,
      stepNumber: idx + 1,
      title: act.title,
      actionType: "CONTAINMENT" as RemediationActionType,
      phase: "immediate" as const,
      targetService: svcName,
      commandSnippet: act.description?.includes("Rate") || act.title?.includes("Rate")
        ? `kubectl apply -f rate-limit-policy-${svcName}.yaml`
        : act.description?.includes("Cache") || act.title?.includes("Cache")
        ? `curl -X POST https://api.cdn.provider.com/v1/purge -d '{"service": "${svcName}"}'`
        : `kubectl scale deployment/${svcName} --replicas=12 -n production`,
      estimatedDurationMinutes: 1.0,
      riskLevel: (act.risk_level?.toUpperCase().replace("ACTIONRISKLEVEL.", "") || "MEDIUM") as RemediationRiskLevel,
      requiredApprovalRole: act.automated ? "AUTOMATED" : "SRE_LEAD",
      status: actStatus,
      description: act.description,
    };
  });

  const defaultActionStatus = deriveExecutionActionStatus({
    planStatus: computedPlanStatus,
    isExecutionSuccess,
    isExecuting,
    isActiveExecution,
    isApproved,
  });

  const defaultActions: RemediationActionItem[] = [
    {
      id: `act-${incidentId.replace("INC-", "")}-1`,
      stepNumber: 1,
      title: `Enable Ingress Rate Limiting on ${svcName}`,
      actionType: "CONTAINMENT",
      phase: "immediate",
      targetService: svcName,
      commandSnippet: `kubectl apply -f rate-limit-policy-${svcName}.yaml`,
      estimatedDurationMinutes: 0.5,
      riskLevel: "LOW",
      requiredApprovalRole: "AUTOMATED",
      status: defaultActionStatus,
      description: "Apply ingress rate-limiting policy to manage traffic bursts.",
    },
    {
      id: `act-${incidentId.replace("INC-", "")}-2`,
      stepNumber: 2,
      title: `Flush Edge CDN & Micro-Cache for ${svcName}`,
      actionType: "RECOVERY",
      phase: "immediate",
      targetService: svcName,
      commandSnippet: `curl -X POST https://api.cdn.provider.com/v1/purge -d '{"service": "${svcName}"}'`,
      estimatedDurationMinutes: 0.75,
      riskLevel: "HIGH",
      requiredApprovalRole: "SRE_LEAD",
      status: defaultActionStatus,
      description: "Purge stale edge caches to resolve latency cascade.",
    },
  ];

  const criterionStatus = deriveCriterionStatus(executionState, isExecutionSuccess, isActiveExecution);
  const valP99Status = criterionStatus;
  const valErrStatus = criterionStatus;

  const p99Val = executionState?.p99_latency_ms !== undefined && executionState?.p99_latency_ms !== null
    ? `${executionState.p99_latency_ms.toFixed(1)}ms`
    : "< 250ms Target";

  const errVal = executionState?.error_rate !== undefined && executionState?.error_rate !== null
    ? `${executionState.error_rate.toFixed(1)}%`
    : "< 0.5% Target";

  const validationCriteria: ValidationCriterion[] = [
    {
      id: "val-01",
      metricOrLogQuery: `${svcName} P99 latency (${p99Val})`,
      targetThreshold: "< 250ms",
      currentStatus: valP99Status,
    },
    {
      id: "val-02",
      metricOrLogQuery: `HTTP 5xx Error Rate (${errVal})`,
      targetThreshold: "< 0.5%",
      currentStatus: valErrStatus,
    },
  ];

  const matchedCat = raw.matched_playbook?.category || raw.matched_playbook?.playbook_id || "LATENCY_SPIKE";
  const matchedTitle = raw.matched_playbook?.title || `${svcName} Ingress Rate Limiting & Latency Mitigation Playbook`;
  const matchedRationale = raw.matched_playbook?.rationale || `Matched ${matchedCat} fault pattern grounded in live telemetry evidence for ${svcName}.`;

  return {
    id: planId,
    incidentId,
    rcaSessionId,
    serviceName: svcName,
    title: matchedTitle,
    overallPlanRiskScore: 35,
    overallRiskLevel: "HIGH",
    matchedPlaybook: {
      playbookId: raw.matched_playbook?.playbook_id || matchedCat,
      playbookName: matchedTitle,
      version: "v2.1.0",
      matchConfidence: Math.round((raw.overall_plan_confidence || 0.92) * 100),
      matchedCategory: matchedCat,
      rationale: matchedRationale,
      safetyGuardrails: [
        "POL-GUARD-001: Production Traffic Throttling Limits",
        "POL-GUARD-003: Max SLA Degradation Threshold",
      ],
    },
    actions: immediateActions.length > 0 ? immediateActions : defaultActions,
    rollbackStrategy: {
      rollbackTitle: "Automated Rollback to Pre-Incident Baseline",
      triggerConditions: [
        "Error rate exceeds 2.0% post-execution window",
        "P99 latency > 1500ms for 3 consecutive minutes",
      ],
      executionSteps: (raw.rollback_procedures || []).map((rb) => rb.command_summary).concat([
        `kubectl scale deployment/${svcName} --replicas=8 -n production`,
      ]).slice(0, 2),
      estimatedRollbackMinutes: 1.0,
    },
    validationCriteria,
    status: computedPlanStatus,
    executionRecordId: executionState?.execution_id || undefined,
    executionStatus: canonicalExecStatus,
    governanceStatus: executionState?.governance_status || undefined,
    governanceRequestId: executionState?.governance_request_id || undefined,
    healthScorePost: isActiveExecution
      ? undefined
      : executionState?.health_score_post !== undefined && executionState?.health_score_post !== null
      ? executionState.health_score_post
      : undefined,
    healthVerificationStatus: isActiveExecution
      ? canonicalExecStatus === "VERIFYING"
        ? "PENDING"
        : undefined
      : executionState?.health_verification_status || undefined,
    incidentStatus: executionState?.incident_status || undefined,
    retryCount:
      executionState?.retry_count !== undefined && executionState?.retry_count !== null
        ? executionState.retry_count
        : 0,
    maxRetries:
      executionState?.max_retries !== undefined && executionState?.max_retries !== null
        ? executionState.max_retries
        : 3,
    lastError: executionState?.last_error ?? undefined,
    startedAt: executionState?.started_at ?? undefined,
    completedAt: executionState?.completed_at ?? undefined,
    verificationStartedAt: executionState?.verification_started_at ?? undefined,
    verificationDeadlineAt: executionState?.verification_deadline_at ?? undefined,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
}
