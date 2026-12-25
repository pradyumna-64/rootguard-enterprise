"use client";

import React from "react";
import { useDashboardStore } from "@/stores/dashboard-store";
import type { DashboardEnvironmentFilter, IncidentSeverity, IncidentStatus } from "@/types/dashboard";

function getSeverityBadgeStyle(severity: IncidentSeverity) {
  switch (severity) {
    case "CRITICAL":
      return "bg-red-500/10 border-red-500/30 text-red-400";
    case "HIGH":
      return "bg-orange-500/10 border-orange-500/30 text-orange-400";
    case "WARNING":
      return "bg-amber-500/10 border-amber-500/30 text-amber-400";
    case "MEDIUM":
      return "bg-blue-500/10 border-blue-500/30 text-blue-400";
    case "LOW":
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
    default:
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
  }
}

function getStatusBadgeStyle(status: IncidentStatus) {
  switch (status) {
    case "OPEN":
      return "bg-blue-500/10 border-blue-500/30 text-blue-400";
    case "REMEDIATING":
    case "EXECUTING_REMEDIATION":
      return "bg-cyan-500/10 border-cyan-500/30 text-cyan-400 animate-pulse";
    case "INVESTIGATING":
      return "bg-amber-500/10 border-amber-500/30 text-amber-400";
    case "IDENTIFIED":
      return "bg-purple-500/10 border-purple-500/30 text-purple-400";
    case "VERIFYING":
      return "bg-indigo-500/10 border-indigo-500/30 text-indigo-400 animate-pulse";
    case "RESOLVED":
      return "bg-emerald-500/10 border-emerald-500/30 text-emerald-400";
    case "ESCALATED_MANUAL_INTERVENTION":
      return "bg-rose-500/10 border-rose-500/30 text-rose-400";
    default:
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
  }
}

export function filterActiveIncidents<
  T extends { status: IncidentStatus | string; environment?: string }
>(incidents: T[], environmentFilter: DashboardEnvironmentFilter): T[] {
  return incidents.filter((item) => {
    if (item.status === "RESOLVED") return false;
    if (environmentFilter === "all") return true;
    return (item.environment || "production") === environmentFilter;
  });
}

/**
 * IncidentsFeedCard Component - Sprint F5.1
 * 
 * Active incidents feed displaying real-time incident status, service name,
 * severity badges, and impacted SLA thresholds.
 */
export function IncidentsFeedCard() {
  const { environmentFilter, isRefreshing, liveIncidents } = useDashboardStore();

  const sourceIncidents = liveIncidents.map((inc) => ({
    id: inc.id,
    title: inc.title,
    service: inc.service,
    environment: inc.environment || "production",
    severity: inc.severity,
    status: inc.status,
    timestamp: inc.timestamp,
    impactedSla: inc.impactedSla,
  }));

  const filteredIncidents = filterActiveIncidents(sourceIncidents, environmentFilter);

  return (
    <div className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col justify-between space-y-4">
      {/* Card Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60">
        <div className="flex items-center space-x-2">
          <h2 className="text-sm font-bold tracking-tight text-zinc-100 font-mono">
            Active Incidents Feed
          </h2>
          <span className="px-2 py-0.5 rounded-full bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono font-bold">
            {filteredIncidents.length} Live
          </span>
        </div>
        <span className="text-[11px] text-zinc-500 font-mono">
          Sorted by Severity
        </span>
      </div>

      {/* Incident List */}
      {isRefreshing ? (
        <div className="space-y-3 py-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-16 bg-zinc-800/50 rounded-lg animate-pulse" />
          ))}
        </div>
      ) : filteredIncidents.length === 0 ? (
        <div className="py-8 text-center text-zinc-500 text-xs font-mono space-y-1">
          <p className="text-emerald-400 font-semibold">✓ All Systems Operational</p>
          <p>No active incidents for the active organization.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filteredIncidents.map((incident) => (
            <div
              key={incident.id}
              className="p-3.5 rounded-lg bg-zinc-950/60 border border-zinc-800/80 hover:border-zinc-700 transition-colors space-y-2"
            >
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-xs font-semibold text-zinc-100 leading-snug">
                  {incident.title}
                </h3>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase border shrink-0 ${getSeverityBadgeStyle(
                    incident.severity
                  )}`}
                >
                  {incident.severity}
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] font-mono text-zinc-400">
                <div className="flex items-center space-x-2">
                  <span className="text-cyan-400 font-semibold">{incident.service}</span>
                  <span className="text-zinc-600">&bull;</span>
                  <span className="text-zinc-500 capitalize">{incident.environment}</span>
                  <span className="text-zinc-600">&bull;</span>
                  <span
                    className={`px-1.5 py-0.2 rounded text-[10px] border ${getStatusBadgeStyle(
                      incident.status
                    )}`}
                  >
                    {incident.status}
                  </span>
                </div>
                <span className="text-zinc-500">{incident.timestamp}</span>
              </div>

              <div className="text-[10px] font-mono text-zinc-500 bg-zinc-900/80 px-2 py-1 rounded border border-zinc-800/40">
                <span className="text-zinc-400 font-medium">Impacted SLA: </span>
                {incident.impactedSla}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

