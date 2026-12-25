import { apiClient, NetworkError } from "@/lib/api-client";
import {
  mapBackendTopologyToFrontend,
  type BackendTopologyMapResponse,
} from "@/services/mappers/topology-mapper";
import type { DetailedTopologyNode, TopologyEdge } from "@/types/topology";
import { withOrganizationContext } from "./adapter-utils";

export interface TopologyFetchResult {
  nodes: DetailedTopologyNode[];
  edges: TopologyEdge[];
  isLiveBackend: boolean;
}

export class TopologyAdapter {
  static async fetchTopologyMap(
    environment?: string,
    explicitOrgId?: string
  ): Promise<TopologyFetchResult> {
    try {
      const baseEndpoint = environment
        ? `/topology/map?environment_id=${environment}`
        : "/topology/map";
      const endpoint = withOrganizationContext(baseEndpoint, explicitOrgId);

      const response = await apiClient.get<BackendTopologyMapResponse>(
        endpoint
      );

      if (response && Array.isArray(response.nodes) && response.nodes.length > 0) {
        const { nodes, edges } = mapBackendTopologyToFrontend(response);
        return { nodes, edges, isLiveBackend: true };
      }

      return {
        nodes: [],
        edges: [],
        isLiveBackend: true,
      };
    } catch (err: unknown) {
      if (err instanceof NetworkError) {
        console.warn(
          "[TopologyAdapter] Backend unreachable or timed out.",
          err.message
        );
        return {
          nodes: [],
          edges: [],
          isLiveBackend: false,
        };
      }
      throw err;
    }
  }
}

