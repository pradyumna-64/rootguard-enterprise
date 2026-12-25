"use client";

import React, { useEffect } from "react";
import { LAYOUT } from "@/constants/layout";
import { COLORS } from "@/styles/colors";
import { ICONS } from "@/constants/icons";
import { useCommandPaletteStore } from "@/stores/command-palette-store";

/**
 * GlobalSearchTrigger Component - Sprint F3.3 Integration
 * 
 * Renders the responsive search trigger in the Topbar header with single global Ctrl+K / Cmd+K listener
 * and opens the CommandPaletteModal.
 * 
 * Viewport Presentations:
 * - Desktop (>= 1280px): Fixed 320px width (`LAYOUT.TOPBAR_SEARCH_WIDTH`), search icon,
 *   placeholder text ("Search infrastructure, incidents, telemetry..."), and visual "Ctrl K" badge.
 * - Tablet (768px - 1279px): Compact 36px x 36px icon button (`w-9 h-9`).
 * - Mobile (< 768px): Compact 32px x 32px icon button (`w-8 h-8`).
 */
export function GlobalSearchTrigger() {
  const SearchIcon = ICONS.search;
  const { isOpen, openPalette } = useCommandPaletteStore();

  // Exactly ONE global keydown listener for Ctrl+K / Cmd+K
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        openPalette();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [openPalette]);

  return (
    <>
      {/* 1. Desktop Layout (>= 1280px): Full 320px Search Trigger Bar */}
      <button
        type="button"
        aria-label="Search infrastructure, incidents, telemetry (Press Ctrl+K to open)"
        aria-expanded={isOpen}
        onClick={openPalette}
        className="hidden xl:flex items-center justify-between h-9 px-3 border rounded-lg bg-white/5 transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0 cursor-pointer"
        style={{
          width: `${LAYOUT.TOPBAR_SEARCH_WIDTH}px`,
          borderColor: COLORS.border.dark,
        }}
      >
        <div className="flex items-center space-x-2.5 min-w-0 mr-2">
          <span
            className="flex items-center justify-center shrink-0 w-4 h-4 transition-colors group-hover:text-cyan-400"
            style={{ color: COLORS.text.muted.dark }}
            aria-hidden="true"
          >
            <SearchIcon className="w-4 h-4" />
          </span>
          <span
            className="text-xs font-normal truncate"
            style={{ color: COLORS.text.muted.dark }}
          >
            Search infrastructure, incidents, telemetry...
          </span>
        </div>

        {/* Visual Keyboard Shortcut Hint Badge */}
        <kbd
          aria-hidden="true"
          className="hidden xl:inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-mono font-medium tracking-wide shrink-0 transition-colors group-hover:border-zinc-700"
          style={{
            borderColor: COLORS.border.dark,
            backgroundColor: "rgba(255, 255, 255, 0.05)",
            color: COLORS.text.muted.dark,
          }}
        >
          Ctrl K
        </kbd>
      </button>

      {/* 2. Tablet Layout (768px - 1279px): Compact 36px x 36px Icon Button */}
      <button
        type="button"
        aria-label="Search infrastructure, incidents, telemetry (Press Ctrl+K to open)"
        aria-expanded={isOpen}
        onClick={openPalette}
        className="hidden md:flex xl:hidden items-center justify-center w-9 h-9 border rounded-lg bg-white/5 transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0 cursor-pointer"
        style={{
          borderColor: COLORS.border.dark,
        }}
      >
        <span
          className="flex items-center justify-center shrink-0 w-4 h-4 transition-colors group-hover:text-cyan-400"
          style={{ color: COLORS.text.muted.dark }}
          aria-hidden="true"
        >
          <SearchIcon className="w-4 h-4" />
        </span>
      </button>

      {/* 3. Mobile Layout (< 768px): Compact 32px x 32px Icon Button */}
      <button
        type="button"
        aria-label="Search infrastructure, incidents, telemetry (Press Ctrl+K to open)"
        aria-expanded={isOpen}
        onClick={openPalette}
        className="flex md:hidden items-center justify-center w-8 h-8 border rounded-lg bg-white/5 transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0 cursor-pointer"
        style={{
          borderColor: COLORS.border.dark,
        }}
      >
        <span
          className="flex items-center justify-center shrink-0 w-4 h-4 transition-colors group-hover:text-cyan-400"
          style={{ color: COLORS.text.muted.dark }}
          aria-hidden="true"
        >
          <SearchIcon className="w-3.5 h-3.5" />
        </span>
      </button>
    </>
  );
}
