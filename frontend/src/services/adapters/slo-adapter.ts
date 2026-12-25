import { apiClient } from "@/lib/api-client";
import {
  ErrorBudgetEvaluation,
  ReliabilityPolicy,
  SLODefinition,
} from "@/types/slo";
import { withOrganizationContext } from "./adapter-utils";

export const sloAdapter = {
  async createSlo(
    data: {
      slo_name: string;
      slo_type: string;
      target_percentage: number;
      service_id?: string;
      business_flow_id?: string;
      threshold_value?: number;
      comparison_operator?: string;
      evaluation_window_minutes?: number;
      minimum_sample_count?: number;
    },
    explicitOrgId?: string
  ): Promise<SLODefinition> {
    const endpoint = withOrganizationContext("/slos", explicitOrgId);
    return apiClient.post<SLODefinition>(endpoint, data);
  },

  async listSlos(explicitOrgId?: string): Promise<SLODefinition[]> {
    const endpoint = withOrganizationContext("/slos", explicitOrgId);
    return apiClient.get<SLODefinition[]>(endpoint);
  },

  async getSlo(id: string, explicitOrgId?: string): Promise<SLODefinition> {
    const endpoint = withOrganizationContext(`/slos/${id}`, explicitOrgId);
    return apiClient.get<SLODefinition>(endpoint);
  },

  async getSloEvaluations(sloId: string, explicitOrgId?: string): Promise<ErrorBudgetEvaluation[]> {
    const endpoint = withOrganizationContext(`/slos/${sloId}/evaluations`, explicitOrgId);
    return apiClient.get<ErrorBudgetEvaluation[]>(endpoint);
  },

  async listReliabilityPolicies(explicitOrgId?: string): Promise<ReliabilityPolicy[]> {
    const endpoint = withOrganizationContext("/reliability-policies", explicitOrgId);
    return apiClient.get<ReliabilityPolicy[]>(endpoint);
  },

  async submitPolicyDecision(
    policyId: string,
    decision: "APPROVE" | "REJECT",
    reviewer?: string,
    justification?: string,
    explicitOrgId?: string
  ): Promise<ReliabilityPolicy> {
    const endpoint = withOrganizationContext(
      `/reliability-policies/${policyId}/decision`,
      explicitOrgId
    );
    return apiClient.post<ReliabilityPolicy>(endpoint, {
      decision,
      reviewer,
      justification,
    });
  },
};
