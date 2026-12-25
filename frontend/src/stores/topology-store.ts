import { create } from "zustand";
import type {
  DetailedTopologyNode,
  TopologyEdge,
} from "@/types/topology";

export interface TopologyState {
  nodes: DetailedTopologyNode[];
  edges: TopologyEdge[];
  selectedNodeId: string | null;
  searchQuery: string;
  environmentFilter: "all" | "production" | "staging";
  viewMode: "graph" | "list";
  zoomLevel: number;
  isDrawerOpen: boolean;
  isLiveBackend: boolean;

  setSearchQuery: (query: string) => void;
  setEnvironmentFilter: (env: "all" | "production" | "staging") => void;
  setViewMode: (mode: "graph" | "list") => void;
  setZoomLevel: (level: number) => void;
  zoomIn: () => void;
  zoomOut: () => void;
  resetZoom: () => void;
  selectNode: (id: string) => void;
  closeDrawer: () => void;
  loadTopologyFromAdapter: () => Promise<void>;
  loadTelemetryHealthFromAdapter: () => Promise<void>;
}

export const useTopologyStore = create<TopologyState>((set, get) => ({
  nodes: [],
  edges: [],
  selectedNodeId: null,
  searchQuery: "",
  environmentFilter: "all",
  viewMode: "graph",
  zoomLevel: 1.0,
  isDrawerOpen: false,
  isLiveBackend: false,

  setSearchQuery: (query: string) => {
    set({ searchQuery: query });
  },

  setEnvironmentFilter: (env) => {
    set({ environmentFilter: env });
  },

  setViewMode: (mode) => {
    set({ viewMode: mode });
  },

  setZoomLevel: (level: number) => {
    const clamped = Math.max(0.5, Math.min(2.0, level));
    set({ zoomLevel: clamped });
  },

  zoomIn: () => {
    const current = get().zoomLevel;
    set({ zoomLevel: Math.min(2.0, current + 0.15) });
  },

  zoomOut: () => {
    const current = get().zoomLevel;
    set({ zoomLevel: Math.max(0.5, current - 0.15) });
  },

  resetZoom: () => {
    set({ zoomLevel: 1.0 });
  },

  selectNode: (id: string) => {
    set({
      selectedNodeId: id,
      isDrawerOpen: true,
    });
  },

  closeDrawer: () => {
    set({
      isDrawerOpen: false,
    });
  },

  loadTopologyFromAdapter: async () => {
    try {
      const { TopologyAdapter } = await import("@/services/adapters/topology-adapter");
      const result = await TopologyAdapter.fetchTopologyMap();
      set({ nodes: result.nodes || [], edges: result.edges || [], isLiveBackend: result.isLiveBackend });
    } catch {
      set({ isLiveBackend: false });
    }
  },

  loadTelemetryHealthFromAdapter: async () => {
    try {
      const { fetchLiveTelemetryHealthFromAdapter } = await import("@/services/adapters/telemetry-adapter");
      const res = await fetchLiveTelemetryHealthFromAdapter();
      if (res.healthSummaries && res.healthSummaries.length > 0) {
        const currentNodes = get().nodes;
        const updatedNodes = currentNodes.map((n) => {
          const match = res.healthSummaries.find((h) => h.service_name === n.name);
          if (match) {
            return {
              ...n,
              status: match.status.toLowerCase() as any,
              p99LatencyMs: match.p99_latency_ms,
              errorRate: match.error_rate,
            };
          }
          return n;
        });
        set({ nodes: updatedNodes });
      }
    } catch {
      // Fallback silently
    }
  },
}));



