"use client";

import React from "react";
import { useGovernanceStore } from "@/stores/governance-store";
import { useIncidentStore } from "@/stores/incident-store"; // F5.2 READ-ONLY
import { useRemediationStore } from "@/stores/remediation-store"; // F5.5 READ-ONLY
import { useDemoStore } from "@/stores/demo-store";
import { LifecycleLineageBar } from "@/components/common/LifecycleLineageBar";

/**
 * GovernanceHeader — Sprint F5.6
 *
 * Top-level control header for Policy & Governance dashboard.
 * Contains simulated SOC2 compliance posture badge, emergency brake demonstration switch,
 * pending approval counter, and visual lifecycle lineage bar.
 */
export function GovernanceHeader() {
  const {
    guardrails,
    approvalRequests,
    selectedRequestId,
    emergencyBrakeActive,
    toggleEmergencyBrake,
  } = useGovernanceStore();

  const { incidents } = useIncidentStore(); // READ-ONLY F5.2
  const { plans } = useRemediationStore(); // READ-ONLY F5.5

  const activeGuardrailsCount = guardrails.filter((g) => g.isActive).length;
  const pendingRequestsCount = approvalRequests.filter(
    (r) => r.status === "PENDING"
  ).length;

  const isDemoMode = useDemoStore((s) => s.isDemoMode);

  const activeRequest =
    approvalRequests.find((r) => r.id === selectedRequestId) ||
    approvalRequests.find((r) => r.incidentId === selectedRequestId) ||
    approvalRequests[0] ||
    null;
  const linkedIncident = incidents.find((i) => i.id === activeRequest?.incidentId) || (isDemoMode ? incidents[0] : null) || null;
  const linkedPlan = plans.find((p) => p.id === activeRequest?.remediationPlanId) || (isDemoMode ? plans[0] : null) || null;

  const targetIncidentId = activeRequest?.incidentId || linkedIncident?.id || (isDemoMode ? "INC-9041" : "");
  const targetServiceName = activeRequest?.serviceName || linkedIncident?.service || (targetIncidentId === "INC-9041" ? "payment-gateway" : (targetIncidentId ? "my-checkout-service" : ""));
  const targetRcaSessionId = activeRequest?.rcaSessionId || (targetIncidentId ? (targetIncidentId.startsWith("INC-") ? `rca-session-${targetIncidentId.replace("INC-", "")}` : "rca-session-9041") : "");
  const targetRemediationPlanId = activeRequest?.remediationPlanId || linkedPlan?.id || (targetIncidentId ? (targetIncidentId.startsWith("INC-") ? `rem-plan-${targetIncidentId.replace("INC-", "")}` : "rem-plan-9041") : "");
  const targetApprovalRequestId = activeRequest?.id || (targetIncidentId ? (targetIncidentId.startsWith("INC-") ? `REQ-APP-${targetIncidentId.replace("INC-", "")}` : "REQ-APP-9041") : "");


  return (
    <div className="space-y-4">
      {/* Lifecycle Lineage Bar */}
      <LifecycleLineageBar
        activeIncidentId={targetIncidentId}
        activeServiceName={targetServiceName}
        activeRcaSessionId={targetRcaSessionId}
        activeRemediationPlanId={targetRemediationPlanId}
        activeApprovalRequestId={targetApprovalRequestId}
        currentStage="governance"
      />

      {/* Header Container */}
      <div
        role="region"
        aria-label="Policy & Governance Header Controls"
        className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col lg:flex-row lg:items-center justify-between gap-5 font-mono text-xs"
      >
        {/* Left Section — Status & Title */}
        <div className="space-y-2 flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 font-bold text-[11px] uppercase tracking-wider">
              98.2% Simulated SOC2 Compliance
            </span>
            <span className="px-2.5 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 text-[11px]">
              {activeGuardrailsCount} Active Guardrails
            </span>
            {pendingRequestsCount > 0 ? (
              <span className="px-2.5 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/40 text-amber-400 font-bold text-[11px] animate-pulse">
                {pendingRequestsCount} Pending HITL Approval{pendingRequestsCount > 1 ? "s" : ""}
              </span>
            ) : (
              <span className="px-2.5 py-0.5 rounded-full bg-zinc-800 border border-zinc-700 text-zinc-400 text-[11px]">
                0 Pending Approvals
              </span>
            )}
          </div>

          <h2 className="text-base md:text-lg font-bold text-zinc-100 leading-snug">
            Policy Guardrails &amp; Human-in-the-Loop Governance
          </h2>
          <p className="text-[11px] text-zinc-400 leading-relaxed">
            Deterministic policy verification, multi-signature approval queue &amp; append-only audit trail demonstration.
          </p>
        </div>

        {/* Right Section — Emergency Brake Demonstration Switch */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 shrink-0">
          <div
            className={`p-3 rounded-xl border flex items-center justify-between gap-3 ${
              emergencyBrakeActive
                ? "bg-red-500/15 border-red-500/40 text-red-300 ring-1 ring-red-500/30"
                : "bg-zinc-950/80 border-zinc-800 text-zinc-300"
            }`}
          >
            <div className="space-y-0.5 text-left">
              <span className="text-[10px] uppercase font-bold tracking-wider text-zinc-400 block">
                Emergency Brake (Demonstration Switch)
              </span>
              <span className="text-xs font-bold block">
                {emergencyBrakeActive
                  ? "GLOBAL BRAKE ACTIVATED — ALL ACTIONS HALTED"
                  : "Normal Autonomous Operations Active"}
              </span>
            </div>

            <button
              type="button"
              onClick={toggleEmergencyBrake}
              aria-label={
                emergencyBrakeActive
                  ? "Disengage Emergency Brake Switch"
                  : "Engage Emergency Brake Switch"
              }
              className={`px-3.5 py-2 rounded-lg text-xs font-bold font-mono transition-all outline-none focus:ring-2 focus:ring-red-500 cursor-pointer ${
                emergencyBrakeActive
                  ? "bg-red-500 hover:bg-red-400 text-zinc-950 shadow-lg shadow-red-500/20"
                  : "bg-zinc-800 hover:bg-red-900/50 text-red-400 border border-red-500/30"
              }`}
            >
              {emergencyBrakeActive ? "DISENGAGE BRAKE" : "ENGAGE BRAKE"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
