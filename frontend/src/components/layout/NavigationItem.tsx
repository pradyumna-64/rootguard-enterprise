"use client";

import React from "react";
import Link from "next/link";
import type { NavItem } from "@/constants/navigation";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";
import { useSidebarStore } from "@/stores/sidebar-store";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

export interface NavigationItemProps {
  item: NavItem;
  isActive?: boolean;
}

/**
 * NavigationItem Component - Sprint F2.2 Phase 7
 * 
 * Renders an individual navigation link element with icon, title label, metadata badge,
 * hover/focus feedback, active state presentation, and Radix Tooltip bindings for collapsed mode.
 * 
 * Phase 7 Accessibility & Tooltips:
 * - Active route styling (`COLORS.primary.DEFAULT`, `rgba(6, 182, 212, 0.10)`) and 2px left accent bar.
 * - Exposes `aria-current="page"` ONLY when active.
 * - Integrates Radix `Tooltip` (`TooltipTrigger asChild`) for compact/collapsed presentation.
 * - Keeps `<Link>` / `<a>` as the sole interactive element for keyboard focus and screen readers.
 */
export function NavigationItem({ item, isActive = false }: NavigationItemProps) {
  const { isCollapsed } = useSidebarStore();

  // Graceful Error Handling for Missing Icon or Title
  const IconComponent = (item.icon && ICONS[item.icon]) ? ICONS[item.icon] : ICONS.help;
  const displayTitle = item.title || item.id || "Untitled";

  const textColor = isActive ? COLORS.primary.DEFAULT : COLORS.text.secondary.dark;
  const bgColor = isActive ? "rgba(6, 182, 212, 0.10)" : "transparent";

  const content = (
    <>
      {/* Active Left Indicator Bar */}
      {isActive && (
        <span
          className="absolute left-0 top-1.5 bottom-1.5 w-1 rounded-r"
          style={{ backgroundColor: COLORS.primary.DEFAULT }}
          aria-hidden="true"
        />
      )}

      {/* Icon Container */}
      <span
        className="flex items-center justify-center shrink-0 w-6 h-6 transition-colors"
        style={{ color: textColor }}
        aria-hidden="true"
      >
        <IconComponent className="w-4 h-4" />
      </span>

      {/* Title Label (Desktop Expanded Only) */}
      {!isCollapsed && (
        <span
          className="hidden xl:inline text-xs font-medium truncate flex-1 min-w-0"
          style={{ color: textColor }}
        >
          {displayTitle}
        </span>
      )}

      {/* Metadata Badge (Desktop Expanded Only) */}
      {!isCollapsed && item.badge && (
        <span
          className="hidden xl:inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold tracking-wider uppercase shrink-0"
          style={{
            backgroundColor: isActive ? "rgba(6, 182, 212, 0.25)" : "rgba(6, 182, 212, 0.15)",
            color: COLORS.primary.DEFAULT,
          }}
        >
          {item.badge}
        </span>
      )}

      {/* Accessible Screen Reader Text for Icon-Only View */}
      <span className={isCollapsed ? "sr-only" : "sr-only xl:hidden"}>
        {displayTitle}
      </span>
    </>
  );

  const sharedClasses =
    "relative flex items-center justify-center xl:justify-start space-x-0 xl:space-x-3 px-3 py-2 rounded-lg transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950";

  const ariaAttributes = isActive ? { "aria-current": "page" as const } : {};

  const linkElement = item.isExternal ? (
    <a
      href={item.href}
      target="_blank"
      rel="noopener noreferrer"
      className={`${sharedClasses} hover:bg-white/5`}
      style={{
        backgroundColor: bgColor,
        color: textColor,
      }}
      {...ariaAttributes}
    >
      {content}
    </a>
  ) : (
    <Link
      href={item.href}
      className={`${sharedClasses} hover:bg-white/5`}
      style={{
        backgroundColor: bgColor,
        color: textColor,
      }}
      {...ariaAttributes}
    >
      {content}
    </Link>
  );

  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>{linkElement}</TooltipTrigger>
        <TooltipContent
          side="right"
          sideOffset={12}
          className={cn(
            "bg-zinc-900 border-zinc-800 text-zinc-100 text-xs shadow-lg",
            !isCollapsed && "xl:hidden"
          )}
        >
          {displayTitle} {item.badge ? `(${item.badge})` : ""}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
