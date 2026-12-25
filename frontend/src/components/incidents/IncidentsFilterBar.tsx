"use client";

import React from "react";
import { useIncidentStore } from "@/stores/incident-store";
import type { IncidentSeverity, IncidentStatus } from "@/types/incident";

/**
 * IncidentsFilterBar Component - Sprint F5.2
 * 
 * Provides synchronous multi-dimensional search and filter controls for the
 * Incident Command Center (Title search, Severity, Status, Environment).
 */
export function IncidentsFilterBar() {
  const {
    searchQuery,
    severityFilter,
    statusFilter,
    environmentFilter,
    setSearchQuery,
    setSeverityFilter,
    setStatusFilter,
    setEnvironmentFilter,
  } = useIncidentStore();

  return (
    <div
      role="region"
      aria-label="Incidents Filter Controls"
      className="p-4 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-lg flex flex-col md:flex-row md:items-center justify-between gap-4"
    >
      {/* Search Input */}
      <div className="relative flex-1 min-w-[240px]">
        <label htmlFor="incidents-search" className="sr-only">
          Search Incidents
        </label>
        <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-zinc-500">
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
        </div>
        <input
          id="incidents-search"
          type="text"
          placeholder="Search by ID, title, microservice..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="w-full pl-9 pr-3 py-2 rounded-lg bg-zinc-950/60 border border-zinc-800 text-zinc-100 text-xs md:text-sm placeholder-zinc-500 outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 transition-colors font-mono"
        />
      </div>

      {/* Dropdown Filters */}
      <div className="flex flex-wrap items-center gap-2.5">
        {/* Severity Filter */}
        <div className="flex items-center space-x-1.5 bg-zinc-950/60 border border-zinc-800 rounded-lg px-2.5 py-1.5 text-xs">
          <label htmlFor="severity-filter" className="text-zinc-400 font-medium shrink-0">
            Severity:
          </label>
          <select
            id="severity-filter"
            aria-label="Filter by Severity"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value as IncidentSeverity | "all")}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded font-mono"
          >
            <option value="all" className="bg-zinc-900 text-zinc-100">All Severities</option>
            <option value="CRITICAL" className="bg-zinc-900 text-zinc-100">CRITICAL</option>
            <option value="HIGH" className="bg-zinc-900 text-zinc-100">HIGH</option>
            <option value="WARNING" className="bg-zinc-900 text-zinc-100">WARNING</option>
            <option value="MEDIUM" className="bg-zinc-900 text-zinc-100">MEDIUM</option>
            <option value="LOW" className="bg-zinc-900 text-zinc-100">LOW</option>
          </select>
        </div>

        {/* Status Filter */}
        <div className="flex items-center space-x-1.5 bg-zinc-950/60 border border-zinc-800 rounded-lg px-2.5 py-1.5 text-xs">
          <label htmlFor="status-filter" className="text-zinc-400 font-medium shrink-0">
            Status:
          </label>
          <select
            id="status-filter"
            aria-label="Filter by Status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as IncidentStatus | "all")}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded font-mono"
          >
            <option value="all" className="bg-zinc-900 text-zinc-100">All Statuses</option>
            <option value="OPEN" className="bg-zinc-900 text-zinc-100">OPEN</option>
            <option value="INVESTIGATING" className="bg-zinc-900 text-zinc-100">INVESTIGATING</option>
            <option value="REMEDIATING" className="bg-zinc-900 text-zinc-100">REMEDIATING</option>
            <option value="IDENTIFIED" className="bg-zinc-900 text-zinc-100">IDENTIFIED</option>
            <option value="RESOLVED" className="bg-zinc-900 text-zinc-100">RESOLVED</option>
          </select>
        </div>

        {/* Environment Filter */}
        <div className="flex items-center space-x-1.5 bg-zinc-950/60 border border-zinc-800 rounded-lg px-2.5 py-1.5 text-xs">
          <label htmlFor="incidents-env-filter" className="text-zinc-400 font-medium shrink-0">
            Env:
          </label>
          <select
            id="incidents-env-filter"
            aria-label="Filter by Environment"
            value={environmentFilter}
            onChange={(e) => setEnvironmentFilter(e.target.value as "all" | "production" | "staging")}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded font-mono"
          >
            <option value="all" className="bg-zinc-900 text-zinc-100">All Envs</option>
            <option value="production" className="bg-zinc-900 text-zinc-100">Production</option>
            <option value="staging" className="bg-zinc-900 text-zinc-100">Staging</option>
          </select>
        </div>
      </div>
    </div>
  );
}
