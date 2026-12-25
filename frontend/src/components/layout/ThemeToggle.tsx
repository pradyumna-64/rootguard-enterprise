"use client";

import React, { useEffect, useState } from "react";
import { useTheme } from "next-themes";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";

/**
 * ThemeToggle Component - Sprint F2.3 Phase 4
 * 
 * Provides dark/light mode theme toggling using `next-themes` as the single source of truth.
 * 
 * Requirements:
 * - Uses `next-themes` `useTheme()` hook
 * - Toggles strictly between "dark" and "light"
 * - Hydration-safe `mounted` guard to prevent SSR/CSR HTML mismatch
 * - Preserves identical dimensions before and after hydration (36x36 desktop/tablet, 32x32 mobile)
 * - Renders `ICONS.sun` when dark ("Switch to light theme") and `ICONS.moon` when light ("Switch to dark theme")
 * - Icons aria-hidden="true", button receives Cyan keyboard focus ring
 * - ZERO Zustand theme stores, ZERO manual localStorage implementation
 */
export function ThemeToggle() {
  const [mounted, setMounted] = useState(false);
  const { theme, setTheme, resolvedTheme } = useTheme();

  useEffect(() => {
    setMounted(true);
  }, []);

  const SunIcon = ICONS.sun;
  const MoonIcon = ICONS.moon;

  const currentTheme = resolvedTheme || theme || "dark";
  const isDark = currentTheme === "dark";

  const toggleTheme = () => {
    setTheme(isDark ? "light" : "dark");
  };

  const baseClasses =
    "relative inline-flex items-center justify-center transition-colors group outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 rounded-lg bg-white/5 border border-zinc-800 hover:border-zinc-700 select-none shrink-0";

  const sizeClasses = "w-8 h-8 md:w-9 md:h-9";

  // 1. Pre-Hydration Placeholder: Identical dimensions, aria-hidden, no icon rendering
  if (!mounted) {
    return (
      <button
        type="button"
        aria-hidden="true"
        disabled
        tabIndex={-1}
        className={`${baseClasses} ${sizeClasses}`}
        style={{ borderColor: COLORS.border.dark }}
      >
        <span className="w-4 h-4 rounded-full opacity-0" aria-hidden="true" />
      </button>
    );
  }

  const actionLabel = isDark ? "Switch to light theme" : "Switch to dark theme";

  // 2. Post-Hydration Real Component
  return (
    <button
      type="button"
      aria-label={actionLabel}
      onClick={toggleTheme}
      className={`${baseClasses} ${sizeClasses}`}
      style={{ borderColor: COLORS.border.dark }}
    >
      <span
        className="flex items-center justify-center shrink-0 w-4 h-4 transition-colors group-hover:text-cyan-400"
        style={{ color: COLORS.text.muted.dark }}
        aria-hidden="true"
      >
        {isDark ? (
          <SunIcon className="w-4 h-4" />
        ) : (
          <MoonIcon className="w-4 h-4" />
        )}
      </span>
    </button>
  );
}
