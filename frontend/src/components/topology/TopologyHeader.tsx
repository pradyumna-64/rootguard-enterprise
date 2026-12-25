"use client";

import React from "react";
import { useTopologyStore } from "@/stores/topology-store";

/**
 * TopologyHeader Component - Sprint F5.3
 * 
 * Filter bar and canvas control panel for the Service Topology Dependency Graph
 * (Search, Environment Filter, View Mode Toggle, Zoom Controls).
 */
export function TopologyHeader() {
  const {
    searchQuery,
    environmentFilter,
    viewMode,
    zoomLevel,
    setSearchQuery,
    setEnvironmentFilter,
    setViewMode,
    zoomIn,
    zoomOut,
    resetZoom,
  } = useTopologyStore();

  return (
    <div
      role="region"
      aria-label="Topology Control Header"
      className="p-4 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-lg flex flex-col md:flex-row md:items-center justify-between gap-4"
    >
      {/* Title & Search Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center gap-3 flex-1">
        {/* Search Input */}
        <div className="relative flex-1 max-w-sm">
          <label htmlFor="topology-search" className="sr-only">
            Search Microservice Node
          </label>
          <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-zinc-500">
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
          </div>
          <input
            id="topology-search"
            type="text"
            placeholder="Search service name, ID..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 rounded-lg bg-zinc-950/60 border border-zinc-800 text-zinc-100 text-xs md:text-sm placeholder-zinc-500 outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 transition-colors font-mono"
          />
        </div>
      </div>

      {/* Controls & Mode Toggles */}
      <div className="flex flex-wrap items-center gap-2.5">
        {/* Environment Filter */}
        <div className="flex items-center space-x-1.5 bg-zinc-950/60 border border-zinc-800 rounded-lg px-2.5 py-1 text-xs">
          <label htmlFor="topology-env-filter" className="text-zinc-400 font-medium shrink-0">
            Env:
          </label>
          <select
            id="topology-env-filter"
            aria-label="Filter Topology by Environment"
            value={environmentFilter}
            onChange={(e) => setEnvironmentFilter(e.target.value as "all" | "production" | "staging")}
            className="bg-transparent text-zinc-200 outline-none cursor-pointer focus:ring-1 focus:ring-cyan-500 rounded font-mono"
          >
            <option value="all" className="bg-zinc-900 text-zinc-100">All Envs</option>
            <option value="production" className="bg-zinc-900 text-zinc-100">Production</option>
            <option value="staging" className="bg-zinc-900 text-zinc-100">Staging</option>
          </select>
        </div>

        {/* View Mode Toggle */}
        <div className="flex items-center p-0.5 bg-zinc-950/80 border border-zinc-800 rounded-lg text-xs font-mono">
          <button
            type="button"
            onClick={() => setViewMode("graph")}
            className={`px-2.5 py-1 rounded-md transition-colors ${
              viewMode === "graph"
                ? "bg-cyan-500/20 text-cyan-400 font-semibold border border-cyan-500/30"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            Graph Map
          </button>
          <button
            type="button"
            onClick={() => setViewMode("list")}
            className={`px-2.5 py-1 rounded-md transition-colors ${
              viewMode === "list"
                ? "bg-cyan-500/20 text-cyan-400 font-semibold border border-cyan-500/30"
                : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            Tier List
          </button>
        </div>

        {/* Zoom Level Controls (Active only in Graph mode) */}
        {viewMode === "graph" && (
          <div className="flex items-center space-x-1 bg-zinc-950/60 border border-zinc-800 rounded-lg px-2 py-1 text-xs font-mono">
            <button
              type="button"
              onClick={zoomOut}
              aria-label="Zoom Out Topology Canvas"
              className="px-1.5 py-0.5 rounded hover:bg-zinc-800 text-zinc-300 transition-colors"
            >
              &minus;
            </button>
            <span className="text-zinc-400 min-w-[36px] text-center text-[11px]">
              {Math.round(zoomLevel * 100)}%
            </span>
            <button
              type="button"
              onClick={zoomIn}
              aria-label="Zoom In Topology Canvas"
              className="px-1.5 py-0.5 rounded hover:bg-zinc-800 text-zinc-300 transition-colors"
            >
              +
            </button>
            <button
              type="button"
              onClick={resetZoom}
              aria-label="Reset Canvas Fit View"
              className="ml-1 text-[10px] text-cyan-400 hover:underline"
            >
              Fit
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
