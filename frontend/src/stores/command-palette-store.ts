import { create } from "zustand";

export type SearchCategory = "all" | "navigation" | "incidents" | "actions";

export interface CommandPaletteState {
  isOpen: boolean;
  query: string;
  category: SearchCategory;
  selectedIndex: number;
  openPalette: () => void;
  closePalette: () => void;
  togglePalette: () => void;
  setQuery: (query: string) => void;
  setCategory: (category: SearchCategory) => void;
  setSelectedIndex: (index: number) => void;
}

/**
 * useCommandPaletteStore - Sprint F3.3 Store
 * 
 * Manages transient state for the Global Command Palette / Search System.
 * Stores palette open/close state, search query, active category filter, and keyboard arrow selected item index.
 */
export const useCommandPaletteStore = create<CommandPaletteState>((set) => ({
  isOpen: false,
  query: "",
  category: "all",
  selectedIndex: 0,
  openPalette: () => set({ isOpen: true, query: "", selectedIndex: 0 }),
  closePalette: () => set({ isOpen: false, query: "", selectedIndex: 0 }),
  togglePalette: () =>
    set((state) => ({
      isOpen: !state.isOpen,
      query: "",
      selectedIndex: 0,
    })),
  setQuery: (query) => set({ query, selectedIndex: 0 }),
  setCategory: (category) => set({ category, selectedIndex: 0 }),
  setSelectedIndex: (selectedIndex) => set({ selectedIndex }),
}));
