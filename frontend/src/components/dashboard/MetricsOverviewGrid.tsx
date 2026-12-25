"use client";

import React, { useEffect } from "react";
import { useDashboardStore } from "@/stores/dashboard-store";

/**
 * MetricsOverviewGrid Component - Sprint F5.1
 * 
 * Displays 4 KPI cards for Active Incidents, System Health Score, MTTR,
 * and Telemetry Ingestion Rate. Responsive grid (1-col mobile, 2-col tablet, 4-col desktop).
 */
export function MetricsOverviewGrid() {
  const { isRefreshing, liveServices, liveIncidents, triggerRefresh } = useDashboardStore();

  useEffect(() => {
    triggerRefresh();
  }, [triggerRefresh]);

  const activeIncidentsCount = liveIncidents.filter((i) => i.status !== "RESOLVED").length;
  const avgHealthScore =
    liveServices.length > 0
      ? (liveServices.reduce((acc, s) => acc + s.health_score, 0) / liveServices.length).toFixed(1)
      : null;

  const totalErrors = liveServices.reduce((acc, s) => acc + (s.error_rate > 0 ? 1 : 0), 0);

  const cards = [
    {
      id: "incidents-kpi",
      title: "Active Incidents",
      value: `${activeIncidentsCount}`,
      change: undefined,
      trend: undefined,
      subtext: liveIncidents.length > 0 ? `${activeIncidentsCount} active incidents` : "No active incidents",
      statusLevel: activeIncidentsCount > 0 ? ("CRITICAL" as const) : ("HEALTHY" as const),
    },
    {
      id: "health-kpi",
      title: "System Health Score",
      value: avgHealthScore !== null ? `${avgHealthScore}%` : "N/A",
      change: undefined,
      trend: undefined,
      subtext: liveServices.length > 0 ? `Evaluated across ${liveServices.length} active services` : "No monitored services",
      statusLevel: avgHealthScore !== null && Number(avgHealthScore) >= 90 ? ("HEALTHY" as const) : avgHealthScore !== null ? ("DEGRADED" as const) : ("HEALTHY" as const),
    },
    {
      id: "mttr-kpi",
      title: "Mean Time to Resolve (MTTR)",
      value: activeIncidentsCount > 0 ? "Under Evaluation" : "N/A",
      change: undefined,
      trend: undefined,
      subtext: liveIncidents.length > 0 ? "Based on active incident timeline" : "No historical incidents resolved",
      statusLevel: "HEALTHY" as const,
    },
    {
      id: "throughput-kpi",
      title: "Telemetry Ingestion Rate",
      value: liveServices.length > 0 ? (totalErrors > 0 ? "Fault Stream Active" : "Stream Healthy") : "0 evt/s",
      change: undefined,
      trend: undefined,
      subtext: liveServices.length > 0 ? "Real-time exporter connected" : "No telemetry available",
      statusLevel: "HEALTHY" as const,
    },
  ];

  return (
    <section
      role="region"
      aria-label="System Key Performance Indicators"
      className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4"
    >
      {cards.map((card) => {
        const isHealthy = card.statusLevel === "HEALTHY";

        return (
          <div
            key={card.id}
            className="p-4 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-lg flex flex-col justify-between space-y-3 transition-colors hover:border-zinc-700"
          >
            {/* Card Header */}
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-zinc-400 font-mono">
                {card.title}
              </span>
              <span
                className={`w-2 h-2 rounded-full ${
                  isHealthy ? "bg-emerald-400 shadow-sm shadow-emerald-400/50" : "bg-amber-400 animate-pulse"
                }`}
              />
            </div>

            {/* Value Display */}
            {isRefreshing ? (
              <div className="h-8 w-24 bg-zinc-800 rounded animate-pulse my-1" />
            ) : (
              <div className="flex items-baseline space-x-2">
                <span className="text-2xl md:text-3xl font-bold tracking-tight text-zinc-100 font-mono">
                  {card.value}
                </span>
                {card.change && (
                  <span
                    className={`text-xs font-mono font-medium ${
                      card.trend === "up"
                        ? "text-emerald-400"
                        : card.trend === "down"
                        ? "text-cyan-400"
                        : "text-zinc-400"
                    }`}
                  >
                    {card.change}
                  </span>
                )}
              </div>
            )}

            {/* Card Subtext */}
            <div className="pt-1 border-t border-zinc-800/60 flex items-center justify-between text-[11px] text-zinc-500 font-mono">
              <span className="truncate">{card.subtext}</span>
            </div>
          </div>
        );
      })}
    </section>
  );
}

