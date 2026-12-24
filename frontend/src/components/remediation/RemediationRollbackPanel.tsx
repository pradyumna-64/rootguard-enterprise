"use client";

import React from "react";
import { useAuth } from "@/lib/auth-context";
import { getRetryEligibility } from "@/services/mappers/remediation-mapper";
import { useDemoStore } from "@/stores/demo-store";
import { useGovernanceStore } from "@/stores/governance-store";
import { useRemediationStore } from "@/stores/remediation-store";

/**
 * RemediationRollbackPanel — Sprint F5.5 & Stage 1A.2.4-B
 *
 * Displays rollback strategy, live retry metadata/error diagnostics,
 * and permission/state-gated backend retry execution controls.
 */
export function RemediationRollbackPanel() {
  const {
    plans,
    activePlanId,
    isLiveBackend,
    isRetrying,
    retryError,
    retryNotice,
    retryExecution,
    triggerPlanRollback,
  } = useRemediationStore();
  const { user, activeOrg } = useAuth();
  const { approvalRequests } = useGovernanceStore();
  const isDemoMode = useDemoStore((s) => s.isDemoMode);

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;

  if (!activePlan) return null;

  const rollback = activePlan.rollbackStrategy;
  const isFailureState =
    activePlan.status === "ROLLBACK_REQUIRED" || activePlan.status === "FAILED";
  const linkedGovReq = approvalRequests.find(
    (req) =>
      (activePlan.governanceRequestId && req.id === activePlan.governanceRequestId) ||
      req.incidentId === activePlan.incidentId
  );

  const eligibility = getRetryEligibility({
    user,
    activeOrgId: activeOrg?.id,
    plan: activePlan,
    governanceSignOffLevel: linkedGovReq?.requiredRole,
  });

  const retryCount = activePlan.retryCount ?? 0;
  const maxRetries = activePlan.maxRetries ?? 3;
  const hasPersistedExecution = Boolean(activePlan.executionRecordId);

  return (
    <div
      role="region"
      aria-label="Rollback Strategy & Emergency Reversion Plan"
      className={`p-5 rounded-xl border backdrop-blur-md shadow-xl space-y-4 transition-colors font-mono ${
        isFailureState
          ? "bg-red-950/20 border-red-500/40"
          : "bg-zinc-900/60 border-zinc-800"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60">
        <div className="flex items-center gap-2">
          <span
            className={`w-2 h-2 rounded-full ${
              isFailureState ? "bg-red-500 animate-ping" : "bg-amber-400"
            }`}
          />
          <h3 className="text-sm font-bold text-zinc-100 tracking-tight">
            Rollback Strategy &amp; Retry Control
          </h3>
        </div>
        <span className="text-[10px] text-zinc-500">
          {hasPersistedExecution ? (
            <>
              Retries:{" "}
              <strong className="text-amber-400">
                {retryCount}/{maxRetries}
              </strong>
            </>
          ) : (
            <>
              Est Rollback:{" "}
              <strong className="text-amber-400">{rollback.estimatedRollbackMinutes} min</strong>
            </>
          )}
        </span>
      </div>

      {/* Live Execution Diagnostics */}
      {hasPersistedExecution && (
        <div className="p-3 rounded-lg bg-zinc-950/70 border border-zinc-800 space-y-1.5 text-[11px]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-zinc-500">
              Backend Status:{" "}
              <strong className="text-zinc-200">{activePlan.executionStatus || activePlan.status}</strong>
            </span>
            {activePlan.healthVerificationStatus && (
              <span className="text-zinc-500">
                Verification:{" "}
                <strong className="text-cyan-300">{activePlan.healthVerificationStatus}</strong>
              </span>
            )}
          </div>
          {activePlan.verificationDeadlineAt && (
            <div className="text-zinc-500">
              Verification Deadline:{" "}
              <span className="text-zinc-300">
                {new Date(activePlan.verificationDeadlineAt).toLocaleString()}
              </span>
            </div>
          )}
          {activePlan.lastError && (
            <div className="p-2 rounded bg-red-950/40 border border-red-500/30 text-red-300 break-words">
              Last Error: {activePlan.lastError}
            </div>
          )}
        </div>
      )}

      {/* Rollback Title */}
      <div>
        <h4 className="text-xs md:text-sm font-bold text-zinc-200">
          {rollback.rollbackTitle}
        </h4>
      </div>

      {/* Trigger Conditions */}
      <div className="space-y-1.5">
        <span className="text-[10px] text-red-400 font-bold uppercase tracking-wider block">
          Rollback Trigger Conditions
        </span>
        <ul className="space-y-1 pl-1">
          {rollback.triggerConditions.map((cond, idx) => (
            <li key={idx} className="flex items-start gap-2 text-xs text-zinc-400">
              <span className="text-red-400 font-bold shrink-0">•</span>
              <span>{cond}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Step-by-Step Procedure */}
      <div className="space-y-1.5 pt-1">
        <span className="text-[10px] text-amber-400 font-bold uppercase tracking-wider block">
          Execution Steps Sequence
        </span>
        <div className="space-y-1.5">
          {rollback.executionSteps.map((step, idx) => (
            <div
              key={idx}
              className="p-2.5 rounded-lg bg-zinc-950/80 border border-zinc-800 text-xs text-zinc-300 flex items-start gap-2"
            >
              <span className="text-[10px] font-bold text-amber-400 shrink-0">
                Step {idx + 1}
              </span>
              <span className="leading-snug">{step}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Retry Feedback */}
      {retryError && (
        <div
          role="alert"
          className="p-2.5 rounded-lg bg-red-950/40 border border-red-500/40 text-xs text-red-300"
        >
          Retry Failed: {retryError}
        </div>
      )}
      {retryNotice && !retryError && (
        <div
          role="status"
          className="p-2.5 rounded-lg bg-emerald-950/30 border border-emerald-500/40 text-xs text-emerald-300"
        >
          {retryNotice}
        </div>
      )}

      {/* Backend Retry Control or Strictly Local Demo Fallback */}
      <div className="pt-2 border-t border-zinc-800/40 space-y-2">
        {hasPersistedExecution ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10px] text-zinc-500">
                Execution ID: {activePlan.executionRecordId}
              </span>
              <button
                type="button"
                disabled={isRetrying || !eligibility.eligible}
                onClick={() => retryExecution(activePlan.executionRecordId!)}
                className={`text-xs font-bold px-3.5 py-1.5 rounded-lg border transition-colors ${
                  isRetrying || !eligibility.eligible
                    ? "bg-zinc-900 border-zinc-700 text-zinc-500 cursor-not-allowed"
                    : "bg-cyan-500/15 border-cyan-500/40 text-cyan-300 hover:bg-cyan-500/25 cursor-pointer"
                }`}
              >
                {isRetrying ? "Retrying Execution..." : "Retry Failed Remediation"}
              </button>
            </div>
            {!eligibility.eligible && eligibility.reason && (
              <p className="text-[10px] text-zinc-400">
                Retry unavailable: {eligibility.reason}
              </p>
            )}
          </>
        ) : isDemoMode && !isLiveBackend ? (
          <div className="flex items-center justify-between">
            <span className="text-[10px] text-zinc-600">
              Local demonstration mode only
            </span>
            {activePlan.status === "ROLLBACK_REQUIRED" ? (
              <span className="text-xs font-bold text-red-400 bg-red-500/10 border border-red-500/30 px-3 py-1 rounded-lg">
                ⚠ Rollback Protocol Triggered
              </span>
            ) : (
              <button
                type="button"
                onClick={() => triggerPlanRollback(activePlan.id)}
                className="text-xs font-bold text-red-400 bg-red-500/10 border border-red-500/30 hover:bg-red-500/20 px-3 py-1.5 rounded-lg transition-colors"
              >
                Simulate Emergency Rollback Trigger
              </button>
            )}
          </div>
        ) : (
          <span className="text-[10px] text-zinc-500 block">
            Waiting for approved execution record before runtime retry controls unlock.
          </span>
        )}
      </div>
    </div>
  );
}
