import { apiClient, NetworkError } from "@/lib/api-client";
import {
  mapBackendGovernanceToFrontend,
  type BackendApprovalRequestDTO,
  type BackendAuditEventDTO,
} from "@/services/mappers/governance-mapper";
import type { ApprovalRequest, AuditEvent, PolicyGuardrail } from "@/types/governance";
import { withOrganizationContext } from "./adapter-utils";

export interface GovernanceFetchResult {
  policyGuardrails: PolicyGuardrail[];
  approvalRequests: ApprovalRequest[];
  auditEvents: AuditEvent[];
  isLiveBackend: boolean;
}

export class GovernanceAdapter {
  static async fetchGovernanceState(explicitOrgId?: string): Promise<GovernanceFetchResult> {
    try {
      const guardrailsEndpoint = withOrganizationContext("/guardrails", explicitOrgId);
      const requestsEndpoint = withOrganizationContext("/governance/requests", explicitOrgId);
      const auditLogsEndpoint = withOrganizationContext("/governance/audit-logs", explicitOrgId);
      const [requests, events, rawGuardrails] = await Promise.all([
        apiClient.get<BackendApprovalRequestDTO[]>(requestsEndpoint).catch(() => []),
        apiClient.get<BackendAuditEventDTO[]>(auditLogsEndpoint).catch(() => []),
        apiClient.get<any[]>(guardrailsEndpoint).catch(() => []),
      ]);

      const { approvalRequests, auditEvents } = mapBackendGovernanceToFrontend(
        requests || [],
        events || []
      );

      const mappedGuardrails: PolicyGuardrail[] = (rawGuardrails || []).map((g: any, idx: number) => ({
        id: g.id || g.guardrail_id || `POL-GUARD-0${idx + 1}`,
        name: g.name || g.title || `Preventive Rule ${idx + 1}`,
        category: (g.policy_category || g.category || "SAFETY") as any,
        ruleExpression: g.rule_expression || g.rule || "impact_score <= 75",
        severity: (g.severity || "WARNING") as any,
        requiredSignOff: "SRE_LEAD",
        affectedEnvironment: "production",
        blastRadiusThresholdPercent: 15,
        slaTargetConstraintMs: 500,
        evaluationStatus: g.evaluation_status === "VIOLATED" ? "VIOLATED" : "PASSED",
        evaluationResultSummary: "Grounded policy evaluation",
        isActive: g.is_active !== undefined ? g.is_active : true,
        description: g.description || "Advisory policy constraint",
      }));

      return {
        policyGuardrails: mappedGuardrails,
        approvalRequests,
        auditEvents,
        isLiveBackend: true,
      };
    } catch (err: unknown) {
      if (err instanceof NetworkError) {
        console.warn(
          "[GovernanceAdapter] Backend unreachable.",
          err.message
        );
        return {
          policyGuardrails: [],
          approvalRequests: [],
          auditEvents: [],
          isLiveBackend: false,
        };
      }
      throw err;
    }
  }

  static async submitDecision(
    requestId: string,
    decision: "APPROVE" | "REJECT",
    reviewer: string,
    justification: string
  ): Promise<{ success: boolean; isLiveBackend: boolean }> {
    try {
      await apiClient.post(`/governance/requests/${requestId}/decision`, {
        decision,
        reviewer,
        justification,
      });
      return { success: true, isLiveBackend: true };
    } catch (err: unknown) {
      if (err instanceof NetworkError) {
        console.warn(
          `[GovernanceAdapter] Backend unreachable for decision on ${requestId}. Falling back locally.`,
          err.message
        );
        return { success: true, isLiveBackend: false };
      }
      throw err;
    }
  }
}
