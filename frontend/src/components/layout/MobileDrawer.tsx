"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
  SheetClose,
} from "@/components/ui/sheet";
import { useMobileDrawerStore } from "@/stores/mobile-drawer-store";
import { NAVIGATION_ITEMS, type NavItem } from "@/constants/navigation";
import { getActiveNavItemId } from "@/utils/navigation";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";
import { LAYOUT } from "@/constants/layout";
import { ANIMATION_DURATION } from "@/styles/animations";
import { Shield } from "lucide-react";

/**
 * MobileDrawer Component - Sprint F2.4
 * 
 * Renders the slide-over mobile navigation drawer for viewports < 768px.
 * 
 * Features:
 * - Controlled by `useMobileDrawerStore` (`<Sheet open={isOpen} onOpenChange={setOpen}>`).
 * - Width matches `LAYOUT.SIDEBAR_EXPANDED_WIDTH` contract (280px).
 * - Sourced strictly from `NAVIGATION_ITEMS` and `getActiveNavItemId` (single source of truth).
 * - Auto-closes on link click, backdrop click, close button, `Escape` key, or resize >= 768px.
 * - Handles focus trapping, body scroll locking, and focus restoration to `MobileMenuTrigger`.
 */
export function MobileDrawer() {
  const pathname = usePathname() || "";
  const activeItemId = getActiveNavItemId(pathname, NAVIGATION_ITEMS);
  const { isOpen, setOpen, closeDrawer } = useMobileDrawerStore();

  // Resize Listener Guard: Auto-close drawer when viewport expands to >= 768px
  useEffect(() => {
    const handleResize = () => {
      if (window.innerWidth >= 768) {
        closeDrawer();
      }
    };

    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [closeDrawer]);

  // Filter items by section from single source of truth
  const mainItems = NAVIGATION_ITEMS.filter(
    (item) => !item.section || item.section === "main"
  );
  const intelligenceItems = NAVIGATION_ITEMS.filter(
    (item) => item.section === "intelligence"
  );
  const systemItems = NAVIGATION_ITEMS.filter(
    (item) => item.section === "system"
  );

  const renderSection = (sectionTitle: string, items: NavItem[]) => {
    if (!items || items.length === 0) return null;

    return (
      <div key={sectionTitle} className="space-y-1 my-3">
        {/* Section Header Title */}
        <div className="px-3 py-1">
          <span
            className="text-[10px] font-semibold tracking-wider uppercase font-mono"
            style={{ color: COLORS.text.muted.dark }}
          >
            {sectionTitle}
          </span>
        </div>

        {/* Section Navigation Items */}
        <div className="space-y-0.5">
          {items.map((item) => {
            const isActive = item.id === activeItemId;
            const IconComponent =
              item.icon && ICONS[item.icon] ? ICONS[item.icon] : ICONS.help;
            const displayTitle = item.title || item.id || "Untitled";

            const textColor = isActive
              ? COLORS.primary.DEFAULT
              : COLORS.text.secondary.dark;
            const bgColor = isActive ? "rgba(6, 182, 212, 0.10)" : "transparent";

            const linkContent = (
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

                {/* Title Label */}
                <span
                  className="text-xs font-medium truncate flex-1 min-w-0"
                  style={{ color: textColor }}
                >
                  {displayTitle}
                </span>

                {/* Metadata Badge */}
                {item.badge && (
                  <span
                    className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold tracking-wider uppercase shrink-0"
                    style={{
                      backgroundColor: isActive
                        ? "rgba(6, 182, 212, 0.25)"
                        : "rgba(6, 182, 212, 0.15)",
                      color: COLORS.primary.DEFAULT,
                    }}
                  >
                    {item.badge}
                  </span>
                )}
              </>
            );

            const sharedClasses =
              "relative flex items-center space-x-3 px-3 py-2.5 rounded-lg transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950";

            const ariaAttributes = isActive
              ? { "aria-current": "page" as const }
              : {};

            if (item.isExternal) {
              return (
                <a
                  key={item.id}
                  href={item.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={closeDrawer}
                  className={`${sharedClasses} hover:bg-white/5`}
                  style={{
                    backgroundColor: bgColor,
                    color: textColor,
                  }}
                  {...ariaAttributes}
                >
                  {linkContent}
                </a>
              );
            }

            return (
              <Link
                key={item.id}
                href={item.href}
                onClick={closeDrawer}
                className={`${sharedClasses} hover:bg-white/5`}
                style={{
                  backgroundColor: bgColor,
                  color: textColor,
                }}
                {...ariaAttributes}
              >
                {linkContent}
              </Link>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <Sheet open={isOpen} onOpenChange={setOpen}>
      <SheetContent
        side="left"
        id="mobile-navigation-drawer"
        className="w-[280px] sm:w-[280px] bg-zinc-950 border-r border-zinc-800 text-zinc-100 p-0 flex flex-col focus:outline-none"
        style={{
          width: `${LAYOUT.SIDEBAR_EXPANDED_WIDTH}px`,
          transitionDuration: ANIMATION_DURATION.sidebar,
        }}
      >
        {/* Visually Hidden Accessible Titles */}
        <SheetHeader className="sr-only">
          <SheetTitle>Mobile Navigation Menu</SheetTitle>
          <SheetDescription>
            Access system features and navigation links for RootGuard Enterprise.
          </SheetDescription>
        </SheetHeader>

        {/* Mobile Header Branding */}
        <div className="flex items-center justify-between h-16 px-4 border-b border-zinc-800 shrink-0">
          <div className="flex items-center space-x-3">
            {/* Brand Logo Badge */}
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-bold shadow-md shadow-cyan-500/20 shrink-0">
              <Shield className="w-4 h-4" />
            </div>

            {/* Brand Title & Subtitle */}
            <div className="flex flex-col">
              <span className="text-sm font-bold tracking-tight text-zinc-100 leading-tight">
                RootGuard
              </span>
              <span className="text-[10px] text-cyan-400 font-medium tracking-wider uppercase leading-tight">
                Enterprise
              </span>
            </div>
          </div>

          {/* Accessible Close Button */}
          <SheetClose className="w-8 h-8 rounded-lg flex items-center justify-center text-zinc-400 hover:text-zinc-100 hover:bg-white/5 transition-colors outline-none focus:ring-2 focus:ring-cyan-500">
            <span className="sr-only">Close mobile navigation menu</span>
          </SheetClose>
        </div>

        {/* Scrollable Navigation List */}
        <nav
          aria-label="Mobile Navigation"
          className="flex-1 overflow-y-auto overflow-x-hidden space-y-1 p-3"
        >
          {renderSection("MAIN", mainItems)}
          {renderSection("INTELLIGENCE", intelligenceItems)}
          {renderSection("SYSTEM", systemItems)}
        </nav>
      </SheetContent>
    </Sheet>
  );
}
