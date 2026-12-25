"use client";

import React from "react";
import { useRemediationStore } from "@/stores/remediation-store";
import { useTopologyStore } from "@/stores/topology-store"; // F5.3 READ-ONLY
import type { DetailedTopologyNode } from "@/types/topology";

function topologyStatusBadge(status: DetailedTopologyNode["status"]): string {
  switch (status) {
    case "CRITICAL":
      return "text-red-400 border-red-500/40 bg-red-500/10";
    case "DEGRADED":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10";
    default:
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
  }
}

/**
 * PlaybookMatchingCard — Sprint F5.5
 *
 * Card displaying matched playbook ID, version, match rationale, confidence score,
 * safety guardrails, and read-only target service health chip from F5.3 Service Topology.
 */
export function PlaybookMatchingCard() {
  const { plans, activePlanId } = useRemediationStore();
  const { nodes: topologyNodes } = useTopologyStore(); // READ-ONLY F5.3

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;

  if (!activePlan) return null;

  const playbook = activePlan.matchedPlaybook;
  const targetNode = topologyNodes.find(
    (n) => n.id === activePlan.serviceName || n.name === activePlan.serviceName
  );

  return (
    <div
      role="region"
      aria-label="Matched Playbook & Policy Guardrails"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-zinc-800/60 font-mono">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-cyan-400" />
          <h3 className="text-sm font-bold text-zinc-100 tracking-tight">
            Matched Remediation Playbook
          </h3>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-zinc-500 border border-zinc-700 bg-zinc-800/50 px-2 py-0.5 rounded">
            {playbook.version}
          </span>
          <span className="text-xs font-black text-cyan-400 bg-cyan-500/10 border border-cyan-500/30 px-2.5 py-0.5 rounded-full">
            {playbook.matchConfidence}% Match
          </span>
        </div>
      </div>

      {/* Playbook Title & ID */}
      <div className="space-y-1 font-mono">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-bold text-cyan-400 bg-cyan-950/60 border border-cyan-800/60 px-2 py-0.5 rounded">
            {playbook.playbookId}
          </span>
          <span className="text-xs text-zinc-400 font-semibold">
            {playbook.matchedCategory}
          </span>
          {targetNode && (
            <span
              className={`text-[9px] font-bold px-2 py-0.5 rounded border uppercase ml-auto ${topologyStatusBadge(
                targetNode.status
              )}`}
              title={`F5.3 Topology Context: ${targetNode.p99LatencyMs}ms p99 · ${targetNode.errorRate}% err`}
            >
              F5.3 Service: {targetNode.name} ({targetNode.status})
            </span>
          )}
        </div>
        <h4 className="text-sm md:text-base font-bold text-zinc-100 pt-1">
          {playbook.playbookName}
        </h4>
      </div>

      {/* Rationale */}
      <div className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800/60 space-y-1 font-mono">
        <span className="text-[10px] text-zinc-500 uppercase tracking-wider block">
          Matching Rationale
        </span>
        <p className="text-xs text-zinc-300 leading-relaxed">
          {playbook.rationale}
        </p>
      </div>

      {/* Safety Guardrails */}
      <div className="space-y-2 font-mono">
        <span className="text-[10px] text-amber-400 font-bold uppercase tracking-wider block">
          Safety Guardrails &amp; Policy Rules ({playbook.safetyGuardrails.length})
        </span>
        <div className="space-y-1.5">
          {playbook.safetyGuardrails.map((rule, idx) => (
            <div
              key={idx}
              className="flex items-start gap-2.5 text-xs text-zinc-300 p-2.5 rounded-lg bg-amber-500/5 border border-amber-500/20"
            >
              <span className="text-amber-400 font-bold text-[10px] shrink-0 mt-0.5">
                Rule #{idx + 1}
              </span>
              <span className="leading-snug">{rule}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
