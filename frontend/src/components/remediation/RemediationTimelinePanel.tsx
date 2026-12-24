"use client";

import React from "react";
import { useDemoStore } from "@/stores/demo-store";
import { useRemediationStore } from "@/stores/remediation-store";
import type { RemediationActionItem, RemediationActionStatus, RemediationRiskLevel } from "@/types/remediation";

const PHASES = [
  { id: "all" as const, label: "All Phases" },
  { id: "immediate" as const, label: "Immediate (0–15m)" },
  { id: "short_term" as const, label: "Short-Term (15–60m)" },
  { id: "long_term" as const, label: "Long-Term (>60m)" },
];

function actionTypeBadge(type: string): { label: string; color: string } {
  switch (type) {
    case "CONTAINMENT":
      return { label: "CONTAINMENT", color: "text-red-400 border-red-500/40 bg-red-500/10" };
    case "RECOVERY":
      return { label: "RECOVERY", color: "text-emerald-400 border-emerald-500/40 bg-emerald-500/10" };
    case "SCALING":
      return { label: "SCALING", color: "text-purple-400 border-purple-500/40 bg-purple-500/10" };
    case "ROLLBACK":
      return { label: "ROLLBACK", color: "text-amber-400 border-amber-500/40 bg-amber-500/10" };
    case "CONFIGURATION":
      return { label: "CONFIGURATION", color: "text-sky-400 border-sky-500/40 bg-sky-500/10" };
    case "VALIDATION":
      return { label: "VALIDATION", color: "text-cyan-400 border-cyan-500/40 bg-cyan-500/10" };
    default:
      return { label: type, color: "text-zinc-400 border-zinc-700 bg-zinc-800/40" };
  }
}

function riskColor(level: RemediationRiskLevel): string {
  switch (level) {
    case "LOW":
      return "text-emerald-400";
    case "MEDIUM":
      return "text-amber-400";
    case "HIGH":
      return "text-orange-400";
    case "CRITICAL":
      return "text-red-400";
  }
}

function statusBadgeStyles(status: RemediationActionStatus): string {
  switch (status) {
    case "COMPLETED":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
    case "EXECUTION_SIMULATED":
      return "text-cyan-400 border-cyan-500/40 bg-cyan-500/10";
    case "APPROVED":
      return "text-sky-400 border-sky-500/40 bg-sky-500/10";
    case "PENDING_APPROVAL":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10";
    case "FAILED":
    case "ROLLBACK_REQUIRED":
      return "text-red-400 border-red-500/40 bg-red-500/10";
    default:
      return "text-zinc-400 border-zinc-700 bg-zinc-800/40";
  }
}

function ActionCard({
  action,
  allowLocalSimulation,
  onUpdateStatus,
}: {
  action: RemediationActionItem;
  allowLocalSimulation: boolean;
  onUpdateStatus: (actionId: string, status: RemediationActionStatus) => void;
}) {
  const badge = actionTypeBadge(action.actionType);

  return (
    <div className="p-4 rounded-xl border border-zinc-800 bg-zinc-950/60 hover:border-zinc-700 transition-colors space-y-3 font-mono">
      {/* Header row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="w-6 h-6 rounded-full bg-zinc-900 border border-zinc-700 flex items-center justify-center text-xs font-black text-cyan-400">
            {action.stepNumber}
          </span>
          <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${badge.color}`}>
            {badge.label}
          </span>
          <span className="text-[10px] text-zinc-500 uppercase">
            Phase: <strong className="text-zinc-300">{action.phase.replace("_", " ")}</strong>
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`text-[10px] font-bold px-2 py-0.5 rounded border ${statusBadgeStyles(
              action.status
            )}`}
          >
            {action.status.replace(/_/g, " ")}
          </span>
        </div>
      </div>

      {/* Title & Description */}
      <div>
        <h4 className="text-sm font-bold text-zinc-100 leading-snug mb-1">
          {action.title}
        </h4>
        <p className="text-xs text-zinc-400 leading-relaxed">
          {action.description}
        </p>
      </div>

      {/* Target service & Command Snippet */}
      <div className="p-3 rounded-lg bg-zinc-900/80 border border-zinc-800 space-y-1.5">
        <div className="flex items-center justify-between text-[10px] text-zinc-500">
          <span>Target Service: <span className="text-cyan-400 font-bold">{action.targetService}</span></span>
          <span>Est Duration: <span className="text-zinc-300">{action.estimatedDurationMinutes} min</span></span>
        </div>
        <div className="bg-zinc-950 p-2.5 rounded border border-zinc-800/80 overflow-x-auto">
          <code className="text-xs text-emerald-400 font-mono select-all">
            $ {action.commandSnippet}
          </code>
        </div>
      </div>

      {/* Meta Footer & Approval Simulation Controls */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 pt-2 border-t border-zinc-800/40">
        <div className="flex flex-wrap items-center gap-3 text-[10px]">
          <span>
            Risk: <strong className={riskColor(action.riskLevel)}>{action.riskLevel}</strong>
          </span>
          <span>•</span>
          <span>
            Required Role:{" "}
            <strong className="text-purple-400">
              {action.requiredApprovalRole === "AUTOMATED"
                ? "AUTOMATED (Simulated State)"
                : action.requiredApprovalRole}
            </strong>
          </span>
        </div>

        {/* State Transition Actions (Strictly local demo mode without live backend execution) */}
        <div className="flex items-center gap-2 self-end sm:self-auto">
          {allowLocalSimulation ? (
            <>
              {action.status === "RECOMMENDED" && (
                <button
                  onClick={() => onUpdateStatus(action.id, "PENDING_APPROVAL")}
                  className="text-[11px] font-bold px-3 py-1 rounded-lg bg-amber-500/15 border border-amber-500/40 text-amber-400 hover:bg-amber-500/25 transition-colors"
                >
                  Submit for Approval
                </button>
              )}

              {action.status === "PENDING_APPROVAL" && (
                <button
                  onClick={() => onUpdateStatus(action.id, "APPROVED")}
                  className="text-[11px] font-bold px-3 py-1 rounded-lg bg-sky-500/15 border border-sky-500/40 text-sky-400 hover:bg-sky-500/25 transition-colors"
                >
                  Approve Action ({action.requiredApprovalRole})
                </button>
              )}

              {(action.status === "APPROVED" || action.status === "RECOMMENDED") && (
                <button
                  onClick={() => onUpdateStatus(action.id, "EXECUTION_SIMULATED")}
                  className="text-[11px] font-bold px-3 py-1 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-cyan-400 hover:bg-cyan-500/25 transition-colors"
                >
                  Simulate Execution
                </button>
              )}

              {action.status === "EXECUTION_SIMULATED" && (
                <button
                  onClick={() => onUpdateStatus(action.id, "COMPLETED")}
                  className="text-[11px] font-bold px-3 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/25 transition-colors"
                >
                  Mark Verified &amp; Completed
                </button>
              )}
            </>
          ) : (
            action.status !== "COMPLETED" && (
              <span className="text-[10px] text-zinc-500">
                Governed by backend execution lifecycle
              </span>
            )
          )}

          {action.status === "COMPLETED" && (
            <span className="text-[10px] text-emerald-400 font-bold flex items-center gap-1">
              ✓ Verified &amp; Completed
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * RemediationTimelinePanel — Sprint F5.5
 *
 * Phased action timeline (Immediate 0-15m, Short-Term 15-60m, Long-Term >60m)
 * with interactive approval state simulation.
 */
export function RemediationTimelinePanel() {
  const { plans, activePlanId, activePhaseFilter, setPhaseFilter, updateActionStatus, isLiveBackend } =
    useRemediationStore();
  const isDemoMode = useDemoStore((s) => s.isDemoMode);

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;

  if (!activePlan) return null;

  const allowLocalSimulation = isDemoMode && !isLiveBackend && !activePlan.executionRecordId;

  const filteredActions = activePlan.actions.filter((a) => {
    if (activePhaseFilter === "all") return true;
    return a.phase === activePhaseFilter;
  });

  return (
    <div
      role="region"
      aria-label="Phased Remediation Action Timeline"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col space-y-4"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60 font-mono">
        <h3 className="text-sm font-bold text-zinc-100 tracking-tight">
          Phased Remediation Action Timeline
        </h3>
        <span className="text-[10px] text-zinc-600">
          Deterministic execution state transitions
        </span>
      </div>

      {/* Filter Tabs */}
      <div
        role="tablist"
        aria-label="Remediation phase filter tabs"
        className="flex items-center gap-1 p-1 rounded-lg bg-zinc-950/60 border border-zinc-800/40 font-mono"
      >
        {PHASES.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={activePhaseFilter === tab.id}
            onClick={() => setPhaseFilter(tab.id)}
            className={`flex-1 text-[11px] font-bold py-1.5 px-2 rounded-md transition-all duration-150 outline-none
              focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-900
              ${
                activePhaseFilter === tab.id
                  ? "bg-cyan-500/15 text-cyan-400 border border-cyan-500/30"
                  : "text-zinc-500 hover:text-zinc-300 hover:bg-zinc-800/40"
              }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Action List */}
      <div className="space-y-3 overflow-y-auto max-h-[520px] pr-1">
        {filteredActions.length === 0 ? (
          <p className="text-xs font-mono text-zinc-600 italic py-6 text-center">
            No remediation actions defined for this phase.
          </p>
        ) : (
          filteredActions.map((action) => (
            <ActionCard
              key={action.id}
              action={action}
              allowLocalSimulation={allowLocalSimulation}
              onUpdateStatus={(actId, status) =>
                updateActionStatus(activePlan.id, actId, status)
              }
            />
          ))
        )}
      </div>
    </div>
  );
}
