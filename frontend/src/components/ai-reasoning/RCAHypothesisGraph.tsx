"use client";

import React from "react";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import type { HypothesisNode } from "@/types/ai";

function categoryLabel(category: HypothesisNode["category"]): string {
  switch (category) {
    case "root_cause":
      return "Root Cause";
    case "contributing_factor":
      return "Contributing Factor";
    case "disproven":
      return "Disproven";
  }
}

function categoryStyles(category: HypothesisNode["category"]): string {
  switch (category) {
    case "root_cause":
      return "border-red-500/40 bg-red-500/8 text-red-400";
    case "contributing_factor":
      return "border-amber-500/40 bg-amber-500/8 text-amber-400";
    case "disproven":
      return "border-zinc-600/40 bg-zinc-700/20 text-zinc-500";
  }
}

function statusDot(status: HypothesisNode["status"]): string {
  switch (status) {
    case "CONFIRMED":
      return "bg-emerald-400";
    case "INVESTIGATING":
      return "bg-amber-400 animate-pulse";
    case "REJECTED":
      return "bg-zinc-600";
  }
}

/**
 * RCAHypothesisGraph — Sprint F5.4
 *
 * Polished card-based decision tree showing confirmed root causes,
 * contributing factors, and disproven hypotheses.
 * Hypothesis selection updates the store state for cross-panel highlighting.
 */
export function RCAHypothesisGraph() {
  const { sessions, activeSessionId, selectedHypothesisId, selectHypothesis } =
    useAiReasoningStore();

  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;

  if (!activeSession) return null;

  // Group hypotheses by category
  const roots = activeSession.hypotheses.filter((h) => h.category === "root_cause");
  const contributing = activeSession.hypotheses.filter(
    (h) => h.category === "contributing_factor"
  );
  const disproven = activeSession.hypotheses.filter((h) => h.category === "disproven");

  const renderHypothesisCard = (hyp: HypothesisNode) => {
    const isSelected = selectedHypothesisId === hyp.id;
    return (
      <div
        key={hyp.id}
        tabIndex={0}
        role="button"
        aria-label={`Select hypothesis: ${hyp.title}`}
        aria-pressed={isSelected}
        onClick={() => selectHypothesis(isSelected ? null : hyp.id)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            selectHypothesis(isSelected ? null : hyp.id);
          }
        }}
        className={`relative p-4 rounded-xl border transition-all duration-200 cursor-pointer outline-none
          focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-900
          ${
            isSelected
              ? "border-cyan-500/70 bg-cyan-950/25 shadow-lg shadow-cyan-500/10 scale-[1.01]"
              : `${categoryStyles(hyp.category)} hover:brightness-110`
          }`}
      >
        {/* Selection indicator */}
        {isSelected && (
          <span className="absolute top-3 right-3 w-2 h-2 rounded-full bg-cyan-400 shadow-sm shadow-cyan-400/50" />
        )}

        <div className="flex items-start justify-between gap-3 mb-2">
          <span
            className={`text-[10px] font-mono font-bold uppercase tracking-wider px-2 py-0.5 rounded border ${categoryStyles(
              hyp.category
            )}`}
          >
            {categoryLabel(hyp.category)}
          </span>
          <span className="text-xs font-mono font-black text-cyan-400 shrink-0">
            {hyp.confidenceScore}%
          </span>
        </div>

        <h4
          className={`text-xs md:text-sm font-bold font-mono leading-snug mb-2 ${
            hyp.category === "disproven" ? "text-zinc-500 line-through" : "text-zinc-100"
          }`}
        >
          {hyp.title}
        </h4>

        <p className="text-[11px] font-mono text-zinc-400 leading-relaxed mb-3">
          {hyp.summary}
        </p>

        <div className="flex items-center justify-between text-[10px] font-mono text-zinc-600 pt-2 border-t border-zinc-800/40">
          <span className="flex items-center gap-1.5">
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${statusDot(hyp.status)}`} />
            <span
              className={
                hyp.status === "CONFIRMED"
                  ? "text-emerald-400 font-bold"
                  : hyp.status === "INVESTIGATING"
                  ? "text-amber-400 font-bold"
                  : "text-zinc-500"
              }
            >
              {hyp.status}
            </span>
          </span>
          <span>{hyp.evidenceCount} correlated signals</span>
        </div>
      </div>
    );
  };

  return (
    <div
      role="region"
      aria-label="AI Hypothesis Decision Graph"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-5"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-bold tracking-tight text-zinc-100 font-mono">
            RCA Hypothesis Decision Tree
          </h3>
          <span className="px-2 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 text-[11px] font-mono font-bold">
            {activeSession.hypotheses.length} Evaluated
          </span>
        </div>
        <span className="text-[10px] text-zinc-600 font-mono hidden sm:block">
          Click hypothesis to filter evidence
        </span>
      </div>

      {/* Root Cause Section */}
      {roots.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 mb-2">
            <div className="w-2 h-2 rounded-full bg-red-500" />
            <span className="text-[10px] font-mono font-bold text-red-400 uppercase tracking-widest">
              Confirmed Root Cause
            </span>
          </div>
          {roots.map(renderHypothesisCard)}
        </div>
      )}

      {/* Contributing Factors */}
      {contributing.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 mb-2">
            <div className="w-2 h-2 rounded-full bg-amber-500" />
            <span className="text-[10px] font-mono font-bold text-amber-400 uppercase tracking-widest">
              Contributing Factors
            </span>
          </div>
          {contributing.map(renderHypothesisCard)}
        </div>
      )}

      {/* Disproven Hypotheses */}
      {disproven.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 mb-2">
            <div className="w-2 h-2 rounded-full bg-zinc-600" />
            <span className="text-[10px] font-mono font-bold text-zinc-500 uppercase tracking-widest">
              Disproven Hypotheses
            </span>
          </div>
          {disproven.map(renderHypothesisCard)}
        </div>
      )}
    </div>
  );
}
