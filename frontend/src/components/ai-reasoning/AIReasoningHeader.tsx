"use client";

import React from "react";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import { useIncidentStore } from "@/stores/incident-store";
import { LifecycleLineageBar } from "@/components/common/LifecycleLineageBar";

/**
 * AIReasoningHeader — Sprint F5.4
 *
 * Control bar: incident selector (read-only from F5.2 useIncidentStore),
 * RCA confidence score badge, diagnostic status badge, and lifecycle lineage bar.
 */
export function AIReasoningHeader() {
  const { sessions, activeSessionId, selectSession } = useAiReasoningStore();
  const { incidents } = useIncidentStore(); // READ-ONLY — F5.2

  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;
  const hasActiveInIncidents = activeSession && incidents.some((inc) => inc.id === activeSession.incidentId);

  return (
    <div className="space-y-4">
      <LifecycleLineageBar
        activeIncidentId={activeSession?.incidentId || ""}
        activeServiceName={activeSession?.serviceName || ""}
        activeRcaSessionId={activeSession?.id || ""}
        activeRemediationPlanId={
          activeSession?.incidentId?.startsWith("INC-")
            ? `rem-plan-${activeSession.incidentId.replace("INC-", "")}`
            : ""
        }
        activeApprovalRequestId={
          activeSession?.incidentId?.startsWith("INC-")
            ? `REQ-APP-${activeSession.incidentId.replace("INC-", "")}`
            : ""
        }
        currentStage="rca"
      />

      <div
        role="region"
        aria-label="AI Reasoning Controls Header"
        className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col md:flex-row md:items-start justify-between gap-5"
      >
        {/* Left — Incident Selector & Root Cause Title */}
        <div className="space-y-2 flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <label
              htmlFor="ai-incident-select"
              className="text-[11px] font-mono text-zinc-400 font-semibold uppercase tracking-wider shrink-0"
            >
              Active Incident Target
            </label>
            <select
              id="ai-incident-select"
              aria-label="Select target incident for RCA diagnostic session"
              value={activeSession?.incidentId ?? ""}
              onChange={(e) => {
                const targetId = e.target.value;
                const match = sessions.find((s) => s.incidentId === targetId);
                if (match) {
                  selectSession(match.id);
                } else if (targetId) {
                  const matchInc = incidents.find((i) => i.id === targetId);
                  useAiReasoningStore.getState().loadRcaFromAdapter(targetId, matchInc?.service || "");
                } else {
                  selectSession(null);
                }
              }}
              className="bg-zinc-950 border border-zinc-700 text-cyan-400 font-mono font-bold text-xs rounded-lg px-3 py-1.5 outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer transition-colors hover:border-zinc-600"
            >
              {activeSession && !hasActiveInIncidents && (
                <option key={activeSession.incidentId} value={activeSession.incidentId} className="bg-zinc-900 text-zinc-100">
                  {activeSession.incidentId} — {activeSession.serviceName} (ACTIVE RCA)
                </option>
              )}
              {incidents.map((inc) => (
                <option key={inc.id} value={inc.id} className="bg-zinc-900 text-zinc-100">
                  {inc.id} — {inc.service} ({inc.severity})
                </option>
              ))}
              {incidents.length === 0 && !activeSession && (
                <option value="" disabled>
                  No incidents available
                </option>
              )}
            </select>
          </div>

          {activeSession ? (
            <>
              <h2 className="text-sm md:text-base font-bold text-zinc-100 font-mono leading-snug line-clamp-2">
                {activeSession.primaryRootCauseTitle}
              </h2>
              <p className="text-[11px] font-mono text-zinc-500">
                Service:{" "}
                <span className="text-cyan-400 font-semibold">{activeSession.serviceName}</span>
                {" "}·{" "}
                <span className="text-zinc-400">Session {activeSession.id}</span>
              </p>
            </>
          ) : (
            <p className="text-sm font-mono text-zinc-500 italic">
              No active RCA diagnostic session. Select an incident above.
            </p>
          )}
        </div>

        {/* Right — Score + Status Badges */}
        {activeSession ? (
          <div className="flex items-stretch gap-3 shrink-0 font-mono">
            {/* Confidence Score */}
            <div className="flex flex-col items-center justify-center px-4 py-3 rounded-xl bg-zinc-950/80 border border-cyan-500/30 min-w-[90px]">
              <span className="text-[9px] text-zinc-500 uppercase tracking-widest mb-1">
                RCA Confidence
              </span>
              <span className="text-2xl font-black text-cyan-400 leading-none">
                {activeSession.overallConfidenceScore}
                <span className="text-sm font-bold">%</span>
              </span>
            </div>

            {/* Diagnostic Status */}
            <div className="flex flex-col items-center justify-center px-4 py-3 rounded-xl bg-zinc-950/80 border border-zinc-800 min-w-[130px]">
              <span className="text-[9px] text-zinc-500 uppercase tracking-widest mb-1">
                Diagnostic Status
              </span>
              <span
                className={`text-xs font-bold uppercase tracking-wide ${
                  activeSession.status === "ANALYSIS_COMPLETE"
                    ? "text-emerald-400"
                    : "text-amber-400"
                }`}
              >
                {activeSession.status.replace(/_/g, " ")}
              </span>
            </div>
          </div>
        ) : (
          <div className="flex items-center px-4 py-3 rounded-xl bg-zinc-950/40 border border-zinc-800 text-xs font-mono text-zinc-600 italic shrink-0">
            No session selected
          </div>
        )}
      </div>
    </div>
  );
}
