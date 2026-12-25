import { apiClient } from "@/lib/api-client";
import type {
  BlastRadiusEvaluation,
  CrossDomainCorrelation,
  ReliabilityScoreOverview,
} from "@/types/intelligence";

export const intelligenceAdapter = {
  async getOverview(): Promise<ReliabilityScoreOverview> {
    return apiClient.get<ReliabilityScoreOverview>("/intelligence/overview");
  },

  async listCorrelations(): Promise<CrossDomainCorrelation[]> {
    return apiClient.get<CrossDomainCorrelation[]>("/intelligence/correlations");
  },

  async getBlastRadius(): Promise<BlastRadiusEvaluation> {
    return apiClient.get<BlastRadiusEvaluation>("/intelligence/blast-radius");
  },
};
