"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { NAVIGATION_ITEMS, type NavItem } from "@/constants/navigation";
import { COLORS } from "@/styles/colors";
import { getActiveNavItemId } from "@/utils/navigation";
import { useSidebarStore } from "@/stores/sidebar-store";
import { NavigationItem } from "./NavigationItem";

/**
 * SidebarNavigation Component - Sprint F2.2 Phase 5
 * 
 * Groups and renders navigation items with active route detection (`usePathname`)
 * and collapse presentation state (`useSidebarStore`).
 */
export function SidebarNavigation() {
  const pathname = usePathname() || "";
  const activeItemId = getActiveNavItemId(pathname, NAVIGATION_ITEMS);
  const { isCollapsed } = useSidebarStore();

  // Group navigation items by section dynamically from source of truth
  const mainItems = NAVIGATION_ITEMS.filter(
    (item) => !item.section || item.section === "main"
  );
  const intelligenceItems = NAVIGATION_ITEMS.filter(
    (item) => item.section === "intelligence"
  );
  const systemItems = NAVIGATION_ITEMS.filter(
    (item) => item.section === "system"
  );

  const renderSection = (title: string, items: NavItem[]) => {
    if (!items || items.length === 0) return null;

    return (
      <div key={title} className="space-y-1 my-3">
        {/* Section Header Title */}
        <div className="px-3 py-1">
          {/* Desktop Heading Label (Visible when expanded) */}
          {!isCollapsed && (
            <span
              className="hidden xl:block text-[10px] font-semibold tracking-wider uppercase font-mono"
              style={{ color: COLORS.text.muted.dark }}
            >
              {title}
            </span>
          )}

          {/* Divider Line (Visible when collapsed or on tablet) */}
          {(isCollapsed || true) && (
            <div
              className={`${isCollapsed ? "block" : "xl:hidden block"} w-full h-[1px] my-1`}
              style={{ backgroundColor: COLORS.border.dark }}
              aria-hidden="true"
            />
          )}
        </div>

        {/* Section Navigation Items */}
        <div className="space-y-0.5">
          {items.map((item) => (
            <NavigationItem
              key={item.id}
              item={item}
              isActive={item.id === activeItemId}
            />
          ))}
        </div>
      </div>
    );
  };

  return (
    <nav
      aria-label="Main Navigation"
      className="flex-1 overflow-y-auto overflow-x-hidden space-y-1 py-1 pr-0.5"
    >
      {renderSection("MAIN", mainItems)}
      {renderSection("INTELLIGENCE", intelligenceItems)}
      {renderSection("SYSTEM", systemItems)}
    </nav>
  );
}
