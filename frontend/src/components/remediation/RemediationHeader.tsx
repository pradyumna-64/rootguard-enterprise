"use client";

import React, { useEffect } from "react";
import { useRemediationStore } from "@/stores/remediation-store";
import { useIncidentStore } from "@/stores/incident-store"; // F5.2 READ-ONLY
import { useAiReasoningStore } from "@/stores/ai-reasoning-store"; // F5.4 READ-ONLY
import { useGovernanceStore } from "@/stores/governance-store";
import { useAuth } from "@/lib/auth-context";
import { LifecycleLineageBar } from "@/components/common/LifecycleLineageBar";
import type { RemediationPlanStatus, RemediationRiskLevel } from "@/types/remediation";

function statusDisplayMeta(
  status: RemediationPlanStatus,
  executionStatus?: string
): { label: string; color: string } {
  const canonical = (executionStatus || "").trim().toUpperCase();
  switch (status) {
    case "COMPLETED":
      return { label: "SUCCESS", color: "text-emerald-400" };
    case "FAILED":
      return { label: canonical || "FAILED", color: "text-red-400" };
    case "ROLLBACK_REQUIRED":
      return { label: canonical === "FAILED_ROLLBACK" ? "FAILED ROLLBACK" : "ROLLBACK REQUIRED", color: "text-red-400" };
    case "VERIFYING":
      return { label: "VERIFYING", color: "text-indigo-400" };
    case "PENDING":
      return { label: canonical || "PENDING", color: "text-amber-400" };
    case "EXECUTION_SIMULATED":
      return { label: canonical === "EXECUTING" ? "EXECUTING" : "EXECUTION SIMULATED", color: "text-cyan-400" };
    default:
      return { label: status.replace(/_/g, " "), color: "text-amber-400" };
  }
}

function riskBadgeStyles(level: RemediationRiskLevel): string {
  switch (level) {
    case "LOW":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
    case "MEDIUM":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10";
    case "HIGH":
      return "text-orange-400 border-orange-500/40 bg-orange-500/10";
    case "CRITICAL":
      return "text-red-400 border-red-500/40 bg-red-500/10";
  }
}

export function RemediationHeader() {
  const {
    plans,
    activePlanId,
    selectPlan,
    isLoading,
    isRetrying,
    setOrganizationContext,
  } = useRemediationStore();
  const { incidents } = useIncidentStore(); // READ-ONLY F5.2
  const { sessions } = useAiReasoningStore(); // READ-ONLY F5.4
  const { approvalRequests } = useGovernanceStore();
  const { activeOrg } = useAuth();

  useEffect(() => {
    setOrganizationContext(activeOrg?.id ?? null);
  }, [activeOrg?.id, setOrganizationContext]);

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;
  const linkedIncident = activePlan
    ? incidents.find((i) => i.id === activePlan.incidentId) ?? null
    : null;
  const linkedRcaSession = activePlan
    ? sessions.find((s) => s.id === activePlan.rcaSessionId) ?? null
    : null;
  const linkedGovernanceReq = activePlan
    ? approvalRequests.find((r) => r.incidentId === activePlan.incidentId)
    : null;
  const governanceReqId = linkedGovernanceReq
    ? linkedGovernanceReq.id
    : activePlan
    ? `REQ-APP-${activePlan.incidentId.replace("INC-", "")}`
    : undefined;

  return (
    <div className="space-y-4">
      {activePlan && (
        <LifecycleLineageBar
          activeIncidentId={activePlan.incidentId}
          activeServiceName={activePlan.serviceName}
          activeRcaSessionId={activePlan.rcaSessionId}
          activeRemediationPlanId={activePlan.id}
          activeApprovalRequestId={governanceReqId}
          currentStage="remediation"
        />
      )}

      <div
        role="region"
        aria-label="Remediation Plan Header Controls"
        className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col md:flex-row md:items-start justify-between gap-5"
      >
        {/* Left — Target Plan Selector & Lineage Info */}
        <div className="space-y-2 flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <label
              htmlFor="remediation-plan-select"
              className="text-[11px] font-mono text-zinc-400 font-semibold uppercase tracking-wider shrink-0"
            >
              Target Remediation Plan
            </label>
            <select
              id="remediation-plan-select"
              aria-label="Select target remediation plan"
              value={activePlanId ?? ""}
              onChange={(e) => selectPlan(e.target.value ? e.target.value : null)}
              className="bg-zinc-950 border border-zinc-700 text-cyan-400 font-mono font-bold text-xs rounded-lg px-3 py-1.5 outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer transition-colors hover:border-zinc-600"
            >
              {plans.map((p) => (
                <option key={p.id} value={p.id} className="bg-zinc-900 text-zinc-100">
                  {p.id} — {p.serviceName} ({p.overallRiskLevel} RISK)
                </option>
              ))}
              {plans.length === 0 && (
                <option value="" disabled>
                  No remediation plans available
                </option>
              )}
            </select>

            {/* Quick deselect button */}
            {activePlanId && (
              <button
                onClick={() => selectPlan(null)}
                className="text-[10px] font-mono text-zinc-500 hover:text-zinc-300 underline"
              >
                Clear selection
              </button>
            )}
          </div>

          {activePlan ? (
            <>
              <h2 className="text-sm md:text-base font-bold text-zinc-100 font-mono leading-snug line-clamp-2">
                {activePlan.title}
              </h2>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-mono text-zinc-500">
                <span>
                  Target Service:{" "}
                  <span className="text-cyan-400 font-semibold">{activePlan.serviceName}</span>
                </span>
                <span>•</span>
                <span>
                  Incident:{" "}
                  <span className="text-zinc-300 font-semibold">
                    {activePlan.incidentId}
                    {linkedIncident && ` (${linkedIncident.severity})`}
                  </span>
                </span>
                <span>•</span>
                <span>
                  RCA Session:{" "}
                  <span className="text-purple-400 font-semibold">
                    {activePlan.rcaSessionId}
                    {linkedRcaSession && ` (${linkedRcaSession.overallConfidenceScore}% conf)`}
                  </span>
                </span>
              </div>
            </>
          ) : (
            <p className="text-sm font-mono text-zinc-500 italic">
              No active remediation plan selected. Choose a target plan above.
            </p>
          )}
        </div>

        {/* Right — Risk & Execution Status Badges */}
        {activePlan ? (
          <div className="flex items-stretch gap-3 shrink-0 font-mono">
            {/* Risk Score */}
            <div className="flex flex-col items-center justify-center px-4 py-3 rounded-xl bg-zinc-950/80 border border-zinc-800 min-w-[100px]">
              <span className="text-[9px] text-zinc-500 uppercase tracking-widest mb-1">
                Risk Score
              </span>
              <div className="flex items-baseline gap-1">
                <span className="text-2xl font-black text-zinc-100 leading-none">
                  {activePlan.overallPlanRiskScore}
                </span>
                <span className="text-[10px] text-zinc-600">/100</span>
              </div>
              <span
                className={`mt-1 text-[9px] font-bold px-1.5 py-0.5 rounded border uppercase ${riskBadgeStyles(
                  activePlan.overallRiskLevel
                )}`}
              >
                {activePlan.overallRiskLevel} RISK
              </span>
            </div>

            {/* Execution Status */}
            <div className="flex flex-col items-center justify-center px-4 py-3 rounded-xl bg-zinc-950/80 border border-zinc-800 min-w-[160px]">
              <span className="text-[9px] text-zinc-500 uppercase tracking-widest mb-1">
                Execution Status
              </span>
              {(() => {
                const meta = statusDisplayMeta(activePlan.status, activePlan.executionStatus);
                return (
                  <span className={`text-xs font-bold uppercase tracking-wide ${meta.color}`}>
                    {isRetrying ? "RETRYING..." : isLoading ? "LOADING..." : meta.label}
                  </span>
                );
              })()}
              <span className="text-[9px] text-zinc-500 font-mono mt-1">
                {activePlan.executionRecordId || "Demonstration state"}
                {activePlan.executionRecordId &&
                  activePlan.retryCount !== undefined &&
                  activePlan.maxRetries !== undefined &&
                  ` · Retry ${activePlan.retryCount}/${activePlan.maxRetries}`}
              </span>
            </div>

          </div>
        ) : (
          <div className="flex items-center px-4 py-3 rounded-xl bg-zinc-950/40 border border-zinc-800 text-xs font-mono text-zinc-600 italic shrink-0">
            No plan selected
          </div>
        )}
      </div>
    </div>
  );
}
