"use client";

import React from "react";
import { useIncidentStore } from "@/stores/incident-store";
import type { IncidentSeverity, IncidentStatus } from "@/types/incident";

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

function getBlastRadiusColor(score: number) {
  if (score >= 75) return "bg-red-500";
  if (score >= 45) return "bg-amber-500";
  return "bg-cyan-500";
}

/**
 * IncidentsDataTable Component - Sprint F5.2
 * 
 * Interactive incidents data table displaying real-time incident triage,
 * severity badges, status badges, blast radius meter, and selection handlers.
 */
export function IncidentsDataTable() {
  const {
    incidents,
    searchQuery,
    severityFilter,
    statusFilter,
    environmentFilter,
    selectedIncidentId,
    selectIncident,
  } = useIncidentStore();

  const filtered = incidents.filter((inc) => {
    const matchesSearch =
      searchQuery.trim() === "" ||
      inc.id.toLowerCase().includes(searchQuery.toLowerCase()) ||
      inc.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      inc.service.toLowerCase().includes(searchQuery.toLowerCase());

    const matchesSeverity =
      severityFilter === "all" || inc.severity === severityFilter;

    const matchesStatus =
      statusFilter === "all" || inc.status === statusFilter;

    const matchesEnv =
      environmentFilter === "all" || inc.environment === environmentFilter;

    return matchesSearch && matchesSeverity && matchesStatus && matchesEnv;
  });

  return (
    <div
      role="region"
      aria-label="Incident Triage Table"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4"
    >
      {/* Table Header Controls */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60">
        <div className="flex items-center space-x-2">
          <h2 className="text-sm font-bold tracking-tight text-zinc-100 font-mono">
            Incident Queue
          </h2>
          <span className="px-2 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 text-xs font-mono font-bold">
            {filtered.length} Displayed
          </span>
        </div>
        <span className="text-[11px] text-zinc-500 font-mono">
          Click row to open Incident Command Drawer
        </span>
      </div>

      {/* Table View */}
      {filtered.length === 0 ? (
        <div className="py-12 text-center text-zinc-500 text-xs font-mono space-y-1">
          <p className="text-zinc-300 font-semibold">No Incidents Found</p>
          <p>No incidents match the active search and filter criteria.</p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {filtered.map((inc) => {
            const isSelected = selectedIncidentId === inc.id;

            return (
              <div
                key={inc.id}
                tabIndex={0}
                role="row"
                aria-selected={isSelected}
                onClick={() => selectIncident(inc.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    selectIncident(inc.id);
                  }
                }}
                className={`p-4 rounded-lg bg-zinc-950/60 border transition-all cursor-pointer outline-none focus:ring-2 focus:ring-cyan-500 ${
                  isSelected
                    ? "border-cyan-500/60 bg-cyan-950/20 shadow-lg shadow-cyan-500/10"
                    : "border-zinc-800/80 hover:border-zinc-700"
                }`}
              >
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                  {/* Incident Info */}
                  <div className="space-y-1 flex-1">
                    <div className="flex items-center space-x-2.5">
                      <span className="text-xs font-mono font-bold text-cyan-400">
                        {inc.id}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase border ${getSeverityBadgeStyle(
                          inc.severity
                        )}`}
                      >
                        {inc.severity}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono border ${getStatusBadgeStyle(
                          inc.status
                        )}`}
                      >
                        {inc.status}
                      </span>
                      <span className="text-[10px] font-mono text-zinc-500 capitalize">
                        {inc.environment}
                      </span>
                    </div>

                    <h3 className="text-xs md:text-sm font-semibold text-zinc-100 leading-snug">
                      {inc.title}
                    </h3>

                    <div className="flex items-center space-x-3 text-[11px] font-mono text-zinc-400">
                      <span>Service: <strong className="text-zinc-200">{inc.service}</strong></span>
                      <span>&bull;</span>
                      <span className="truncate">SLA: {inc.impactedSla}</span>
                    </div>
                  </div>

                  {/* Blast Radius & Action Indicator */}
                  <div className="flex items-center space-x-6 shrink-0 pt-2 md:pt-0 border-t md:border-t-0 border-zinc-800/40 justify-between md:justify-end">
                    {/* Blast Radius Meter */}
                    <div className="space-y-1 w-28">
                      <div className="flex justify-between text-[10px] font-mono">
                        <span className="text-zinc-500">Blast Radius</span>
                        <span className="text-zinc-300 font-bold">{inc.blastRadiusScore}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                        <div
                          className={`h-full ${getBlastRadiusColor(inc.blastRadiusScore)}`}
                          style={{ width: `${inc.blastRadiusScore}%` }}
                        />
                      </div>
                    </div>

                    {/* Time Elapsed & Open Arrow */}
                    <div className="flex items-center space-x-2">
                      <span className="text-[11px] font-mono text-zinc-500">
                        {inc.timestamp}
                      </span>
                      <svg className="w-4 h-4 text-zinc-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                      </svg>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
