"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { hasDemoViewerMembership } from "@/services/mappers/remediation-mapper";
import { useDemoStore } from "@/stores/demo-store";
import { useIncidentStore } from "@/stores/incident-store";
import { LifecycleLineageBar } from "@/components/common/LifecycleLineageBar";
import type { IncidentSeverity, IncidentStatus } from "@/types/incident";

function getSeverityBadgeStyle(severity: IncidentSeverity) {
  switch (severity) {
    case "CRITICAL":
      return "bg-red-500/10 border-red-500/30 text-red-400";
    case "HIGH":
      return "bg-orange-500/10 border-orange-500/30 text-orange-400";
    case "WARNING":
      return "bg-amber-500/10 border-amber-500/30 text-amber-400";
    case "MEDIUM":
      return "bg-blue-500/10 border-blue-500/30 text-blue-400";
    case "LOW":
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
    default:
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
  }
}

function getStatusBadgeStyle(status: IncidentStatus) {
  switch (status) {
    case "OPEN":
      return "bg-blue-500/10 border-blue-500/30 text-blue-400";
    case "REMEDIATING":
    case "EXECUTING_REMEDIATION":
      return "bg-cyan-500/10 border-cyan-500/30 text-cyan-400 animate-pulse";
    case "INVESTIGATING":
      return "bg-amber-500/10 border-amber-500/30 text-amber-400";
    case "IDENTIFIED":
      return "bg-purple-500/10 border-purple-500/30 text-purple-400";
    case "VERIFYING":
      return "bg-indigo-500/10 border-indigo-500/30 text-indigo-400 animate-pulse";
    case "RESOLVED":
      return "bg-emerald-500/10 border-emerald-500/30 text-emerald-400";
    case "ESCALATED_MANUAL_INTERVENTION":
      return "bg-rose-500/10 border-rose-500/30 text-rose-400";
    default:
      return "bg-zinc-500/10 border-zinc-500/30 text-zinc-400";
  }
}

/**
 * IncidentCommandDrawer Component - Sprint F5.2
 *
 * Slide-over incident command detail drawer providing deep-dive triage,
 * telemetry snippets, remediation action controls, and event timeline.
 */
export function IncidentCommandDrawer() {
  const router = useRouter();
  const {
    incidents,
    selectedIncidentId,
    isDrawerOpen,
    isLiveBackend,
    closeDrawer,
    acknowledgeIncident,
    triggerRemediation,
  } = useIncidentStore();
  const { user } = useAuth();
  const isDemoMode = useDemoStore((s) => s.isDemoMode);
  const canSimulateLocalDemo = isDemoMode && !isLiveBackend && !hasDemoViewerMembership(user);

  const activeIncident = incidents.find((i) => i.id === selectedIncidentId);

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

  if (!isDrawerOpen || !activeIncident) {
    return null;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Incident Command Detail for ${activeIncident.id}`}
      className="fixed inset-0 z-50 overflow-hidden"
    >
      {/* Backdrop */}
      <div
        onClick={closeDrawer}
        className="absolute inset-0 bg-black/60 backdrop-blur-xs transition-opacity"
      />

      {/* Slide-Over Drawer Container */}
      <div className="absolute inset-y-0 right-0 max-w-full flex pl-10">
        <div className="w-screen max-w-xl bg-zinc-900 border-l border-zinc-800 text-zinc-100 shadow-2xl flex flex-col justify-between overflow-y-auto">
          {/* Drawer Header */}
          <div className="p-6 border-b border-zinc-800 space-y-3 sticky top-0 bg-zinc-900/90 backdrop-blur-md z-10">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2">
                <span className="text-sm font-mono font-bold text-cyan-400">
                  {activeIncident.id}
                </span>
                <span
                  className={`px-2 py-0.5 rounded text-xs font-mono font-bold uppercase border ${getSeverityBadgeStyle(
                    activeIncident.severity
                  )}`}
                >
                  {activeIncident.severity}
                </span>
                <span
                  className={`px-2 py-0.5 rounded text-xs font-mono border ${getStatusBadgeStyle(
                    activeIncident.status
                  )}`}
                >
                  {activeIncident.status}
                </span>
              </div>

              {/* Close Button */}
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close Incident Command Drawer"
                className="p-1 rounded-lg hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            <h2 className="text-lg font-bold text-zinc-100 leading-snug">
              {activeIncident.title}
            </h2>
          </div>

          {/* Drawer Content Body */}
          <div className="p-6 space-y-6 flex-1">
            {/* Lifecycle Lineage Bar */}
            <LifecycleLineageBar
              activeIncidentId={activeIncident.id}
              activeServiceName={activeIncident.service}
              activeRcaSessionId={
                activeIncident.id === "INC-9041"
                  ? "rca-session-9041"
                  : `rca-session-${activeIncident.id.replace("INC-", "")}`
              }
              activeRemediationPlanId={
                activeIncident.id === "INC-9041"
                  ? "rem-plan-9041"
                  : `rem-plan-${activeIncident.id.replace("INC-", "")}`
              }
              activeApprovalRequestId={
                activeIncident.id === "INC-9041"
                  ? "REQ-APP-9041"
                  : `REQ-APP-${activeIncident.id.replace("INC-", "")}`
              }
              currentStage="incident"
            />

            {/* Quick Deep Navigation Actions */}
            <div className="p-3 rounded-xl bg-zinc-950/80 border border-zinc-800 space-y-2 font-mono">
              <span className="text-[10px] font-bold text-zinc-500 uppercase tracking-wider block">
                Lifecycle Investigations
              </span>
              <div className="flex flex-wrap gap-2">
                <Link
                  href={`/dashboard/topology?service=${encodeURIComponent(activeIncident.service)}`}
                  className="px-2.5 py-1.5 rounded-lg bg-sky-500/10 border border-sky-500/30 text-sky-400 hover:bg-sky-500/20 text-xs font-semibold transition-colors"
                >
                  View Topology Map &rarr;
                </Link>
                <Link
                  href={`/dashboard/ai-reasoning?incident=${encodeURIComponent(activeIncident.id)}${activeIncident.service ? `&service=${encodeURIComponent(activeIncident.service)}` : ""}`}
                  className="px-2.5 py-1.5 rounded-lg bg-purple-500/10 border border-purple-500/30 text-purple-400 hover:bg-purple-500/20 text-xs font-semibold transition-colors"
                >
                  Analyze Root Cause &rarr;
                </Link>
                <Link
                  href={`/dashboard/remediation?incident=${encodeURIComponent(activeIncident.id)}${activeIncident.service ? `&service=${encodeURIComponent(activeIncident.service)}` : ""}`}
                  className="px-2.5 py-1.5 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 hover:bg-cyan-500/20 text-xs font-semibold transition-colors"
                >
                  Open Remediation Plan &rarr;
                </Link>
              </div>
            </div>

            {/* Metadata Summary Card */}
            <div className="p-4 rounded-xl bg-zinc-950/60 border border-zinc-800 space-y-3 font-mono text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <span className="text-zinc-500 block">Service Name</span>
                  <span className="text-zinc-100 font-semibold">{activeIncident.service}</span>
                </div>
                <div>
                  <span className="text-zinc-500 block">Environment</span>
                  <span className="text-zinc-100 capitalize">{activeIncident.environment}</span>
                </div>
                <div>
                  <span className="text-zinc-500 block">Impacted SLA</span>
                  <span className="text-zinc-200">{activeIncident.impactedSla}</span>
                </div>
                <div>
                  <span className="text-zinc-500 block">Acknowledged By</span>
                  <span className={activeIncident.acknowledgedBy ? "text-cyan-400 font-semibold" : "text-zinc-500 italic"}>
                    {activeIncident.acknowledgedBy || "Unacknowledged"}
                  </span>
                </div>
              </div>

              {/* Blast Radius Meter */}
              <div className="pt-2 border-t border-zinc-800/60 space-y-1">
                <div className="flex justify-between text-[11px]">
                  <span className="text-zinc-500">Blast Radius Score</span>
                  <span className="text-cyan-400 font-bold">{activeIncident.blastRadiusScore}%</span>
                </div>
                <div className="w-full h-2 bg-zinc-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-cyan-500 to-red-500"
                    style={{ width: `${activeIncident.blastRadiusScore}%` }}
                  />
                </div>
              </div>
            </div>

            {/* AI Root Cause & Log Telemetry Snippet */}
            <div className="space-y-2">
              <h3 className="text-xs font-bold text-zinc-300 font-mono uppercase tracking-wider">
                AI Root Cause &amp; Telemetry Excerpt
              </h3>
              <div className="p-3.5 rounded-xl bg-zinc-950 border border-cyan-500/20 text-xs font-mono space-y-2">
                <p className="text-cyan-300 leading-relaxed">
                  💡 {activeIncident.rootCauseSummary}
                </p>
                {activeIncident.logSnippet && (
                  <pre className="p-2.5 rounded bg-black/60 border border-zinc-800 text-[11px] text-zinc-400 overflow-x-auto whitespace-pre-wrap">
                    {activeIncident.logSnippet}
                  </pre>
                )}
              </div>
            </div>

            {/* Remediation Status Card */}
            <div className="p-4 rounded-xl bg-zinc-950/60 border border-zinc-800 space-y-2">
              <h3 className="text-xs font-bold text-zinc-300 font-mono uppercase tracking-wider">
                Remediation Policy Status
              </h3>
              <p
                className={`text-xs font-mono font-semibold ${
                  activeIncident.status === "RESOLVED"
                    ? "text-emerald-400"
                    : activeIncident.status === "REMEDIATING"
                    ? "text-cyan-400 animate-pulse"
                    : "text-amber-400"
                }`}
              >
                {activeIncident.remediationStatus}
              </p>
            </div>


            {/* Event Timeline Stream */}
            <div className="space-y-3">
              <h3 className="text-xs font-bold text-zinc-300 font-mono uppercase tracking-wider">
                Event Timeline Stream
              </h3>
              <div className="space-y-2.5 font-mono text-xs">
                {activeIncident.events.map((evt) => (
                  <div
                    key={evt.id}
                    className="p-3 rounded-lg bg-zinc-950/40 border border-zinc-800/60 space-y-1"
                  >
                    <div className="flex items-center justify-between text-[10px] text-zinc-500">
                      <span className="text-cyan-400 font-semibold">{evt.actor}</span>
                      <span>{evt.timestamp}</span>
                    </div>
                    <p className="text-zinc-200 text-xs">{evt.message}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Drawer Footer Actions */}
          <div className="p-4 border-t border-zinc-800 bg-zinc-950/90 backdrop-blur-md flex flex-wrap items-center justify-end gap-3 sticky bottom-0 z-10">
            {!activeIncident.acknowledgedBy && canSimulateLocalDemo && (
              <button
                type="button"
                onClick={() => acknowledgeIncident(activeIncident.id)}
                aria-label="Acknowledge Incident"
                className="px-3.5 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
              >
                Acknowledge (Local Demo)
              </button>
            )}

            <button
              type="button"
              onClick={() => {
                if (canSimulateLocalDemo) {
                  triggerRemediation(activeIncident.id);
                }
                closeDrawer();
                router.push(`/dashboard/remediation?incident=${encodeURIComponent(activeIncident.id)}${activeIncident.service ? `&service=${encodeURIComponent(activeIncident.service)}` : ""}`);
              }}
              aria-label="Inspect Remediation Plan"
              className="px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-zinc-950 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer shadow-lg shadow-cyan-500/20"
            >
              {canSimulateLocalDemo ? "Simulate Remediation Policy" : "Open Remediation Plan →"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
