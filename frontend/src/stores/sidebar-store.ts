import { create } from "zustand";

const STORAGE_KEY = "rootguard_sidebar_collapsed";

export interface SidebarState {
  /** Indicates whether the sidebar is collapsed (80px) or expanded (280px) */
  isCollapsed: boolean;
  /** Indicates whether client-side hydration from localStorage has completed */
  isHydrated: boolean;
  /** Set explicit collapse state */
  setCollapsed: (collapsed: boolean) => void;
  /** Toggle collapse state between expanded and collapsed */
  toggleCollapsed: () => void;
  /** Initialize hydration from localStorage after client mount */
  initHydration: () => void;
}

/**
 * useSidebarStore - Sprint F2.2 Phase 5 Store
 * 
 * Manages Sidebar presentation collapse state (`isCollapsed`) with safe `localStorage`
 * persistence under the contract key `rootguard_sidebar_collapsed`.
 * 
 * Hydration Safety:
 * Server renders default to expanded (`false`). `initHydration()` reads `localStorage`
 * only after client mounting in `useEffect`, eliminating SSR hydration mismatches.
 */
export const useSidebarStore = create<SidebarState>((set, get) => ({
  isCollapsed: false,
  isHydrated: false,

  setCollapsed: (collapsed: boolean) => {
    set({ isCollapsed: collapsed });
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem(STORAGE_KEY, String(collapsed));
      } catch (err) {
        console.warn("Failed to persist sidebar state to localStorage:", err);
      }
    }
  },

  toggleCollapsed: () => {
    const nextState = !get().isCollapsed;
    get().setCollapsed(nextState);
  },

  initHydration: () => {
    if (typeof window === "undefined" || get().isHydrated) return;

    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored === "true") {
        set({ isCollapsed: true, isHydrated: true });
      } else if (stored === "false") {
        set({ isCollapsed: false, isHydrated: true });
      } else {
        set({ isHydrated: true });
      }
    } catch (err) {
      console.warn("Failed to read sidebar state from localStorage:", err);
      set({ isHydrated: true });
    }
  },
}));
