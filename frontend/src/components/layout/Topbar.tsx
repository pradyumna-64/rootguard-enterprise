import React from "react";
import { LAYOUT } from "@/constants/layout";
import { COLORS } from "@/styles/colors";
import { MobileMenuTrigger } from "./MobileMenuTrigger";
import { BreadcrumbNavigation } from "./BreadcrumbNavigation";
import { GlobalSearchTrigger } from "./GlobalSearchTrigger";
import { TopbarActions } from "./TopbarActions";

/**
 * Enterprise Topbar - Phase 6 Mobile Menu Trigger Integration
 * 
 * Provides the persistent header frame for the application layout shell (`64px` height).
 * 
 * Layout Components:
 * - MobileMenuTrigger (Real Phase 6 Component - flex md:hidden)
 * - BreadcrumbNavigation (Real Phase 2 Component)
 * - GlobalSearchTrigger (Real Phase 3 Component)
 * - TopbarActions (Real Phase 4 & 5 Component Container)
 */
export function Topbar() {
  return (
    <header
      role="banner"
      aria-label="Application Topbar"
      className="flex items-center justify-between h-16 shrink-0 px-4 border-b select-none transition-all z-20"
      style={{
        height: `${LAYOUT.TOPBAR_HEIGHT}px`,
        backgroundColor: COLORS.background.dark,
        borderColor: COLORS.border.dark,
      }}
      data-topbar-height={LAYOUT.TOPBAR_HEIGHT}
      data-topbar-search-width={LAYOUT.TOPBAR_SEARCH_WIDTH}
    >
      {/* Left Column: Mobile Menu Trigger & Breadcrumb Navigation */}
      <div className="flex items-center space-x-3 min-w-0 flex-1 mr-4">
        {/* 1. MobileMenuTrigger Component (Phase 6 Real Component) */}
        <MobileMenuTrigger />

        {/* 2. BreadcrumbNavigation Component (Phase 2 Real Component) */}
        <BreadcrumbNavigation />
      </div>

      {/* Center Column: GlobalSearchTrigger Component (Phase 3 Real Component) */}
      <GlobalSearchTrigger />

      {/* Right Column: TopbarActions Component (Phase 4 Real Component) */}
      <TopbarActions />
    </header>
  );
}
