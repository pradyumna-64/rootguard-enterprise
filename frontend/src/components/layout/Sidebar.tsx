"use client";

import React, { useEffect } from "react";
import { LAYOUT } from "@/constants/layout";
import { COLORS } from "@/styles/colors";
import { ANIMATIONS } from "@/styles/animations";
import { useSidebarStore } from "@/stores/sidebar-store";
import { useAuth } from "@/lib/auth-context";
import { SidebarHeader } from "./SidebarHeader";
import { WorkspaceSection } from "./WorkspaceSection";
import { SidebarNavigation } from "./SidebarNavigation";

/**
 * Enterprise Sidebar - Phase 7 (Accessibility & Polish Complete)
 * 
 * Provides the structural navigation frame for Desktop (>=1280px, 280px expanded / 80px collapsed)
 * and Tablet (768px-1279px, 80px forced default) viewports.
 * 
 * Phase 7 Features:
 * - `Ctrl+B` (or `Cmd+B`) keyboard shortcut with Input Guard & Responsive Guard.
 * - Hardware-accelerated 250ms transition (`ANIMATIONS.duration.sidebar`) with `motion-reduce:transition-none` support.
 * - Full WCAG 2.1 AA compliant keyboard focus rings, ARIA landmarks, `aria-expanded`, and `aria-current="page"`.
 */
export function Sidebar() {
  const { isCollapsed, toggleCollapsed } = useSidebarStore();
  const { user, activeOrg } = useAuth();

  const displayName = user?.full_name || (user?.email ? user.email.split("@")[0] : null);
  const displayEmail = user?.email || null;
  const orgName = activeOrg?.name || "Enterprise Workspace";

  // Phase 7: Ctrl+B Keyboard Shortcut Listener with Input Guard & Responsive Guard
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "b" || e.key === "B")) {
        // 1. INPUT GUARD: Ignore shortcut if focus is in input, textarea, select, or contenteditable
        const target = e.target as HTMLElement | null;
        if (target) {
          const tagName = target.tagName.toLowerCase();
          const isInput =
            tagName === "input" ||
            tagName === "textarea" ||
            tagName === "select";
          const isEditable =
            target.isContentEditable ||
            target.getAttribute("contenteditable") === "true";
          if (isInput || isEditable) {
            return;
          }
        }

        // 2. RESPONSIVE GUARD: Only toggle on Desktop (>= 1280px)
        if (typeof window !== "undefined" && window.innerWidth < 1280) {
          return;
        }

        e.preventDefault();
        toggleCollapsed();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [toggleCollapsed]);

  return (
    <aside
      aria-label="Sidebar Navigation"
      className={`hidden md:flex flex-col shrink-0 h-screen border-r p-3 select-none transition-all motion-reduce:transition-none w-[80px] ${
        isCollapsed ? "xl:w-[80px]" : "xl:w-[280px]"
      }`}
      style={{
        backgroundColor: COLORS.background.dark,
        borderColor: COLORS.border.dark,
        transitionDuration: ANIMATIONS.duration.sidebar,
        transitionTimingFunction: ANIMATIONS.easing.easeInOut,
      }}
      data-sidebar-expanded-width={LAYOUT.SIDEBAR_EXPANDED_WIDTH}
      data-sidebar-collapsed-width={LAYOUT.SIDEBAR_COLLAPSED_WIDTH}
      data-is-collapsed={isCollapsed}
    >
      <div className="flex flex-col flex-1 h-full min-h-0 space-y-2">
        {/* 1. SidebarHeader */}
        <SidebarHeader />

        {/* 2. WorkspaceSection */}
        <WorkspaceSection />

        {/* 3. SidebarNavigation */}
        <SidebarNavigation />

        {/* 4. Authenticated Session Footer */}
        <div
          data-testid="sidebar-footer-session"
          className="flex items-center gap-2.5 h-12 px-2.5 rounded-lg bg-zinc-950/60 border border-zinc-800/80 shrink-0 mt-auto text-xs font-mono select-none"
        >
          <div className="flex items-center justify-center w-7 h-7 rounded bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 font-bold text-xs shrink-0">
            {displayName ? displayName.slice(0, 2).toUpperCase() : "RG"}
          </div>
          <div className={isCollapsed ? "hidden" : "hidden xl:flex flex-col min-w-0 flex-1"}>
            <span className="text-zinc-200 font-semibold truncate leading-tight">
              {displayName || "Enterprise User"}
            </span>
            <span className="text-[10px] text-zinc-500 truncate leading-tight">
              {displayEmail || orgName}
            </span>
          </div>
        </div>
      </div>
    </aside>
  );
}
