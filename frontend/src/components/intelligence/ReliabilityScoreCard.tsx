"use client";

import React from "react";
import { Activity, ShieldCheck, Zap } from "lucide-react";

interface ReliabilityScoreCardProps {
  score: number;
  blastRadiusIndex: number;
  activeGuardrailCount: number;
}

export function ReliabilityScoreCard({
  score,
  blastRadiusIndex,
  activeGuardrailCount,
}: ReliabilityScoreCardProps) {
  const getScoreColor = (val: number) => {
    if (val >= 90) return "text-emerald-400 border-emerald-800 bg-emerald-950/60";
    if (val >= 70) return "text-amber-400 border-amber-800 bg-amber-950/60";
    return "text-red-400 border-red-800 bg-red-950/60";
  };

  return (
    <div className="bg-slate-950/80 border border-slate-800 p-5 rounded-xl space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-2">
          <Activity className="w-5 h-5 text-indigo-400" />
          <span className="text-sm font-bold text-white">
            Composite Tenant Reliability Score
          </span>
        </div>
        <span
          className={`px-3 py-1 rounded-full border font-mono font-extrabold text-lg ${getScoreColor(
            score
          )}`}
        >
          {score.toFixed(1)} / 100.0
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 pt-2">
        <div className="bg-slate-900/70 border border-slate-800 p-3 rounded-lg flex items-center space-x-3">
          <Zap className="w-4 h-4 text-amber-400 shrink-0" />
          <div>
            <div className="text-[11px] text-slate-400 font-mono">Blast Radius Index</div>
            <div className="text-sm font-bold text-white font-mono">{blastRadiusIndex.toFixed(1)}</div>
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 p-3 rounded-lg flex items-center space-x-3">
          <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
          <div>
            <div className="text-[11px] text-slate-400 font-mono">Guardrail Defenses</div>
            <div className="text-sm font-bold text-white font-mono">{activeGuardrailCount} Active</div>
          </div>
        </div>
      </div>
    </div>
  );
}
