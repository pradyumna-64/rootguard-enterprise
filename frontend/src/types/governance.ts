import type { BaseEntity } from "./common";

export type PolicyCategory =
  | "SAFETY"
  | "SECURITY"
  | "BLAST_RADIUS"
  | "SLA_PROTECTION"
  | "COMPLIANCE";

export type GuardrailSeverity = "INFO" | "WARNING" | "CRITICAL_BLOCK";

export type SignOffLevel =
  | "AUTOMATED"
  | "TEAM_LEAD"
  | "SENIOR_SRE"
  | "SRE_LEAD"
  | "SRE_MANAGER"
  | "DIRECTOR"
  | "EXECUTIVE"
  | "SECOPS_LEAD"
  | "DUAL_PERSON"
  | "VP_SIGN_OFF"
  | "UNKNOWN";

export interface PolicyGuardrail extends BaseEntity {
  id: string; // e.g., "POL-GUARD-001"
  name: string;
  category: PolicyCategory;
  description: string;
  ruleExpression: string; // e.g., "blast_radius <= 15% AND service != 'user-db-cluster'"
  severity: GuardrailSeverity;
  requiredSignOff: SignOffLevel;
  affectedEnvironment: "production" | "staging" | "all";
  blastRadiusThresholdPercent: number;
  slaTargetConstraintMs: number;
  evaluationStatus: "PASSED" | "VIOLATED" | "DRY_RUN";
  evaluationResultSummary: string;
  isActive: boolean;
}

export type ApprovalStatus = "PENDING" | "APPROVED" | "REJECTED";

export interface ApprovalRequest extends BaseEntity {
  id: string; // e.g., "REQ-APP-9041"
  incidentId: string; // Lineage to F5.2
  serviceName: string; // Lineage to F5.3
  rcaSessionId: string; // Lineage to F5.4
  remediationPlanId: string; // Lineage to F5.5
  actionId: string;
  actionTitle: string;
  riskLevel: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  requiredRole: SignOffLevel;
  requestedBy: string;
  requestedAt: string;
  reviewedBy?: string;
  reviewedAt?: string;
  reviewDecision?: ApprovalStatus;
  rejectionReason?: string;
  approvalJustification?: string;
  status: ApprovalStatus;
  policyViolations: string[];
}

export type AuditEventType =
  | "POLICY_EVALUATED"
  | "APPROVAL_REQUESTED"
  | "APPROVAL_GRANTED"
  | "APPROVAL_REJECTED"
  | "GUARDRAIL_TRIGGERED"
  | "SIMULATED_EXECUTION"
  | "EMERGENCY_BRAKE_ACTIVATED";

export interface AuditEvent extends BaseEntity {
  id: string; // e.g., "AUD-LOG-10024"
  timestamp: string;
  eventType: AuditEventType;
  actor: string;
  incidentId: string;
  remediationPlanId: string;
  policyId?: string;
  action: string;
  outcome: "SUCCESS" | "BLOCKED" | "REJECTED" | "SIMULATED";
  simulatedIntegrityHash: string; // Explicitly labeled simulated SHA-256 HMAC representation
  summary: string;
}
