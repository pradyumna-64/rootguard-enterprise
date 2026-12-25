import { create } from "zustand";
import type {
  DetailedIncident,
  IncidentSeverity,
  IncidentStatus,
} from "@/types/incident";

export interface IncidentState {
  incidents: DetailedIncident[];
  selectedIncidentId: string | null;
  searchQuery: string;
  severityFilter: IncidentSeverity | "all";
  statusFilter: IncidentStatus | "all";
  environmentFilter: "all" | "production" | "staging";
  isDrawerOpen: boolean;
  isLiveBackend: boolean;

  setSearchQuery: (query: string) => void;
  setSeverityFilter: (severity: IncidentSeverity | "all") => void;
  setStatusFilter: (status: IncidentStatus | "all") => void;
  setEnvironmentFilter: (env: "all" | "production" | "staging") => void;
  selectIncident: (id: string) => void;
  closeDrawer: () => void;
  acknowledgeIncident: (id: string) => void;
  triggerRemediation: (id: string) => void;
  loadIncidentsFromAdapter: () => Promise<void>;
}

export const useIncidentStore = create<IncidentState>((set, get) => ({
  incidents: [],
  selectedIncidentId: null,
  searchQuery: "",
  severityFilter: "all",
  statusFilter: "all",
  environmentFilter: "all",
  isDrawerOpen: false,
  isLiveBackend: false,

  setSearchQuery: (query: string) => {
    set({ searchQuery: query });
  },

  setSeverityFilter: (severity) => {
    set({ severityFilter: severity });
  },

  setStatusFilter: (status) => {
    set({ statusFilter: status });
  },

  setEnvironmentFilter: (env) => {
    set({ environmentFilter: env });
  },

  selectIncident: (id: string) => {
    set({
      selectedIncidentId: id,
      isDrawerOpen: true,
    });
  },

  closeDrawer: () => {
    set({
      isDrawerOpen: false,
    });
  },

  acknowledgeIncident: (id: string) => {
    const updated = get().incidents.map((inc) => {
      if (inc.id === id) {
        return {
          ...inc,
          acknowledgedBy: "Pradyumna Admin",
          events: [
            {
              id: `evt-${Date.now()}`,
              timestamp: "Just now",
              type: "ACTION_TRIGGERED" as const,
              message: "Incident acknowledged by Pradyumna Admin",
              actor: "Pradyumna Admin",
            },
            ...inc.events,
          ],
        };
      }
      return inc;
    });
    set({ incidents: updated });
  },

  triggerRemediation: (id: string) => {
    const updated = get().incidents.map((inc) => {
      if (inc.id === id) {
        return {
          ...inc,
          status: "REMEDIATING" as IncidentStatus,
          remediationStatus: "Autonomous Remediation Re-Execution Triggered",
          events: [
            {
              id: `evt-${Date.now()}`,
              timestamp: "Just now",
              type: "ACTION_TRIGGERED" as const,
              message: "Manual remediation trigger executed from Command Center",
              actor: "Pradyumna Admin",
            },
            ...inc.events,
          ],
        };
      }
      return inc;
    });
    set({ incidents: updated });
  },

  loadIncidentsFromAdapter: async () => {
    try {
      const { IncidentAdapter } = await import("@/services/adapters/incident-adapter");
      const result = await IncidentAdapter.fetchIncidents();
      set({ incidents: result.data || [], isLiveBackend: result.isLiveBackend });
    } catch {
      set({ isLiveBackend: false });
    }
  },
}));



