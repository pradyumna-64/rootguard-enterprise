"use client";

import React from "react";

export interface ApiConnectionStatusBadgeProps {
  isLiveBackend: boolean;
  className?: string;
  labelOverride?: string;
}

/**
 * ApiConnectionStatusBadge — Reusable API Connection Status Component (F5.7)
 *
 * Clearly indicates whether data on integrated pages is sourced from a live FastAPI backend
 * or transparently using deterministic in-memory seed data.
 * Does NOT modify frozen frame components (AppShell/Topbar).
 */
export function ApiConnectionStatusBadge({
  isLiveBackend,
  className = "",
  labelOverride,
}: ApiConnectionStatusBadgeProps) {
  if (isLiveBackend) {
    return (
      <span
        aria-label="API Status: Connected to Live FastAPI Backend"
        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-[10px] font-mono font-bold uppercase tracking-wider ${className}`}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
        {labelOverride || "LIVE API"}
      </span>
    );
  }

  return (
    <span
      aria-label="API Status: Deterministic Seed Fallback Active"
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 text-[10px] font-mono font-semibold uppercase tracking-wider ${className}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-cyan-400" />
      {labelOverride || "SEED FALLBACK"}
    </span>
  );
}
