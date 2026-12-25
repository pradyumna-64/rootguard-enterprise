import { create } from "zustand";
import type { DashboardEnvironmentFilter } from "@/types/dashboard";
import type { DetailedIncident } from "@/types/incident";
import { fetchLiveTelemetryHealthFromAdapter, type ServiceHealthSummary } from "@/services/adapters/telemetry-adapter";
import { IncidentAdapter } from "@/services/adapters/incident-adapter";
import { AiAdapter } from "@/services/adapters/ai-adapter";
import type { RcaDiagnosticSession } from "@/types/ai";

export interface DashboardRefreshDeps {
  fetchHealth?: typeof fetchLiveTelemetryHealthFromAdapter;
  fetchIncidents?: typeof IncidentAdapter.fetchIncidents;
  fetchRootCauseAnalysis?: typeof AiAdapter.fetchRootCauseAnalysis;
}

export function selectPrimaryActiveIncident(
  incidents: DetailedIncident[]
): DetailedIncident | null {
  return incidents.find((inc) => inc.status !== "RESOLVED") ?? null;
}

export interface DashboardState {
  environmentFilter: DashboardEnvironmentFilter;
  refreshIntervalMs: number;
  isRefreshing: boolean;
  lastUpdated: Date;
  isLiveBackend: boolean;
  liveServices: ServiceHealthSummary[];
  liveIncidents: DetailedIncident[];
  liveAiSession: RcaDiagnosticSession | null;

  setEnvironmentFilter: (env: DashboardEnvironmentFilter) => void;
  setRefreshInterval: (ms: number) => void;
  triggerRefresh: (deps?: DashboardRefreshDeps) => Promise<void>;
  setLastUpdated: (date: Date) => void;
}

export const useDashboardStore = create<DashboardState>((set, get) => ({
  environmentFilter: "all",
  refreshIntervalMs: 30000,
  isRefreshing: false,
  lastUpdated: new Date(),
  isLiveBackend: false,
  liveServices: [],
  liveIncidents: [],
  liveAiSession: null,

  setEnvironmentFilter: (env: DashboardEnvironmentFilter) => {
    set({ environmentFilter: env });
  },

  setRefreshInterval: (ms: number) => {
    set({ refreshIntervalMs: ms });
  },

  setLastUpdated: (date: Date) => {
    set({ lastUpdated: date });
  },

  triggerRefresh: async (deps?: DashboardRefreshDeps) => {
    if (get().isRefreshing) return;
    set({ isRefreshing: true });

    const fetchHealth =
      typeof deps?.fetchHealth === "function"
        ? deps.fetchHealth
        : fetchLiveTelemetryHealthFromAdapter;
    const fetchIncidents =
      typeof deps?.fetchIncidents === "function"
        ? deps.fetchIncidents
        : IncidentAdapter.fetchIncidents;
    const fetchRootCauseAnalysis =
      typeof deps?.fetchRootCauseAnalysis === "function"
        ? deps.fetchRootCauseAnalysis
        : AiAdapter.fetchRootCauseAnalysis;

    try {
      const [healthRes, incRes] = await Promise.all([
        fetchHealth().catch(() => ({ healthSummaries: [], isLiveBackend: false })),
        fetchIncidents().catch(() => ({ data: [], isLiveBackend: false })),
      ]);

      const liveServices = healthRes.healthSummaries || [];
      const liveIncidents = incRes.data || [];
      const isLiveBackend = healthRes.isLiveBackend || incRes.isLiveBackend;

      let liveAiSession: RcaDiagnosticSession | null = null;
      const topInc = selectPrimaryActiveIncident(liveIncidents);
      if (topInc) {
        const aiRes = await fetchRootCauseAnalysis(topInc.id, topInc.service).catch(() => ({ data: null }));
        liveAiSession = aiRes.data;
      }

      set({
        liveServices,
        liveIncidents,
        liveAiSession,
        isLiveBackend,
        isRefreshing: false,
        lastUpdated: new Date(),
      });
    } catch {
      set({ isRefreshing: false, lastUpdated: new Date() });
    }
  },
}));

