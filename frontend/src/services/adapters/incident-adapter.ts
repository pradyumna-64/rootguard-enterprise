import { apiClient, NetworkError } from "@/lib/api-client";
import {
  mapBackendIncidentToFrontend,
  type BackendIncidentResponse,
} from "@/services/mappers/incident-mapper";
import type { DetailedIncident } from "@/types/incident";
import { withOrganizationContext } from "./adapter-utils";

export interface IncidentFetchResult {
  data: DetailedIncident[];
  isLiveBackend: boolean;
}

export class IncidentAdapter {
  static async fetchIncidents(explicitOrgId?: string): Promise<IncidentFetchResult> {
    try {
      const endpoint = withOrganizationContext("/incidents", explicitOrgId);
      const response = await apiClient.get<BackendIncidentResponse[]>(
        endpoint
      );
      if (Array.isArray(response) && response.length > 0) {
        const mapped = response.map(mapBackendIncidentToFrontend);
        return { data: mapped, isLiveBackend: true };
      }
      return { data: [], isLiveBackend: true };
    } catch (err: unknown) {
      if (err instanceof NetworkError) {
        console.warn(
          "[IncidentAdapter] Backend unreachable or timed out.",
          err.message
        );
        return { data: [], isLiveBackend: false };
      }
      throw err;
    }
  }

  static async fetchIncidentById(
    id: string
  ): Promise<{ data: DetailedIncident | null; isLiveBackend: boolean }> {
    try {
      const response = await apiClient.get<BackendIncidentResponse>(
        `/incidents/${id}`
      );
      if (response && (response.id || response.incident_id)) {
        return {
          data: mapBackendIncidentToFrontend(response),
          isLiveBackend: true,
        };
      }
      return { data: null, isLiveBackend: true };
    } catch (err: unknown) {
      if (err instanceof NetworkError) {
        console.warn(
          `[IncidentAdapter] Backend unreachable fetching incident ${id}.`,
          err.message
        );
        return { data: null, isLiveBackend: false };
      }
      throw err;
    }
  }
}

