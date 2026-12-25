"use client";

import React, { useEffect } from "react";
import { useDashboardStore } from "@/stores/dashboard-store";
import type { DashboardEnvironmentFilter } from "@/types/dashboard";

/**
 * DashboardHeader Component - Sprint F5.1
 * 
 * Provides environment filtering, auto-refresh rate selection, manual refresh controls,
 * and last updated timestamp display for the operational overview dashboard.
 */
export function DashboardHeader() {
  const {
    environmentFilter,
    refreshIntervalMs,
    isRefreshing,
    lastUpdated,
    setEnvironmentFilter,
    setRefreshInterval,
    triggerRefresh,
  } = useDashboardStore();

  // Auto-refresh lifecycle timer with proper cleanup
  useEffect(() => {
    if (refreshIntervalMs <= 0) return;

    const timer = setInterval(() => {
      triggerRefresh();
    }, refreshIntervalMs);

    return () => clearInterval(timer);
  }, [refreshIntervalMs, triggerRefresh]);

  const [isTriggering, setIsTriggering] = React.useState(false);
  const [outageStatus, setOutageStatus] = React.useState<string | null>(null);
  const [showDebugTrigger, setShowDebugTrigger] = React.useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("debug") === "true" || localStorage.getItem("rg_debug_mode") === "true") {
        setShowDebugTrigger(true);
      }
    }
  }, []);

  const handleTriggerDemoOutage = async () => {
    try {
      setIsTriggering(true);
      setOutageStatus("Seeding demo env...");
      const { seedDemoEnvironment, triggerOutageTelemetry } = await import(
        "@/services/adapters/telemetry-adapter"
      );
      const seed = await seedDemoEnvironment();
      setOutageStatus("Ingesting failure telemetry...");
      await triggerOutageTelemetry(seed);
      setOutageStatus("Outage Active!");
      triggerRefresh();
      setTimeout(() => setOutageStatus(null), 3000);
    } catch (err: any) {
      setOutageStatus(err.message || "Trigger Failed");
      setTimeout(() => setOutageStatus(null), 3000);
    } finally {
      setIsTriggering(false);
    }
  };

  const formattedTime = lastUpdated ? lastUpdated.toLocaleTimeString() : "--:--:--";

  return (
    <header
      role="region"
      aria-label="Dashboard Control Header"
      className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 pb-2 border-b border-zinc-800/60"
    >
      {/* Title Area */}
      <div>
        <h1 className="text-xl md:text-2xl font-bold tracking-tight text-zinc-100 font-mono">
          Operational Overview
        </h1>
        <p className="text-xs text-zinc-400 mt-0.5">
          Real-time incident intelligence, system health score &amp; telemetry metrics
        </p>
      </div>

      {/* Controls Area */}
      <div className="flex flex-wrap items-center gap-2 md:gap-3">
        {/* Presenter 1-Click Trigger Outage Action (Hidden from normal view; enabled via ?debug=true) */}
        {showDebugTrigger && (
          <button
            type="button"
            onClick={handleTriggerDemoOutage}
            disabled={isTriggering}
            aria-label="Trigger Demo Outage Scenario"
            className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-red-950/80 hover:bg-red-900 border border-red-800 text-red-200 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-1 focus:ring-offset-zinc-950 disabled:opacity-50 cursor-pointer shadow-sm shadow-red-950/50"
          >
            <svg
              className={`w-3.5 h-3.5 ${isTriggering ? "animate-pulse text-red-400" : "text-red-400"}`}
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
              />
            </svg>
            <span>{isTriggering ? "Triggering Outage..." : outageStatus || "Trigger Demo Outage"}</span>
          </button>
        )}

        {/* Environment Filter Selector */}
        <div className="flex items-center space-x-1.5 bg-zinc-900 border border-zinc-800 rounded-lg px-2.5 py-1 text-xs">
          <label htmlFor="env-filter" className="text-zinc-400 font-medium shrink-0">
            Env:
          </label>
          <select
            id="env-filter"
            aria-label="Filter Metrics by Environment"
            value={environmentFilter}
            onChange={(e) => setEnvironmentFilter(e.target.value as DashboardEnvironmentFilter)}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded"
          >
            <option value="all" className="bg-zinc-900 text-zinc-100">All Environments</option>
            <option value="production" className="bg-zinc-900 text-zinc-100">Production</option>
            <option value="staging" className="bg-zinc-900 text-zinc-100">Staging</option>
          </select>
        </div>

        {/* Auto-Refresh Rate Selector */}
        <div className="flex items-center space-x-1.5 bg-zinc-900 border border-zinc-800 rounded-lg px-2.5 py-1 text-xs">
          <label htmlFor="refresh-interval" className="text-zinc-400 font-medium shrink-0">
            Auto-Refresh:
          </label>
          <select
            id="refresh-interval"
            aria-label="Select Auto Refresh Interval"
            value={refreshIntervalMs}
            onChange={(e) => setRefreshInterval(Number(e.target.value))}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded"
          >
            <option value={10000} className="bg-zinc-900 text-zinc-100">10s</option>
            <option value={30000} className="bg-zinc-900 text-zinc-100">30s</option>
            <option value={60000} className="bg-zinc-900 text-zinc-100">60s</option>
            <option value={0} className="bg-zinc-900 text-zinc-100">Off</option>
          </select>
        </div>

        {/* Manual Refresh Button */}
        <button
          type="button"
          onClick={() => triggerRefresh()}
          disabled={isRefreshing}
          aria-label="Refresh Dashboard Metrics"
          className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-medium transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 disabled:opacity-50 cursor-pointer"
        >
          <svg
            className={`w-3.5 h-3.5 ${isRefreshing ? "animate-spin text-cyan-400" : "text-zinc-400"}`}
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
            />
          </svg>
          <span>{isRefreshing ? "Refreshing..." : "Refresh"}</span>
        </button>

        {/* Last Updated Timestamp */}
        <span className="text-[11px] font-mono text-zinc-500 hidden sm:inline-block">
          Updated: {formattedTime}
        </span>
      </div>
    </header>
  );
}
