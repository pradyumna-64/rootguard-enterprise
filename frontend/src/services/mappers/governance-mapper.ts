import type {
  ApprovalRequest,
  AuditEvent,
  AuditEventType,
  SignOffLevel,
} from "@/types/governance";

export interface BackendApprovalRequestDTO {
  id: string;
  incident_id?: string;
  service_name?: string;
  remediation_plan_id?: string;
  action_title?: string;
  risk_level?: string;
  sign_off_level?: string;
  status?: string;
  reviewer?: string;
  justification?: string;
  created_at?: string;
}

export interface BackendAuditEventDTO {
  id: string;
  event_type?: string;
  incident_id?: string;
  actor?: string;
  description?: string;
  hmac_signature?: string;
  timestamp?: string;
}

export function normalizeSignOffLevel(raw?: string | null): SignOffLevel {
  if (!raw || typeof raw !== "string") {
    return "UNKNOWN";
  }

  let cleaned = raw.trim().toUpperCase();
  if (!cleaned) {
    return "UNKNOWN";
  }

  // Strip enum prefixes if serialized like "SignOffLevel.TEAM_LEAD" or "ApprovalLevel.TEAM_LEAD"
  const prefixes = [
    "SIGNOFFLEVEL.",
    "APPROVALLEVEL.",
    "SIGN_OFF_LEVEL.",
    "RECOMMENDEDESCALATIONLEVEL.",
  ];
  for (const prefix of prefixes) {
    if (cleaned.startsWith(prefix)) {
      cleaned = cleaned.substring(prefix.length);
      break;
    }
  }

  if (cleaned === "NONE") {
    return "AUTOMATED";
  }

  const validRoles: Set<SignOffLevel> = new Set([
    "AUTOMATED",
    "TEAM_LEAD",
    "SENIOR_SRE",
    "SRE_LEAD",
    "SRE_MANAGER",
    "DIRECTOR",
    "EXECUTIVE",
    "SECOPS_LEAD",
    "DUAL_PERSON",
    "VP_SIGN_OFF",
  ]);

  if (validRoles.has(cleaned as SignOffLevel)) {
    return cleaned as SignOffLevel;
  }

  return "UNKNOWN";
}

export function mapBackendGovernanceToFrontend(
  rawRequests: BackendApprovalRequestDTO[],
  rawEvents: BackendAuditEventDTO[]
): {
  approvalRequests: ApprovalRequest[];
  auditEvents: AuditEvent[];
} {
  const approvalRequests: ApprovalRequest[] = (rawRequests || []).map((req) => {
    const incId = req.incident_id || "";
    const svcName = req.service_name || (incId === "INC-9041" ? "payment-gateway" : "my-checkout-service");

    return {
      id: req.id,
      incidentId: incId,
      serviceName: svcName,
      rcaSessionId: incId ? `rca-session-${incId.replace("INC-", "")}` : "",
      remediationPlanId: req.remediation_plan_id || (incId ? `rem-plan-${incId.replace("INC-", "")}` : ""),
      actionId: `act-${req.id}`,
      actionTitle: req.action_title || "Recycle Stale DB Connection Pool Allocations",
      riskLevel: (req.risk_level?.toUpperCase() || "HIGH") as "CRITICAL" | "HIGH" | "MEDIUM" | "LOW",
      requiredRole: normalizeSignOffLevel(req.sign_off_level),
      requestedBy: "RootGuard Agentic Planner (Autonomous)",
      requestedAt: req.created_at || new Date().toISOString(),
      reviewer: req.reviewer,
      reviewedAt: req.reviewer ? req.created_at : undefined,
      reviewDecision: req.status === "APPROVED" ? "APPROVED" : req.status === "REJECTED" ? "REJECTED" : "PENDING",
      approvalJustification: req.justification,
      status: (req.status?.toUpperCase() || "PENDING") as "APPROVED" | "REJECTED" | "PENDING",
      policyViolations: [`POL-GUARD-003: ${svcName} P99 latency exceeds SLA target.`],
      createdAt: req.created_at || new Date().toISOString(),
      updatedAt: req.created_at || new Date().toISOString(),
    };
  });

  const auditEvents: AuditEvent[] = (rawEvents || []).map((evt) => {
    const incId = evt.incident_id || "";
    return {
      id: evt.id,
      timestamp: evt.timestamp || new Date().toISOString(),
      eventType: (evt.event_type?.toUpperCase() || "POLICY_EVALUATED") as AuditEventType,
      actor: evt.actor || "RootGuard Policy Engine",
      incidentId: incId,
      remediationPlanId: incId ? `rem-plan-${incId.replace("INC-", "")}` : "",
      policyId: "POL-GUARD-001",
      action: evt.description || "Evaluated policy guardrail",
      outcome: "SIMULATED" as const,
      simulatedIntegrityHash: evt.hmac_signature || "Simulated HMAC sha256:a8f5f167f44f4964e6c998dee827110c",
      summary: evt.description || "Policy guardrail check passed.",
      createdAt: evt.timestamp || new Date().toISOString(),
      updatedAt: evt.timestamp || new Date().toISOString(),
    };
  });

  // Sort requests descending by creation timestamp so the newest live incident request appears first
  approvalRequests.sort((a, b) => {
    const timeA = a.createdAt ? new Date(a.createdAt).getTime() : 0;
    const timeB = b.createdAt ? new Date(b.createdAt).getTime() : 0;
    return timeB - timeA;
  });

  return { approvalRequests, auditEvents };
}


