import React from "react";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";

/**
 * BreadcrumbSeparator Component - Phase 2
 * Renders visual chevron divider using ICONS.chevronRight with aria-hidden="true".
 */
export function BreadcrumbSeparator() {
  const ChevronIcon = ICONS.chevronRight;
  return (
    <span
      className="flex items-center justify-center shrink-0 w-3.5 h-3.5 select-none"
      style={{ color: COLORS.text.muted.dark }}
      aria-hidden="true"
    >
      <ChevronIcon className="w-3 h-3" />
    </span>
  );
}
