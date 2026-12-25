"use client";

import React, { useEffect, useState } from "react";
import { BlastRadiusEvaluation, ReliabilityScoreOverview } from "@/types/intelligence";
import { intelligenceAdapter } from "@/services/adapters/intelligence-adapter";
import { ReliabilityScoreCard } from "@/components/intelligence/ReliabilityScoreCard";
import { Cpu, Layers, Network, Shield } from "lucide-react";

export function UnifiedControlPlaneCard() {
  const [overview, setOverview] = useState<ReliabilityScoreOverview | null>(null);
  const [blast, setBlast] = useState<BlastRadiusEvaluation | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadData() {
      try {
        const ov = await intelligenceAdapter.getOverview();
        const bl = await intelligenceAdapter.getBlastRadius();
        setOverview(ov);
        setBlast(bl);
      } catch (err) {
        console.error("Intelligence load error:", err);
      } finally {
        setLoading(false);
      }
    }
    loadData();
  }, []);

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-2xl space-y-6">
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div className="flex items-center space-x-3">
          <Cpu className="w-6 h-6 text-indigo-400" />
          <div>
            <h2 className="text-xl font-extrabold text-white tracking-tight">
              Unified Enterprise Reliability Control Plane
            </h2>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">
              Cross-System Correlation • Bounded Reliability Scoring • Real-Time Blast Radius Analysis
            </p>
          </div>
        </div>
        <span className="px-3 py-1 bg-emerald-950/80 text-emerald-300 border border-emerald-800/60 rounded-md text-xs font-mono font-bold flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          Reliability Engine Active
        </span>
      </div>

      {loading ? (
        <div className="text-center py-8 text-slate-400 text-xs font-mono">
          Synchronizing cross-system intelligence...
        </div>
      ) : overview && blast ? (
        <div className="space-y-6">
          <ReliabilityScoreCard
            score={overview.composite_score}
            blastRadiusIndex={blast.blast_radius_index}
            activeGuardrailCount={overview.active_guardrail_count}
          />

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-center font-mono">
            <div className="bg-slate-950 p-3 rounded-lg border border-slate-800">
              <div className="text-[11px] text-slate-400">Healthy SLOs</div>
              <div className="text-lg font-bold text-emerald-400 mt-1">{overview.healthy_slo_count}</div>
            </div>
            <div className="bg-slate-950 p-3 rounded-lg border border-slate-800">
              <div className="text-[11px] text-slate-400">SLO Breaches</div>
              <div className="text-lg font-bold text-orange-400 mt-1">{overview.breaching_slo_count + overview.exhausted_slo_count}</div>
            </div>
            <div className="bg-slate-950 p-3 rounded-lg border border-slate-800">
              <div className="text-[11px] text-slate-400">Active Incidents</div>
              <div className="text-lg font-bold text-red-400 mt-1">{overview.active_incident_count}</div>
            </div>
            <div className="bg-slate-950 p-3 rounded-lg border border-slate-800">
              <div className="text-[11px] text-slate-400">Pending Governance</div>
              <div className="text-lg font-bold text-amber-400 mt-1">{overview.pending_governance_count}</div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
