import { create } from "zustand";
import { useIncidentStore } from "./incident-store";
import { useGovernanceStore } from "./governance-store";
import { useRemediationStore } from "./remediation-store";

export type EventStreamState = "LIVE_STREAM" | "RECONNECTING" | "OFFLINE";

export interface EventStreamStoreState {
  streamState: EventStreamState;
  pollingTimer: NodeJS.Timeout | null;

  setStreamState: (state: EventStreamState) => void;
  startPollingFallback: () => void;
  stopPollingFallback: () => void;
}

export const useEventStreamStore = create<EventStreamStoreState>((set, get) => ({
  streamState: "OFFLINE",
  pollingTimer: null,

  setStreamState: (nextState: EventStreamState) => {
    const current = get().streamState;
    if (current === nextState) return;

    set({ streamState: nextState });

    if (nextState === "OFFLINE") {
      get().startPollingFallback();
    } else if (nextState === "LIVE_STREAM") {
      get().stopPollingFallback();
    }
  },

  startPollingFallback: () => {
    const state = get();
    if (state.pollingTimer) return;

    console.warn("[EventStreamStore] Activating 15s REST polling fallback.");
    const timer = setInterval(() => {
      if (get().streamState !== "OFFLINE") {
        get().stopPollingFallback();
        return;
      }
      useIncidentStore.getState().loadIncidentsFromAdapter();
      useGovernanceStore.getState().loadGovernanceFromAdapter();
      useRemediationStore.getState().refreshActivePlan({ background: true });
    }, 15000);

    set({ pollingTimer: timer });
  },

  stopPollingFallback: () => {
    const timer = get().pollingTimer;
    if (timer) {
      clearInterval(timer);
      set({ pollingTimer: null });
    }
  },
}));
