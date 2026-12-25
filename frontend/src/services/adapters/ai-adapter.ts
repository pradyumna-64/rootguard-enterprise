import { apiClient, NetworkError, ApiError } from "@/lib/api-client";
import {
  mapBackendReasoningToFrontend,
  type BackendReasoningResultDTO,
} from "@/services/mappers/ai-mapper";
import type { RcaDiagnosticSession } from "@/types/ai";

export type AiProviderStatus =
  | "SEED_FALLBACK"
  | "LIVE_API_DETERMINISTIC"
  | "LIVE_API_BACKEND_AI";

export interface AiFetchResult {
  data: RcaDiagnosticSession | null;
  isLiveBackend: boolean;
  aiProviderStatus: AiProviderStatus;
}

export class AiAdapter {
  static async fetchRootCauseAnalysis(
    incidentId: string = "",
    serviceName: string = ""
  ): Promise<AiFetchResult> {
    try {
      const response = await apiClient.post<BackendReasoningResultDTO>(
        "/ai/reasoning/analyze",
        { incident_id: incidentId, service_name: serviceName }
      );

      if (response && (response.session_id || response.primary_root_cause)) {
        const mapped = mapBackendReasoningToFrontend(response, incidentId, serviceName);
        const providerType = (response.provider_type || "MOCK_FALLBACK").toUpperCase();

        const aiStatus: AiProviderStatus =
          providerType === "MOCK_FALLBACK"
            ? "LIVE_API_DETERMINISTIC"
            : "LIVE_API_BACKEND_AI";

        return {
          data: mapped,
          isLiveBackend: true,
          aiProviderStatus: aiStatus,
        };
      }

      return {
        data: null,
        isLiveBackend: true,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      };
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        return {
          data: null,
          isLiveBackend: true,
          aiProviderStatus: "LIVE_API_DETERMINISTIC",
        };
      }
      if (err instanceof NetworkError) {
        console.warn(
          "[AiAdapter] Backend unreachable.",
          err.message
        );
        return {
          data: null,
          isLiveBackend: false,
          aiProviderStatus: "SEED_FALLBACK",
        };
      }
      return {
        data: null,
        isLiveBackend: true,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      };
    }
  }
}

