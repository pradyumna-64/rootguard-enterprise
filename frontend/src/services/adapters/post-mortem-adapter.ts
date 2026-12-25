import { apiClient } from "@/lib/api-client";
import {
  GuardrailEvaluation,
  PostMortemReport,
  PreventiveGuardrail,
} from "@/types/post-mortem";
import { withOrganizationContext } from "./adapter-utils";

export const postMortemAdapter = {
  async generatePostMortem(
    incidentId: string,
    explicitOrgId?: string
  ): Promise<PostMortemReport> {
    const endpoint = withOrganizationContext(
      `/incidents/${incidentId}/post-mortem`,
      explicitOrgId
    );
    return apiClient.post<PostMortemReport>(endpoint);
  },

  async getPostMortem(
    incidentId: string,
    explicitOrgId?: string
  ): Promise<PostMortemReport> {
    const endpoint = withOrganizationContext(
      `/incidents/${incidentId}/post-mortem`,
      explicitOrgId
    );
    return apiClient.get<PostMortemReport>(endpoint);
  },

  async listPostMortems(explicitOrgId?: string): Promise<PostMortemReport[]> {
    const endpoint = withOrganizationContext("/post-mortems", explicitOrgId);
    return apiClient.get<PostMortemReport[]>(endpoint);
  },

  async listGuardrails(
    statusFilter?: string,
    explicitOrgId?: string
  ): Promise<PreventiveGuardrail[]> {
    const base = statusFilter
      ? `/guardrails?status=${encodeURIComponent(statusFilter)}`
      : "/guardrails";
    const endpoint = withOrganizationContext(base, explicitOrgId);
    return apiClient.get<PreventiveGuardrail[]>(endpoint);
  },

  async submitGuardrailDecision(
    guardrailId: string,
    decision: "APPROVE" | "REJECT",
    reviewer?: string,
    justification?: string,
    explicitOrgId?: string
  ): Promise<PreventiveGuardrail> {
    const endpoint = withOrganizationContext(
      `/guardrails/${guardrailId}/decision`,
      explicitOrgId
    );
    return apiClient.post<PreventiveGuardrail>(endpoint, {
      decision,
      reviewer,
      justification,
    });
  },

  async activateGuardrail(
    guardrailId: string,
    explicitOrgId?: string
  ): Promise<PreventiveGuardrail> {
    const endpoint = withOrganizationContext(
      `/guardrails/${guardrailId}/activate`,
      explicitOrgId
    );
    return apiClient.post<PreventiveGuardrail>(endpoint);
  },

  async deactivateGuardrail(
    guardrailId: string,
    explicitOrgId?: string
  ): Promise<PreventiveGuardrail> {
    const endpoint = withOrganizationContext(
      `/guardrails/${guardrailId}/deactivate`,
      explicitOrgId
    );
    return apiClient.post<PreventiveGuardrail>(endpoint);
  },

  async getGuardrailEvaluations(
    guardrailId: string,
    explicitOrgId?: string
  ): Promise<GuardrailEvaluation[]> {
    const endpoint = withOrganizationContext(
      `/guardrails/${guardrailId}/evaluations`,
      explicitOrgId
    );
    return apiClient.get<GuardrailEvaluation[]>(endpoint);
  },
};
