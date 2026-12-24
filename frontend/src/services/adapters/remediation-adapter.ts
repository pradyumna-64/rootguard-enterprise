import { apiClient, NetworkError, ApiError } from "@/lib/api-client";
import {
  mapBackendRemediationToFrontend,
  type BackendRemediationPlanDTO,
  type BackendExecutionStateDTO,
  type BackendExecutionRecordDTO,
} from "@/services/mappers/remediation-mapper";
import type { RemediationPlan } from "@/types/remediation";

export interface RemediationFetchResult {
  data: RemediationPlan | null;
  isLiveBackend: boolean;
}

export class RemediationAdapter {
  static async fetchRemediationPlan(
    incidentId: string,
    serviceName: string = ""
  ): Promise<RemediationFetchResult> {
    try {
      // 1. Fetch Plan DTO
      const planResponse = await apiClient
        .post<BackendRemediationPlanDTO>("/ai/remediation/plan", {
          incident_id: incidentId,
          rca_session_id: `rca-session-${incidentId.replace("INC-", "")}`,
          service_name: serviceName,
        })
        .catch((err) => {
          console.warn("[RemediationAdapter] POST /ai/remediation/plan error:", err);
          return null;
        });

      // 2. Fetch Execution State DTO with classified error handling & alias fallback
      let execResponse: BackendExecutionStateDTO | null = null;
      try {
        execResponse = await apiClient.get<BackendExecutionStateDTO>(
          `/remediation/execution/by-incident/${incidentId}`
        );
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          if (err.status === 404) {
            console.info(`[RemediationAdapter] Execution record for '${incidentId}' not found (404). Showing READY_FOR_APPROVAL.`);
          } else if (err.status === 401 || err.status === 403) {
            console.warn(`[RemediationAdapter] Execution state endpoint 401/403 for '${incidentId}'. Attempting alias endpoint.`);
            try {
              execResponse = await apiClient.get<BackendExecutionStateDTO>(
                `/ai/remediation/execution/${incidentId}`
              );
            } catch (fallbackErr) {
              console.warn(`[RemediationAdapter] Execution state alias endpoint failed:`, fallbackErr);
            }
          } else {
            console.warn(`[RemediationAdapter] GET execution state HTTP ${err.status}:`, err.message);
          }
        } else if (err instanceof NetworkError) {
          console.warn(`[RemediationAdapter] Network error fetching execution state:`, err.message);
        } else {
          console.warn(`[RemediationAdapter] Unexpected error fetching execution state:`, err);
        }
      }

      if (planResponse && (planResponse.plan_id || planResponse.matched_playbook)) {
        const mapped = mapBackendRemediationToFrontend(planResponse, incidentId, serviceName, execResponse);
        return { data: mapped, isLiveBackend: true };
      }

      return { data: null, isLiveBackend: true };
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 404) {
        return { data: null, isLiveBackend: true };
      }
      if (err instanceof NetworkError) {
        console.warn(
          "[RemediationAdapter] Backend unreachable.",
          err.message
        );
        return { data: null, isLiveBackend: false };
      }
      return { data: null, isLiveBackend: true };
    }
  }

  static async retryExecution(
    executionId: string,
    reason?: string
  ): Promise<BackendExecutionRecordDTO> {
    const trimmedReason = reason?.trim();
    const payload = trimmedReason ? { reason: trimmedReason } : {};
    return await apiClient.post<BackendExecutionRecordDTO, { reason?: string }>(
      `/remediation/executions/${encodeURIComponent(executionId)}/retry`,
      payload
    );
  }
}
