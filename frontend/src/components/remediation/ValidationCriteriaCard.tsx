"use client";

import React from "react";
import { useRemediationStore } from "@/stores/remediation-store";
import type { ValidationCriterion } from "@/types/remediation";

function statusBadge(status: ValidationCriterion["currentStatus"]): { label: string; color: string } {
  switch (status) {
    case "PASSED":
      return { label: "PASSED", color: "text-emerald-400 border-emerald-500/40 bg-emerald-500/10" };
    case "FAILED":
      return { label: "FAILED", color: "text-red-400 border-red-500/40 bg-red-500/10" };
    case "UNVERIFIED":
      return { label: "UNVERIFIED", color: "text-amber-300 border-amber-500/40 bg-amber-500/15" };
    default:
      return { label: "PENDING", color: "text-cyan-400 border-cyan-500/40 bg-cyan-500/10" };
  }
}

function healthScoreBadgeColor(verificationStatus?: string, planStatus?: string): string {
  const norm = (verificationStatus || "").trim().toUpperCase();
  if (norm === "PASSED" || planStatus === "COMPLETED") {
    return "border-emerald-500/40 bg-emerald-500/10 text-emerald-400";
  }
  if (norm === "FAILED" || planStatus === "ROLLBACK_REQUIRED") {
    return "border-red-500/40 bg-red-500/10 text-red-400";
  }
  return "border-amber-500/40 bg-amber-500/10 text-amber-300";
}

/**
 * ValidationCriteriaCard — Sprint F5.5
 *
 * Post-remediation telemetry validation assertions checklist showing target thresholds and status.
 */
export function ValidationCriteriaCard() {
  const { plans, activePlanId } = useRemediationStore();

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;

  if (!activePlan) return null;

  return (
    <div
      role="region"
      aria-label="Post-Remediation Telemetry Validation Criteria"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4 font-mono"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-cyan-400" />
          <h3 className="text-sm font-bold text-zinc-100 tracking-tight">
            Post-Remediation Validation Criteria
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {activePlan.healthVerificationStatus && (
            <span className="text-[10px] font-bold px-2 py-0.5 rounded border border-zinc-700 bg-zinc-950 text-zinc-300">
              Status: {activePlan.healthVerificationStatus}
            </span>
          )}
          {activePlan.healthScorePost !== undefined && (
            <span
              className={`text-[10px] font-bold px-2 py-0.5 rounded border ${healthScoreBadgeColor(
                activePlan.healthVerificationStatus,
                activePlan.status
              )}`}
            >
              Health Score: {activePlan.healthScorePost.toFixed(1)}/100
            </span>
          )}
          <span className="text-[10px] text-zinc-500">
            {activePlan.validationCriteria.length} Metric Assertions
          </span>
        </div>

      </div>

      {/* Criteria Checklist */}
      <div className="space-y-2">
        {activePlan.validationCriteria.map((item) => {
          const badge = statusBadge(item.currentStatus);
          return (
            <div
              key={item.id}
              className="p-3 rounded-lg bg-zinc-950/60 border border-zinc-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
            >
              <div className="space-y-0.5 min-w-0">
                <span className="text-xs font-bold text-cyan-300 block truncate">
                  {item.metricOrLogQuery}
                </span>
                <span className="text-[10px] text-zinc-500 block">
                  Target Threshold: <strong className="text-zinc-300">{item.targetThreshold}</strong>
                </span>
              </div>

              <span
                className={`text-[10px] font-bold px-2 py-0.5 rounded border shrink-0 ${badge.color}`}
              >
                {badge.label}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
