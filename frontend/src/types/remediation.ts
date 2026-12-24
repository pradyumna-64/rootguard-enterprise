import type { BaseEntity } from "./common";

// ---------------------------------------------------------------------------
// Sprint F5.5 — Autonomous Remediation & Mitigation Execution Engine DTOs
// ---------------------------------------------------------------------------

export type RemediationActionType =
  | "CONTAINMENT"
  | "RECOVERY"
  | "SCALING"
  | "ROLLBACK"
  | "CONFIGURATION"
  | "OBSERVABILITY"
  | "VALIDATION"
  | "COMMUNICATION";

export type RemediationActionStatus =
  | "RECOMMENDED"
  | "PENDING_APPROVAL"
  | "APPROVED"
  | "EXECUTION_SIMULATED"
  | "VALIDATING"
  | "COMPLETED"
  | "FAILED"
  | "ROLLBACK_REQUIRED";

export type RemediationPlanStatus =
  | "DRAFT"
  | "READY_FOR_APPROVAL"
  | "PENDING"
  | "EXECUTION_SIMULATED"
  | "VERIFYING"
  | "COMPLETED"
  | "FAILED"
  | "ROLLBACK_REQUIRED";

export type BackendExecutionStatus =
  | "PENDING"
  | "QUEUED"
  | "EXECUTING"
  | "VERIFYING"
  | "SUCCESS"
  | "FAILED"
  | "FAILED_ROLLBACK"
  | "NONE"
  | "APPROVED"
  | "REJECTED"
  | string;

export type RemediationRiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface RemediationActionItem {
  id: string;
  stepNumber: number;
  title: string;
  actionType: RemediationActionType;
  phase: "immediate" | "short_term" | "long_term";
  targetService: string;
  commandSnippet: string;
  estimatedDurationMinutes: number;
  riskLevel: RemediationRiskLevel;
  requiredApprovalRole: "SRE_LEAD" | "INCIDENT_COMMANDER" | "AUTOMATED";
  status: RemediationActionStatus;
  description: string;
}

export interface PlaybookMatching {
  playbookId: string;
  playbookName: string;
  version: string;
  matchConfidence: number; // 0–100%
  matchedCategory: string;
  rationale: string;
  safetyGuardrails: string[];
}

export interface RollbackStrategy {
  rollbackTitle: string;
  triggerConditions: string[];
  executionSteps: string[];
  estimatedRollbackMinutes: number;
}

export interface ValidationCriterion {
  id: string;
  metricOrLogQuery: string;
  targetThreshold: string;
  currentStatus: "PENDING" | "PASSED" | "FAILED" | "UNVERIFIED";
}

export interface RemediationPlan extends BaseEntity {
  id: string;
  rcaSessionId: string;
  incidentId: string;
  serviceName: string;
  title: string;
  overallPlanRiskScore: number; // 0–100 (lower score = safer)
  overallRiskLevel: RemediationRiskLevel;
  matchedPlaybook: PlaybookMatching;
  actions: RemediationActionItem[];
  rollbackStrategy: RollbackStrategy;
  validationCriteria: ValidationCriterion[];
  status: RemediationPlanStatus;
  executionRecordId?: string;
  executionStatus?: BackendExecutionStatus;
  governanceStatus?: string;
  governanceRequestId?: string;
  healthScorePost?: number;
  healthVerificationStatus?: string;
  incidentStatus?: string;
  retryCount?: number;
  maxRetries?: number;
  lastError?: string;
  startedAt?: string;
  completedAt?: string;
  verificationStartedAt?: string;
  verificationDeadlineAt?: string;
}
