"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAVIGATION_ITEMS } from "@/constants/navigation";
import { resolveBreadcrumbs } from "@/utils/breadcrumbs";
import { BreadcrumbLink } from "./breadcrumb/BreadcrumbLink";
import { BreadcrumbSeparator } from "./breadcrumb/BreadcrumbSeparator";
import { BreadcrumbCurrent } from "./breadcrumb/BreadcrumbCurrent";
import { COLORS } from "@/styles/colors";

/**
 * BreadcrumbNavigation Component - Sprint F2.3 Phase 2
 * 
 * Container component responsible for reading current pathname via `usePathname()`,
 * resolving path models deterministically via `resolveBreadcrumbs()`, and rendering
 * responsive Desktop, Tablet ellipsis, and Mobile parent back-link presentations.
 * 
 * Accessibility & Semantics:
 * - `<nav aria-label="Breadcrumb Navigation">`
 * - `<ol>` ordered list for screen reader hierarchy
 * - `aria-current="page"` on non-clickable active leaf
 * - Cyan focus ring on interactive parent links
 */
export function BreadcrumbNavigation() {
  const pathname = usePathname();
  const items = resolveBreadcrumbs(pathname, NAVIGATION_ITEMS);

  if (!items || items.length === 0) {
    return null;
  }

  const parentItem = items.length > 1 ? items[items.length - 2] : null;

  return (
    <nav aria-label="Breadcrumb Navigation" className="flex items-center min-w-0">
      {/* 1. Desktop Layout (>= 1280px): Full Breadcrumb Hierarchy (Max Depth 4) */}
      <ol className="hidden xl:flex items-center space-x-1 min-w-0">
        {items.map((item, index) => {
          const isLast = index === items.length - 1;
          return (
            <li key={item.id + "-" + index} className="flex items-center space-x-1 min-w-0">
              {index > 0 && <BreadcrumbSeparator />}
              {isLast ? (
                <BreadcrumbCurrent>{item.title}</BreadcrumbCurrent>
              ) : (
                <BreadcrumbLink href={item.href}>{item.title}</BreadcrumbLink>
              )}
            </li>
          );
        })}
      </ol>

      {/* 2. Tablet Layout (768px - 1279px): Middle Ellipsis Truncation */}
      <ol className="hidden md:flex xl:hidden items-center space-x-1 min-w-0">
        {items.length <= 2 ? (
          items.map((item, index) => {
            const isLast = index === items.length - 1;
            return (
              <li key={"tab-" + item.id + "-" + index} className="flex items-center space-x-1 min-w-0">
                {index > 0 && <BreadcrumbSeparator />}
                {isLast ? (
                  <BreadcrumbCurrent>{item.title}</BreadcrumbCurrent>
                ) : (
                  <BreadcrumbLink href={item.href}>{item.title}</BreadcrumbLink>
                )}
              </li>
            );
          })
        ) : (
          <>
            {/* Root Breadcrumb (e.g. Dashboard) */}
            <li className="flex items-center space-x-1 min-w-0">
              <BreadcrumbLink href={items[0].href}>{items[0].title}</BreadcrumbLink>
            </li>

            <BreadcrumbSeparator />

            {/* Middle Ellipsis Placeholder */}
            <li className="flex items-center space-x-1 min-w-0">
              <span
                className="text-xs font-mono px-1 py-0.5 select-none"
                style={{ color: COLORS.text.muted.dark }}
                aria-hidden="true"
              >
                ...
              </span>
            </li>

            <BreadcrumbSeparator />

            {/* Active Leaf Breadcrumb */}
            <li className="flex items-center space-x-1 min-w-0">
              <BreadcrumbCurrent>{items[items.length - 1].title}</BreadcrumbCurrent>
            </li>
          </>
        )}
      </ol>

      {/* 3. Mobile Layout (< 768px): Immediate Parent Back Link or Root Label */}
      <div className="md:hidden flex items-center min-w-0">
        {parentItem ? (
          <Link
            href={parentItem.href}
            aria-label={`Back to ${parentItem.title}`}
            className="flex items-center space-x-1.5 text-xs font-medium transition-colors hover:text-cyan-300 outline-none focus:ring-2 focus:ring-cyan-500 rounded px-1 py-0.5"
            style={{ color: COLORS.primary.DEFAULT }}
          >
            <span aria-hidden="true">←</span>
            <span className="truncate max-w-[140px]">{parentItem.title}</span>
          </Link>
        ) : (
          <span
            className="text-xs font-semibold truncate px-1 py-0.5"
            style={{ color: COLORS.text.primary.dark }}
          >
            {items[0].title}
          </span>
        )}
      </div>
    </nav>
  );
}
