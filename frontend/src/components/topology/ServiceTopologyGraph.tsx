"use client";

import React from "react";
import { useTopologyStore } from "@/stores/topology-store";
import type { HealthStatusLevel } from "@/types/dashboard";
import type { DetailedTopologyNode } from "@/types/topology";

function getStatusBadgeStyle(status: HealthStatusLevel) {
  switch (status) {
    case "CRITICAL":
      return "bg-red-500/10 border-red-500/30 text-red-400";
    case "DEGRADED":
      return "bg-amber-500/10 border-amber-500/30 text-amber-400";
    case "HEALTHY":
      return "bg-emerald-500/10 border-emerald-500/30 text-emerald-400";
  }
}

function getNodeBorderColor(status: HealthStatusLevel, isSelected: boolean) {
  if (isSelected) return "border-cyan-400 ring-2 ring-cyan-500/50 shadow-lg shadow-cyan-500/20";
  switch (status) {
    case "CRITICAL":
      return "border-red-500/60 shadow-lg shadow-red-500/10";
    case "DEGRADED":
      return "border-amber-500/60 shadow-lg shadow-amber-500/10";
    case "HEALTHY":
      return "border-zinc-800 hover:border-zinc-700";
  }
}

/**
 * ServiceTopologyGraph Component - Sprint F5.3
 * 
 * Renders deterministic SVG/HTML microservice dependency graph (Desktop >=1280px)
 * or responsive Service Tier List representation (<1280px or List Mode).
 */
export function ServiceTopologyGraph() {
  const {
    nodes,
    edges,
    selectedNodeId,
    searchQuery,
    environmentFilter,
    viewMode,
    zoomLevel,
    selectNode,
  } = useTopologyStore();

  // 1. Filter Nodes by Environment & Search Query
  const filteredNodes = nodes.filter((node) => {
    const matchesEnv =
      environmentFilter === "all" || node.environment === environmentFilter;

    const matchesSearch =
      searchQuery.trim() === "" ||
      node.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      node.id.toLowerCase().includes(searchQuery.toLowerCase());

    return matchesEnv && matchesSearch;
  });

  const nodeMap = new Map<string, DetailedTopologyNode>(
    filteredNodes.map((n) => [n.id, n])
  );

  // 2. Filter Edges to ensure BOTH Source & Target exist in filteredNodes (No Orphaned Edges!)
  const filteredEdges = edges.filter(
    (edge) => nodeMap.has(edge.source) && nodeMap.has(edge.target)
  );

  // Tier Grouping for Mobile / Tier List View
  const frontendNodes = filteredNodes.filter((n) => n.tier === "frontend");
  const backendNodes = filteredNodes.filter((n) => n.tier === "backend");
  const dataNodes = filteredNodes.filter((n) => n.tier === "data");

  return (
    <div
      role="region"
      aria-label="Service Topology Graph Canvas"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl min-h-[500px] flex flex-col justify-between"
    >
      {/* List View Mode OR Viewport Fallback (<1280px) */}
      <div className={viewMode === "list" ? "block" : "block xl:hidden"}>
        <div className="flex items-center justify-between pb-3 mb-4 border-b border-zinc-800/60">
          <h2 className="text-sm font-bold tracking-tight text-zinc-100 font-mono">
            Service Tier List Representation
          </h2>
          <span className="text-[11px] text-zinc-500 font-mono">
            {filteredNodes.length} Microservices
          </span>
        </div>

        {filteredNodes.length === 0 ? (
          <div className="py-12 text-center text-zinc-500 text-xs font-mono">
            No microservices match the active search and filter criteria.
          </div>
        ) : (
          <div className="space-y-6">
            {/* Frontend Tier */}
            {frontendNodes.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold text-cyan-400 font-mono uppercase tracking-wider">
                  Frontend &amp; API Gateways ({frontendNodes.length})
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {frontendNodes.map((node) => (
                    <TierCard key={node.id} node={node} isSelected={selectedNodeId === node.id} onSelect={selectNode} />
                  ))}
                </div>
              </div>
            )}

            {/* Backend Tier */}
            {backendNodes.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold text-amber-400 font-mono uppercase tracking-wider">
                  Backend Microservices &amp; Workers ({backendNodes.length})
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {backendNodes.map((node) => (
                    <TierCard key={node.id} node={node} isSelected={selectedNodeId === node.id} onSelect={selectNode} />
                  ))}
                </div>
              </div>
            )}

            {/* Data Tier */}
            {dataNodes.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold text-purple-400 font-mono uppercase tracking-wider">
                  Data Persistence &amp; Caching Layer ({dataNodes.length})
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {dataNodes.map((node) => (
                    <TierCard key={node.id} node={node} isSelected={selectedNodeId === node.id} onSelect={selectNode} />
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Interactive SVG Canvas View Mode (Desktop >=1280px and Graph Mode) */}
      <div className={viewMode === "graph" ? "hidden xl:block relative w-full h-[600px] overflow-hidden rounded-lg bg-zinc-950/80 border border-zinc-800/80" : "hidden"}>
        {/* Canvas Background Grid */}
        <div className="absolute inset-0 bg-[radial-gradient(#27272a_1px,transparent_1px)] [background-size:16px_16px] opacity-40 pointer-events-none" />

        {/* SVG Graph Canvas Layer */}
        <div
          className="absolute inset-0 transition-transform duration-200 origin-center"
          style={{ transform: `scale(${zoomLevel})` }}
        >
          <svg className="w-full h-full pointer-events-none">
            <defs>
              <marker
                id="arrowhead"
                markerWidth="8"
                markerHeight="6"
                refX="7"
                refY="3"
                orient="auto"
              >
                <polygon points="0 0, 8 3, 0 6" fill="#71717a" />
              </marker>
            </defs>

            {/* Render Dependency Edges */}
            {filteredEdges.map((edge) => {
              const src = nodeMap.get(edge.source);
              const tgt = nodeMap.get(edge.target);
              if (!src || !tgt) return null;

              const isSpike = edge.status === "LATENCY_SPIKE";

              return (
                <g key={edge.id}>
                  <line
                    x1={src.x}
                    y1={src.y}
                    x2={tgt.x}
                    y2={tgt.y}
                    stroke={isSpike ? "#ef4444" : "#52525b"}
                    strokeWidth={isSpike ? 2.5 : 1.5}
                    strokeDasharray={isSpike ? "6,4" : undefined}
                    className={isSpike ? "animate-pulse" : undefined}
                    markerEnd="url(#arrowhead)"
                  />
                  {/* Presentation Protocol Label */}
                  <text
                    x={(src.x + tgt.x) / 2}
                    y={(src.y + tgt.y) / 2 - 8}
                    fill="#a1a1aa"
                    fontSize="9"
                    fontFamily="monospace"
                    textAnchor="middle"
                  >
                    {edge.callRateRps != null && edge.callRateRps > 0
                      ? `${edge.protocol} (${edge.callRateRps} rps)`
                      : edge.protocol}
                  </text>
                </g>
              );
            })}
          </svg>

          {/* Render Graph Nodes */}
          {filteredNodes.map((node) => {
            const isSelected = selectedNodeId === node.id;

            return (
              <div
                key={node.id}
                tabIndex={0}
                role="button"
                aria-label={`Select microservice node ${node.name}`}
                aria-pressed={isSelected}
                onClick={() => selectNode(node.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    selectNode(node.id);
                  }
                }}
                style={{
                  left: `${node.x}px`,
                  top: `${node.y}px`,
                  transform: "translate(-50%, -50%)",
                }}
                className={`absolute p-3 rounded-xl bg-zinc-900/90 border backdrop-blur-md transition-all cursor-pointer select-none min-w-[160px] space-y-1.5 outline-none focus:ring-2 focus:ring-cyan-500 ${getNodeBorderColor(
                  node.status,
                  isSelected
                )}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-zinc-100 font-mono truncate">
                    {node.name}
                  </span>
                  <span
                    className={`px-1.5 py-0.2 rounded text-[9px] font-mono font-bold uppercase border shrink-0 ${getStatusBadgeStyle(
                      node.status
                    )}`}
                  >
                    {node.status}
                  </span>
                </div>

                <div className="flex items-center justify-between text-[10px] font-mono text-zinc-400 pt-1 border-t border-zinc-800/60">
                  <span>{node.latencyMs != null ? `${node.latencyMs}ms avg` : "No recent data"}</span>
                  <span className="text-zinc-500">{node.p99LatencyMs != null ? `P99: ${node.p99LatencyMs}ms` : "P99: N/A"}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function TierCard({
  node,
  isSelected,
  onSelect,
}: {
  node: DetailedTopologyNode;
  isSelected: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <div
      tabIndex={0}
      role="button"
      aria-label={`Select microservice node ${node.name}`}
      onClick={() => onSelect(node.id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect(node.id);
        }
      }}
      className={`p-3.5 rounded-lg bg-zinc-950/60 border transition-all cursor-pointer space-y-2 outline-none focus:ring-2 focus:ring-cyan-500 ${
        isSelected
          ? "border-cyan-500/60 bg-cyan-950/20 shadow-lg shadow-cyan-500/10"
          : "border-zinc-800/80 hover:border-zinc-700"
      }`}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-zinc-100 font-mono truncate">
          {node.name}
        </span>
        <span
          className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase border ${getStatusBadgeStyle(
            node.status
          )}`}
        >
          {node.status}
        </span>
      </div>

      <div className="flex items-center justify-between text-[11px] font-mono text-zinc-400 pt-1 border-t border-zinc-800/40">
        <span>RPS: {node.rps != null ? node.rps : "N/A"}</span>
        <span>Avg: {node.latencyMs != null ? `${node.latencyMs}ms` : "No recent data"}</span>
        <span>{node.p99LatencyMs != null ? `P99: ${node.p99LatencyMs}ms` : "P99: N/A"}</span>
      </div>
    </div>
  );
}
