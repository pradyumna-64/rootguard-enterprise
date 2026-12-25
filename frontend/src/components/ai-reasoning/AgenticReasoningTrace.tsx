"use client";

import React from "react";
import Link from "next/link";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import type { ReasoningAgentStep } from "@/types/ai";

/**
 * Maps AgentToolAction to a human-readable icon label pair.
 * No raw LLM chain-of-thought, private model thoughts, or hidden reasoning
 * is exposed. This is an Explainable Agent Action Trace only.
 */
function toolBadge(toolAction: string): { label: string; color: string } {
  switch (toolAction) {
    case "InspectTelemetryLogs":
      return { label: "Inspect Telemetry Logs", color: "text-sky-400 border-sky-500/40 bg-sky-500/10" };
    case "AnalyzeSpanLatency":
      return { label: "Analyze Span Latency", color: "text-amber-400 border-amber-500/40 bg-amber-500/10" };
    case "QueryTopologyGraph":
      return { label: "Query Topology Graph", color: "text-purple-400 border-purple-500/40 bg-purple-500/10" };
    case "EvaluateHypothesis":
      return { label: "Evaluate Hypothesis", color: "text-cyan-400 border-cyan-500/40 bg-cyan-500/10" };
    default:
      return { label: toolAction, color: "text-zinc-400 border-zinc-600 bg-zinc-700/20" };
  }
}

function deltaColor(delta: string): string {
  return delta.startsWith("+") ? "text-emerald-400" : "text-red-400";
}

function StepCard({
  step,
  isLast,
}: {
  step: ReasoningAgentStep;
  isLast: boolean;
}) {
  const badge = toolBadge(step.toolAction);

  return (
    <div className="flex gap-4">
      {/* Timeline column */}
      <div className="flex flex-col items-center shrink-0 w-8">
        <div className="w-8 h-8 rounded-full bg-zinc-950 border-2 border-cyan-500/40 flex items-center justify-center text-[11px] font-black font-mono text-cyan-400 z-10">
          {step.stepIndex}
        </div>
        {!isLast && <div className="w-px flex-1 bg-zinc-800 mt-1" />}
      </div>

      {/* Card */}
      <div className="flex-1 pb-6">
        <div className="p-4 rounded-xl border border-zinc-800 bg-zinc-950/60 hover:border-zinc-700 transition-colors">
          {/* Step Header */}
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <span className="text-[10px] font-mono text-zinc-500">{step.timestamp}</span>
            <span className="text-[10px] font-mono font-bold text-zinc-300 border border-zinc-700 bg-zinc-800/50 px-1.5 py-0.5 rounded">
              {step.agentName}
            </span>
            <span className="text-[10px] font-mono text-zinc-600">{step.actionType}</span>
          </div>

          {/* Tool Action Badge */}
          <div className="mb-3">
            <span className={`inline-flex items-center gap-1 text-[11px] font-mono font-bold px-2 py-1 rounded border ${badge.color}`}>
              <span className="opacity-60 text-[9px]">TOOL:</span>
              {badge.label}
            </span>
          </div>

          {/* Reasoning Summary */}
          <div className="mb-3">
            <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-1">
              Reasoning Summary
            </span>
            <p className="text-xs font-mono text-zinc-300 leading-relaxed">
              {step.reasoningSummary}
            </p>
          </div>

          {/* Evidence Examined */}
          {step.evidenceExamined.length > 0 && (
            <div className="mb-3">
              <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-1">
                Evidence Examined
              </span>
              <div className="flex flex-wrap gap-1.5">
                {step.evidenceExamined.map((e) => (
                  <span
                    key={e}
                    className="text-[10px] font-mono font-bold text-zinc-400 bg-zinc-800/60 border border-zinc-700 px-2 py-0.5 rounded"
                  >
                    {e}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Hypothesis Evaluated */}
          <div className="mb-3">
            <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-1">
              Hypothesis Evaluated
            </span>
            <p className="text-xs font-mono text-zinc-400 italic">
              {step.hypothesisEvaluated}
            </p>
          </div>

          {/* Finding */}
          <div className="mb-3 p-3 rounded-lg bg-zinc-900/60 border border-zinc-700/40">
            <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-1">
              Empirical Finding
            </span>
            <p className="text-xs font-mono text-zinc-200 leading-relaxed">
              {step.finding}
            </p>
          </div>

          {/* Footer row: Confidence Delta + Recommended Action */}
          <div className="flex flex-col sm:flex-row gap-3 pt-2 border-t border-zinc-800/40">
            <div className="shrink-0">
              <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-0.5">
                Confidence Delta
              </span>
              <span className={`text-lg font-black font-mono ${deltaColor(step.confidenceDelta)}`}>
                {step.confidenceDelta}
              </span>
            </div>
            <div className="flex-1">
              <span className="text-[10px] font-mono text-zinc-600 uppercase tracking-wider block mb-0.5">
                Recommended Next Action
              </span>
              <p className="text-xs font-mono text-cyan-300 leading-relaxed">
                {step.recommendedAction}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * AgenticReasoningTrace — Sprint F5.4
 *
 * IMPORTANT: This is NOT a chain-of-thought viewer.
 * Does NOT expose raw LLM deliberation, private model thoughts,
 * thoughtProcess, chainOfThought, privateThought, or internalReasoning.
 *
 * This is an "Explainable Agent Reasoning & Action Trace" —
 * each step shows only externally explainable, audit-ready information.
 */
export function AgenticReasoningTrace() {
  const { sessions, activeSessionId } = useAiReasoningStore();
  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;

  if (!activeSession) return null;

  return (
    <div
      role="region"
      aria-label="Explainable Agent Reasoning and Action Trace"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4"
    >
      {/* Header */}
      <div className="pb-3 border-b border-zinc-800/60 space-y-1">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold font-mono text-zinc-100 tracking-tight">
            Explainable Agent Reasoning &amp; Action Trace
          </h3>
          <span className="px-2 py-0.5 rounded-full bg-purple-500/10 border border-purple-500/30 text-purple-400 text-[11px] font-mono font-bold shrink-0">
            {activeSession.reasoningSteps.length} Steps
          </span>
        </div>
        <p className="text-[10px] font-mono text-zinc-600">
          Externally explainable agent actions only — no raw model deliberation exposed
        </p>
      </div>

      {/* Steps Timeline */}
      <div className="space-y-0">
        {activeSession.reasoningSteps.map((step, idx) => (
          <StepCard
            key={step.stepIndex}
            step={step}
            isLast={idx === activeSession.reasoningSteps.length - 1}
          />
        ))}
      </div>

      {/* Remediation Banner */}
      <div className="p-4 rounded-xl border border-emerald-500/30 bg-emerald-500/5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full bg-emerald-500" />
            <span className="text-[11px] font-mono font-bold text-emerald-400 uppercase tracking-widest">
              Recommended Remediation
            </span>
          </div>
          <Link
            href={`/dashboard/remediation?incident=${encodeURIComponent(activeSession.incidentId)}&service=${encodeURIComponent(activeSession.serviceName)}`}
            className="px-3 py-1 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-cyan-400 hover:bg-cyan-500/25 text-xs font-mono font-semibold transition-colors shrink-0"
          >
            Open Remediation Execution Plan &rarr;
          </Link>
        </div>
        <p className="text-xs font-mono text-emerald-200 leading-relaxed">
          {activeSession.recommendedRemediation}
        </p>
        <p className="text-[10px] font-mono text-zinc-600 italic">
          Seeded demonstration data — no remediation is actually executed.
        </p>
      </div>
    </div>
  );
}
