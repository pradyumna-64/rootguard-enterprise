import { create } from "zustand";

export interface MobileDrawerState {
  /** Indicates whether the mobile navigation drawer is currently open */
  isOpen: boolean;
  /** Open the mobile navigation drawer */
  openDrawer: () => void;
  /** Close the mobile navigation drawer */
  closeDrawer: () => void;
  /** Toggle the mobile navigation drawer open/closed */
  toggleDrawer: () => void;
  /** Set explicit open state */
  setOpen: (open: boolean) => void;
}

/**
 * useMobileDrawerStore - Sprint F2.4 Store
 * 
 * Manages transient in-memory presentation open state (`isOpen`) for the mobile navigation drawer.
 * 
 * Isolation Rules:
 * Purely transient in-memory state. NO localStorage persistence. Does NOT touch or interact with
 * `useSidebarStore` or `rootguard_sidebar_collapsed`.
 */
export const useMobileDrawerStore = create<MobileDrawerState>((set) => ({
  isOpen: false,
  openDrawer: () => set({ isOpen: true }),
  closeDrawer: () => set({ isOpen: false }),
  toggleDrawer: () => set((state) => ({ isOpen: !state.isOpen })),
  setOpen: (open: boolean) => set({ isOpen: open }),
}));
