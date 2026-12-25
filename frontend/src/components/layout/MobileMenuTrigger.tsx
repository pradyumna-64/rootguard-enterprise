"use client";

import React from "react";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";
import { useMobileDrawerStore } from "@/stores/mobile-drawer-store";

/**
 * MobileMenuTrigger Component - Sprint F2.4 Integration
 * 
 * Renders the accessible mobile navigation hamburger trigger button in the Topbar header,
 * bound to `useMobileDrawerStore`.
 * 
 * Responsive Rules:
 * - < 768px (Mobile): Visible (`flex`)
 * - >= 768px (Tablet/Desktop): Hidden (`md:hidden`)
 */
export function MobileMenuTrigger() {
  const { isOpen, openDrawer } = useMobileDrawerStore();
  const MenuIcon = ICONS.menu;

  return (
    <button
      type="button"
      aria-label="Open mobile navigation"
      aria-expanded={isOpen}
      aria-controls="mobile-navigation-drawer"
      onClick={openDrawer}
      className="flex md:hidden items-center justify-center w-8 h-8 rounded-lg bg-white/5 border border-zinc-800 hover:border-zinc-700 transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0 cursor-pointer"
      style={{
        borderColor: COLORS.border.dark,
      }}
    >
      <span
        className="flex items-center justify-center shrink-0 w-4 h-4 transition-colors"
        style={{ color: COLORS.text.muted.dark }}
        aria-hidden="true"
      >
        <MenuIcon className="w-4 h-4" />
      </span>
    </button>
  );
}
