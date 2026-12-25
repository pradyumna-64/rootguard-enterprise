"use client";

import React from "react";
import { useDashboardStore } from "@/stores/dashboard-store";

export function AIInsightBanner() {
  const { liveAiSession } = useDashboardStore();

  const title = liveAiSession ? `AI Root Cause Alert: ${liveAiSession.primaryRootCauseTitle}` : "AI Root Cause Intelligence Standing By";
  const confidenceScore = liveAiSession ? liveAiSession.overallConfidenceScore : 0;
  const summary = liveAiSession ? `RCA Session ${liveAiSession.id}: ${liveAiSession.primaryRootCauseTitle}` : "No active incident requires root cause analysis for this organization.";
  const suggestedAction = liveAiSession ? liveAiSession.recommendedRemediation : "All telemetry streams normal.";

  return (
    <section
      role="region"
      aria-label="AI Incident Intelligence Insight"
      aria-live="polite"
      className="relative overflow-hidden rounded-xl border border-cyan-500/30 bg-gradient-to-r from-cyan-950/40 via-zinc-900/60 to-zinc-900/80 p-4 shadow-xl"
    >
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        {/* Left Side: AI Badge & Summary */}
        <div className="flex items-start space-x-3">
          <div className="w-8 h-8 rounded-lg bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center text-cyan-400 font-bold text-sm shrink-0 mt-0.5 shadow-sm shadow-cyan-500/20">
            🤖
          </div>
          <div className="space-y-1">
            <div className="flex items-center space-x-2">
              <span className="text-xs font-bold uppercase tracking-wider text-cyan-400 font-mono">
                {title}
              </span>
              {liveAiSession && (
                <span className="px-2 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/20 text-cyan-300 text-[10px] font-mono font-medium">
                  {confidenceScore}% Confidence
                </span>
              )}
            </div>
            <p className="text-xs text-zinc-200 leading-relaxed max-w-3xl">
              {summary}
            </p>
            <p className="text-[11px] text-zinc-400 font-mono">
              <span className="text-zinc-500 font-semibold">Suggested Action: </span>
              {suggestedAction}
            </p>
          </div>
        </div>

        {/* Right Side: Quick Action Button */}
        {liveAiSession && (
          <div className="flex items-center shrink-0 self-end md:self-center">
            <button
              type="button"
              aria-label="View AI Root Cause Analysis Details"
              className="px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-300 font-semibold text-xs transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 cursor-pointer"
            >
              Inspect AI Root Cause
            </button>
          </div>
        )}
      </div>
    </section>
  );
}

