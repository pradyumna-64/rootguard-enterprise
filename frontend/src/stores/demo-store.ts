import { create } from "zustand";

export interface DemoState {
  isDemoMode: boolean;
  toggleDemoMode: () => void;
  setDemoMode: (enabled: boolean) => void;
}

export const useDemoStore = create<DemoState>((set) => ({
  isDemoMode: typeof window !== "undefined" ? localStorage.getItem("rg_demo_mode") === "true" : false,

  toggleDemoMode: () =>
    set((state) => {
      const next = !state.isDemoMode;
      if (typeof window !== "undefined") {
        localStorage.setItem("rg_demo_mode", String(next));
      }
      return { isDemoMode: next };
    }),

  setDemoMode: (enabled: boolean) => {
    if (typeof window !== "undefined") {
      localStorage.setItem("rg_demo_mode", String(enabled));
    }
    set({ isDemoMode: enabled });
  },
}));
