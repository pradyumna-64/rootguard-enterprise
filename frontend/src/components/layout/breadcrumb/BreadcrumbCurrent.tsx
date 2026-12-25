import React from "react";
import { COLORS } from "@/styles/colors";

export interface BreadcrumbCurrentProps {
  children: React.ReactNode;
}

/**
 * BreadcrumbCurrent Component - Phase 2
 * Renders non-clickable active final leaf segment with aria-current="page".
 */
export function BreadcrumbCurrent({ children }: BreadcrumbCurrentProps) {
  return (
    <span
      aria-current="page"
      className="text-xs font-semibold truncate max-w-[140px] md:max-w-[180px] px-1 py-0.5"
      style={{ color: COLORS.text.primary.dark }}
    >
      {children}
    </span>
  );
}
