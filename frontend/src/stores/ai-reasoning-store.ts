import { create } from "zustand";
import type { RcaDiagnosticSession } from "@/types/ai";

export interface AiReasoningState {
  sessions: RcaDiagnosticSession[];
  activeSessionId: string | null;
  selectedHypothesisId: string | null;
  activeEvidenceTab: "logs" | "traces" | "metrics";
  isLiveBackend: boolean;
  aiProviderStatus: "SEED_FALLBACK" | "LIVE_API_DETERMINISTIC" | "LIVE_API_BACKEND_AI";

  selectSession: (id: string | null) => void;
  selectHypothesis: (id: string | null) => void;
  setEvidenceTab: (tab: "logs" | "traces" | "metrics") => void;
  loadRcaFromAdapter: (incidentId?: string, serviceName?: string) => Promise<void>;
}

export const useAiReasoningStore = create<AiReasoningState>((set, get) => ({
  sessions: [],
  activeSessionId: null,
  selectedHypothesisId: null,
  activeEvidenceTab: "logs",
  isLiveBackend: false,
  aiProviderStatus: "LIVE_API_DETERMINISTIC",

  selectSession: (id: string | null) => {
    set({
      activeSessionId: id,
      selectedHypothesisId: null,
      activeEvidenceTab: "logs",
    });
  },

  selectHypothesis: (id: string | null) => {
    set({ selectedHypothesisId: id });
  },

  setEvidenceTab: (tab) => {
    set({ activeEvidenceTab: tab });
  },

  loadRcaFromAdapter: async (incidentId: string = "", serviceName: string = "") => {
    try {
      const { AiAdapter } = await import("@/services/adapters/ai-adapter");
      const result = await AiAdapter.fetchRootCauseAnalysis(incidentId, serviceName);

      if (result.data) {
        set({
          sessions: [result.data],
          activeSessionId: result.data.id,
          selectedHypothesisId: result.data.hypotheses[0]?.id || null,
          isLiveBackend: result.isLiveBackend,
          aiProviderStatus: result.aiProviderStatus,
        });
      } else {
        set({
          sessions: [],
          activeSessionId: null,
          selectedHypothesisId: null,
          isLiveBackend: result.isLiveBackend,
          aiProviderStatus: result.aiProviderStatus,
        });
      }
    } catch {
      set({
        isLiveBackend: false,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      });
    }
  },
}));


