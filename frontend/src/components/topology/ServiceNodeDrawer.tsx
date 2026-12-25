"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { useTopologyStore } from "@/stores/topology-store";
import { useIncidentStore } from "@/stores/incident-store";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store"; // F5.4 READ-ONLY
import type { HealthStatusLevel } from "@/types/dashboard";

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

/**
 * ServiceNodeDrawer Component - Sprint F5.3
 * 
 * Slide-over detail drawer for selected microservice nodes, displaying SLA targets vs
 * actual P99 latency, upstream/downstream caller lists, and read-only F5.2 associated incidents.
 */
export function ServiceNodeDrawer() {
  const { nodes, selectedNodeId, isDrawerOpen, closeDrawer, selectNode } = useTopologyStore();
  const { incidents } = useIncidentStore();
  const { sessions: rcaSessions } = useAiReasoningStore(); // READ-ONLY F5.4

  const activeNode = nodes.find((n) => n.id === selectedNodeId);

  // Read-only associated incidents from F5.2 incident store
  const associatedIncidents = activeNode
    ? incidents.filter((inc) => inc.service === activeNode.name)
    : [];

  // Read-only associated RCA session from F5.4 reasoning store
  const matchingRcaSession = activeNode
    ? rcaSessions.find(
        (s) =>
          s.serviceName === activeNode.name ||
          associatedIncidents.some((inc) => inc.id === s.incidentId)
      ) ?? null
    : null;

  // Keyboard Escape listener for drawer dismissal
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isDrawerOpen) {
        closeDrawer();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isDrawerOpen, closeDrawer]);

  if (!isDrawerOpen || !activeNode) {
    return null;
  }

  const isSlaBreached =
    activeNode.p99LatencyMs != null &&
    activeNode.slaLatencyTargetMs != null &&
    activeNode.p99LatencyMs > activeNode.slaLatencyTargetMs;
  const slaDiffMs =
    activeNode.p99LatencyMs != null && activeNode.slaLatencyTargetMs != null
      ? activeNode.p99LatencyMs - activeNode.slaLatencyTargetMs
      : 0;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Service Node Detail for ${activeNode.name}`}
      className="fixed inset-0 z-50 overflow-hidden"
    >
      {/* Backdrop */}
      <div
        onClick={closeDrawer}
        className="absolute inset-0 bg-black/60 backdrop-blur-xs transition-opacity"
      />

      {/* Slide-Over Drawer Container */}
      <div className="absolute inset-y-0 right-0 max-w-full flex pl-10">
        <div className="w-screen max-w-lg bg-zinc-900 border-l border-zinc-800 text-zinc-100 shadow-2xl flex flex-col justify-between overflow-y-auto">
          {/* Drawer Header */}
          <div className="p-6 border-b border-zinc-800 space-y-2 sticky top-0 bg-zinc-900/90 backdrop-blur-md z-10">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2">
                <span className="text-xs font-mono uppercase text-zinc-400">
                  {activeNode.type}
                </span>
                <span
                  className={`px-2 py-0.5 rounded text-xs font-mono font-bold uppercase border ${getStatusBadgeStyle(
                    activeNode.status
                  )}`}
                >
                  {activeNode.status}
                </span>
              </div>

              {/* Close Button */}
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close Service Node Drawer"
                className="p-1 rounded-lg hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            <h2 className="text-lg font-bold text-zinc-100 font-mono">
              {activeNode.name}
            </h2>
            <p className="text-xs text-zinc-400 font-mono capitalize">
              Tier: {activeNode.tier} &bull; Environment: {activeNode.environment}
            </p>
          </div>

          {/* Drawer Content Body */}
          <div className="p-6 space-y-6 flex-1">
            {/* Metrics Overview Grid */}
            <div className="grid grid-cols-2 gap-3 p-4 rounded-xl bg-zinc-950/60 border border-zinc-800 font-mono text-xs">
              <div>
                <span className="text-zinc-500 block">RPS Throughput</span>
                <span className="text-zinc-100 font-bold text-sm">
                  {activeNode.rps != null ? `${activeNode.rps} req/s` : "N/A"}
                </span>
              </div>
              <div>
                <span className="text-zinc-500 block">Error Rate</span>
                <span
                  className={
                    activeNode.errorRate != null && activeNode.errorRate > 1.0
                      ? "text-red-400 font-bold text-sm"
                      : "text-emerald-400 font-bold text-sm"
                  }
                >
                  {activeNode.errorRate != null ? `${activeNode.errorRate}%` : "N/A"}
                </span>
              </div>
              <div>
                <span className="text-zinc-500 block">Average Latency</span>
                <span className="text-zinc-200 font-semibold">
                  {activeNode.latencyMs != null ? `${activeNode.latencyMs} ms` : "N/A"}
                </span>
              </div>
              <div>
                <span className="text-zinc-500 block">P99 Latency</span>
                <span className={isSlaBreached ? "text-red-400 font-bold" : "text-zinc-200"}>
                  {activeNode.p99LatencyMs != null ? `${activeNode.p99LatencyMs} ms` : "N/A"}
                </span>
              </div>
            </div>

            {/* SLA Target Comparison Meter */}
            <div className="p-4 rounded-xl bg-zinc-950/60 border border-zinc-800 space-y-2">
              <div className="flex items-center justify-between text-xs font-mono">
                <span className="text-zinc-400 font-bold uppercase tracking-wider">
                  SLA Target Latency Comparison
                </span>
                <span className={isSlaBreached ? "text-red-400 font-bold" : "text-emerald-400 font-bold"}>
                  {isSlaBreached
                    ? `+${slaDiffMs}ms Breach`
                    : activeNode.p99LatencyMs != null
                    ? "Within Budget"
                    : "No Data"}
                </span>
              </div>

              <div className="space-y-1 font-mono text-xs">
                <div className="flex justify-between text-[11px] text-zinc-400">
                  <span>Target: <strong>{activeNode.slaLatencyTargetMs != null ? `${activeNode.slaLatencyTargetMs}ms` : "N/A"}</strong></span>
                  <span>Actual P99: <strong>{activeNode.p99LatencyMs != null ? `${activeNode.p99LatencyMs}ms` : "N/A"}</strong></span>
                </div>
                <div className="w-full h-2 bg-zinc-800 rounded-full overflow-hidden">
                  <div
                    className={`h-full ${isSlaBreached ? "bg-red-500" : "bg-emerald-400"}`}
                    style={{
                      width: `${
                        activeNode.p99LatencyMs != null && activeNode.slaLatencyTargetMs != null
                          ? Math.min(100, (activeNode.p99LatencyMs / activeNode.slaLatencyTargetMs) * 50)
                          : 0
                      }%`,
                    }}
                  />
                </div>
                <p className="text-[10px] text-zinc-500 pt-1">
                  * Note: Sourced from deterministic demo SLA targets.
                </p>
              </div>
            </div>

            {/* Upstream Callers & Downstream Dependencies */}
            <div className="space-y-3 font-mono text-xs">
              <h3 className="text-xs font-bold text-zinc-300 uppercase tracking-wider">
                Dependency Topology Map
              </h3>

              {/* Upstream Callers */}
              <div className="space-y-1.5">
                <span className="text-zinc-500 text-[11px]">Upstream Callers ({activeNode.upstreamIds.length}):</span>
                {activeNode.upstreamIds.length === 0 ? (
                  <p className="text-zinc-600 text-[11px] italic">None (Ingress Entry Point)</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {activeNode.upstreamIds.map((id) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => selectNode(id)}
                        className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 hover:border-cyan-500 text-cyan-400 text-[11px] cursor-pointer"
                      >
                        &larr; {id}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Downstream Dependencies */}
              <div className="space-y-1.5 pt-2">
                <span className="text-zinc-500 text-[11px]">Downstream Dependencies ({activeNode.downstreamIds.length}):</span>
                {activeNode.downstreamIds.length === 0 ? (
                  <p className="text-zinc-600 text-[11px] italic">None (Leaf Component)</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {activeNode.downstreamIds.map((id) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => selectNode(id)}
                        className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 hover:border-cyan-500 text-cyan-400 text-[11px] cursor-pointer"
                      >
                        {id} &rarr;
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Read-Only Associated F5.2 Incidents */}
            <div className="space-y-3 font-mono text-xs pt-2 border-t border-zinc-800">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-zinc-300 uppercase tracking-wider">
                  Associated Active Incidents
                </h3>
                <span className="text-[10px] text-zinc-500">Read-only from F5.2</span>
              </div>

              {associatedIncidents.length === 0 ? (
                <p className="text-zinc-500 text-[11px] italic">No active incidents associated with this microservice.</p>
              ) : (
                <div className="space-y-2">
                  {associatedIncidents.map((inc) => (
                    <div key={inc.id} className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-cyan-400 font-bold">{inc.id}</span>
                        <span className="px-1.5 py-0.2 rounded text-[10px] bg-red-500/10 border border-red-500/30 text-red-400">
                          {inc.severity}
                        </span>
                      </div>
                      <p className="text-zinc-200 text-[11px] leading-snug">{inc.title}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Drawer Footer */}
          <div className="p-4 border-t border-zinc-800 bg-zinc-950/90 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 sticky bottom-0 z-10 font-mono">
            {matchingRcaSession ? (
              <Link
                href={`/dashboard/ai-reasoning?service=${encodeURIComponent(activeNode.name)}`}
                onClick={closeDrawer}
                className="px-3.5 py-2 rounded-lg bg-purple-500/15 border border-purple-500/40 text-purple-400 hover:bg-purple-500/25 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-purple-500"
              >
                View RCA Analysis &rarr;
              </Link>
            ) : (
              <span className="px-3 py-1.5 rounded-lg border border-zinc-800 text-zinc-600 text-xs font-semibold cursor-not-allowed italic">
                No RCA Session Available
              </span>
            )}

            <button
              type="button"
              onClick={closeDrawer}
              className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
