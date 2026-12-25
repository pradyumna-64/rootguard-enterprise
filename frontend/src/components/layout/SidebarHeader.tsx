"use client";

import React, { useEffect } from "react";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";
import { useSidebarStore } from "@/stores/sidebar-store";

export interface SidebarHeaderProps {
  /** Optional brand title override */
  title?: string;
  /** Optional moniker override */
  moniker?: string;
}

/**
 * SidebarHeader Component - Sprint F2.2 Phase 5
 * 
 * Renders RootGuard branding and the active Sidebar collapse/expand toggle button.
 * 
 * Accessibility & State (Phase 5):
 * - Binds to `useSidebarStore` (`isCollapsed`, `toggleCollapsed`).
 * - Initializes `localStorage` persistence hydration safely in `useEffect`.
 * - Exposes `aria-expanded="true"|"false"` on the collapse button.
 * - Exposes accessible button labels ("Collapse sidebar" / "Expand sidebar").
 * - Consumes `panelLeftClose` and `panelLeftOpen` icons from `src/constants/icons.ts`.
 */
export function SidebarHeader({
  title = "RootGuard",
  moniker = "Enterprise",
}: SidebarHeaderProps) {
  const { isCollapsed, toggleCollapsed, initHydration } = useSidebarStore();

  useEffect(() => {
    initHydration();
  }, [initHydration]);

  const BrandIcon = ICONS.security;
  const ToggleIcon = isCollapsed ? ICONS.panelLeftOpen : ICONS.panelLeftClose;

  return (
    <header
      aria-label="Application Branding"
      className="flex items-center justify-between h-14 px-2 border-b select-none transition-all"
      style={{ borderColor: COLORS.border.dark }}
    >
      {/* Brand Logo & Name Container */}
      <div className="flex items-center space-x-3 min-w-0">
        {/* Brand Mark Icon Placeholder */}
        <div
          className="flex items-center justify-center shrink-0 w-9 h-9 rounded-lg transition-transform"
          style={{
            backgroundColor: "rgba(6, 182, 212, 0.15)",
            color: COLORS.primary.DEFAULT,
          }}
          aria-hidden="true"
        >
          <BrandIcon className="w-5 h-5" />
        </div>

        {/* Desktop Branding Text (Visible when expanded) */}
        {!isCollapsed && (
          <div className="hidden xl:flex flex-col min-w-0 truncate">
            <div className="flex items-center space-x-1.5 truncate">
              <span
                className="font-bold text-sm tracking-tight truncate"
                style={{ color: COLORS.text.primary.dark }}
              >
                {title}
              </span>
              <span
                className="text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded shrink-0"
                style={{
                  backgroundColor: "rgba(6, 182, 212, 0.15)",
                  color: COLORS.primary.DEFAULT,
                }}
              >
                {moniker}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Collapse / Expand Toggle Control (Desktop Only) */}
      <button
        type="button"
        onClick={toggleCollapsed}
        aria-expanded={!isCollapsed}
        aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
        title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
        className="hidden xl:flex items-center justify-center shrink-0 w-8 h-8 rounded-lg transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 hover:bg-white/10"
        style={{ color: COLORS.text.muted.dark }}
      >
        <ToggleIcon className="w-4 h-4" />
      </button>
    </header>
  );
}
