"use client";

import React, { useState } from "react";
import { useGovernanceStore } from "@/stores/governance-store";
import type { PolicyCategory, GuardrailSeverity } from "@/types/governance";

function severityBadgeStyle(severity: GuardrailSeverity): string {
  switch (severity) {
    case "CRITICAL_BLOCK":
      return "text-red-400 border-red-500/40 bg-red-500/10";
    case "WARNING":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10";
    case "INFO":
      return "text-sky-400 border-sky-500/40 bg-sky-500/10";
  }
}

function statusBadgeStyle(status: "PASSED" | "VIOLATED" | "DRY_RUN"): string {
  switch (status) {
    case "PASSED":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
    case "VIOLATED":
      return "text-red-400 border-red-500/40 bg-red-500/10 font-bold";
    case "DRY_RUN":
      return "text-purple-400 border-purple-500/40 bg-purple-500/10";
  }
}

/**
 * PolicyGuardrailsCard — Sprint F5.6
 *
 * Interactive policy guardrails catalog table detailing rule expressions,
 * evaluation status, risk thresholds, and activation controls.
 */
export function PolicyGuardrailsCard() {
  const { guardrails, toggleGuardrail } = useGovernanceStore();
  const [categoryFilter, setCategoryFilter] = useState<PolicyCategory | "ALL">("ALL");

  const filteredGuardrails = guardrails.filter(
    (g) => categoryFilter === "ALL" || g.category === categoryFilter
  );

  return (
    <div
      role="region"
      aria-label="Policy Guardrails Catalog"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4 font-mono text-xs"
    >
      {/* Card Header & Filter Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-zinc-800">
        <div>
          <h3 className="text-sm font-bold text-zinc-100 uppercase tracking-wider">
            Active Policy Guardrails &amp; Constraints
          </h3>
          <p className="text-[11px] text-zinc-400">
            Deterministic policy rule evaluation catalog &bull; Simulated enforcement
          </p>
        </div>

        {/* Category Filters */}
        <div className="flex flex-wrap gap-1 bg-zinc-950 p-1 rounded-lg border border-zinc-800">
          {(["ALL", "SAFETY", "BLAST_RADIUS", "SLA_PROTECTION", "SECURITY"] as const).map(
            (cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCategoryFilter(cat)}
                className={`px-2.5 py-1 rounded text-[10px] font-semibold transition-colors outline-none focus:ring-1 focus:ring-cyan-500 cursor-pointer ${
                  categoryFilter === cat
                    ? "bg-cyan-500/20 text-cyan-400 border border-cyan-500/40 font-bold"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {cat.replace(/_/g, " ")}
              </button>
            )
          )}
        </div>
      </div>

      {/* Policy Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-zinc-800 text-[10px] uppercase text-zinc-500 tracking-wider">
              <th className="pb-2 pr-3">Policy ID &amp; Name</th>
              <th className="pb-2 px-3">Rule Expression</th>
              <th className="pb-2 px-3">Sign-Off Level</th>
              <th className="pb-2 px-3">Status</th>
              <th className="pb-2 pl-3 text-right">Enforcement</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60">
            {filteredGuardrails.map((rule) => (
              <tr key={rule.id} className="hover:bg-zinc-950/40 transition-colors">
                {/* ID & Title */}
                <td className="py-3 pr-3 space-y-1 max-w-[240px]">
                  <div className="flex items-center gap-2">
                    <span className="text-cyan-400 font-bold">{rule.id}</span>
                    <span
                      className={`px-1.5 py-0.2 rounded text-[9px] uppercase border ${severityBadgeStyle(
                        rule.severity
                      )}`}
                    >
                      {rule.severity.replace(/_/g, " ")}
                    </span>
                  </div>
                  <p className="text-zinc-200 text-[11px] font-semibold leading-snug">
                    {rule.name}
                  </p>
                  <p className="text-zinc-500 text-[10px] leading-snug line-clamp-2">
                    {rule.description}
                  </p>
                </td>

                {/* Expression */}
                <td className="py-3 px-3 max-w-[220px]">
                  <code className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-purple-300 text-[10px] block break-all font-mono">
                    {rule.ruleExpression}
                  </code>
                </td>

                {/* Sign-Off */}
                <td className="py-3 px-3 whitespace-nowrap">
                  <span className="px-2 py-0.5 rounded text-[10px] bg-zinc-950 border border-zinc-800 text-zinc-300 font-bold uppercase">
                    {rule.requiredSignOff.replace(/_/g, " ")}
                  </span>
                </td>

                {/* Evaluation Status */}
                <td className="py-3 px-3 whitespace-nowrap">
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] uppercase font-bold border ${statusBadgeStyle(
                      rule.evaluationStatus
                    )}`}
                  >
                    {rule.evaluationStatus}
                  </span>
                </td>

                {/* Toggle Action */}
                <td className="py-3 pl-3 text-right whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleGuardrail(rule.id)}
                    aria-label={`Toggle active state for policy ${rule.id}`}
                    className={`px-2.5 py-1 rounded text-[10px] font-bold uppercase border transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer ${
                      rule.isActive
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/25"
                        : "bg-zinc-800 border-zinc-700 text-zinc-500 hover:text-zinc-300"
                    }`}
                  >
                    {rule.isActive ? "ACTIVE" : "INACTIVE"}
                  </button>
                </td>
              </tr>
            ))}

            {filteredGuardrails.length === 0 && (
              <tr>
                <td colSpan={5} className="py-6 text-center text-zinc-500 italic">
                  No policy guardrails found for selected category filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <p className="text-[10px] text-zinc-600 italic">
        * Note: Policy rules operate on deterministic seed logic. Toggling guardrails logs a simulated policy evaluation event.
      </p>
    </div>
  );
}
