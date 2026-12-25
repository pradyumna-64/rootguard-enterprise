"use client";

import React from "react";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";
import { useSidebarStore } from "@/stores/sidebar-store";

export interface WorkspaceSectionProps {
  /** Organization or workspace name */
  organizationName?: string;
  /** Environment indicator badge */
  environment?: "PROD" | "STAGING" | "DEV" | string;
}

/**
 * WorkspaceSection Component - Sprint F2.2 Phase 5
 * 
 * Displays tenant identity and environment context, adapting presentation to
 * expanded/collapsed sidebar state.
 */
export function WorkspaceSection({
  organizationName = "RootGuard Enterprise",
  environment = "PROD",
}: WorkspaceSectionProps) {
  const { isCollapsed } = useSidebarStore();

  // Graceful Fallback Handling
  const displayOrgName = (organizationName && organizationName.trim()) 
    ? organizationName 
    : "Default Organization";
  const displayEnv = (environment && environment.trim()) 
    ? environment.toUpperCase() 
    : "PROD";

  const ChevronIcon = ICONS.chevronRight;

  return (
    <div
      aria-label={`Workspace: ${displayOrgName}, Environment: ${displayEnv}`}
      className="flex items-center justify-between h-12 px-2.5 rounded-lg border my-2 select-none transition-all"
      style={{
        backgroundColor: COLORS.surface.dark,
        borderColor: COLORS.border.dark,
      }}
    >
      {/* Expanded Desktop Workspace Info */}
      {!isCollapsed && (
        <div className="hidden xl:flex items-center space-x-2.5 min-w-0 flex-1 mr-2">
          {/* Environment Status Dot */}
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{
              backgroundColor:
                displayEnv === "PROD"
                  ? COLORS.status.info
                  : displayEnv === "STAGING"
                  ? COLORS.status.warning
                  : COLORS.status.success,
            }}
            aria-hidden="true"
          />

          {/* Truncated Organization Name & Environment Tag */}
          <div className="flex flex-col min-w-0 flex-1">
            <span
              className="text-xs font-medium truncate"
              style={{ color: COLORS.text.primary.dark }}
              title={displayOrgName}
            >
              {displayOrgName}
            </span>
            <span
              className="text-[10px] font-mono tracking-wider"
              style={{ color: COLORS.text.muted.dark }}
            >
              {displayEnv}
            </span>
          </div>
        </div>
      )}

      {/* Compact Environment Dot (Tablet or Collapsed Desktop) */}
      {(isCollapsed || true) && (
        <div className={`${isCollapsed ? "flex" : "xl:hidden flex"} items-center justify-center w-full`}>
          <span
            className="w-2.5 h-2.5 rounded-full shrink-0"
            style={{
              backgroundColor:
                displayEnv === "PROD"
                  ? COLORS.status.info
                  : displayEnv === "STAGING"
                  ? COLORS.status.warning
                  : COLORS.status.success,
            }}
            title={`Environment: ${displayEnv}`}
            aria-label={`Environment: ${displayEnv}`}
          />
        </div>
      )}

      {/* Reserved Workspace Switcher Interaction Slot (Expanded Desktop Only) */}
      {!isCollapsed && (
        <div
          data-testid="workspace-switcher-slot"
          className="hidden xl:flex items-center justify-center shrink-0 text-xs"
          style={{ color: COLORS.text.muted.dark }}
          aria-hidden="true"
        >
          <ChevronIcon className="w-3.5 h-3.5 opacity-60 rotate-90" />
        </div>
      )}
    </div>
  );
}
