"use client";

import React, { useEffect, useState } from "react";
import { ErrorBudgetEvaluation, SLODefinition } from "@/types/slo";
import { sloAdapter } from "@/services/adapters/slo-adapter";
import { ErrorBudgetGauge } from "@/components/slo/ErrorBudgetGauge";
import { Activity, ShieldCheck, Target } from "lucide-react";

export function SloOverviewCard() {
  const [slos, setSlos] = useState<SLODefinition[]>([]);
  const [evaluations, setEvaluations] = useState<Record<string, ErrorBudgetEvaluation>>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadSloData() {
      try {
        const list = await sloAdapter.listSlos();
        setSlos(list);
        const evalMap: Record<string, ErrorBudgetEvaluation> = {};
        for (const slo of list) {
          const evals = await sloAdapter.getSloEvaluations(slo.id);
          if (evals.length > 0) {
            evalMap[slo.id] = evals[0];
          }
        }
        setEvaluations(evalMap);
      } catch (err) {
        console.error("SLO data load error:", err);
      } finally {
        setLoading(false);
      }
    }
    loadSloData();
  }, []);

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-6">
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div className="flex items-center space-x-2">
          <Target className="w-5 h-5 text-indigo-400" />
          <div>
            <h3 className="text-lg font-bold text-white">
              Enterprise Service Level Objectives (SLOs) & Error Budgets
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Deterministic 30-Day Rolling Compliance • Multi-Window Burn Rates • Reliability Control Plane
            </p>
          </div>
        </div>
        <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2.5 py-1 rounded border border-slate-800">
          Active SLOs: {slos.length}
        </span>
      </div>

      {loading ? (
        <div className="text-center py-6 text-slate-400 text-xs font-mono">
          Loading reliability objectives...
        </div>
      ) : slos.length === 0 ? (
        <div className="text-center py-8 text-slate-400 text-xs">
          No SLO targets registered yet. Register an SLO target to track error budget burn.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {slos.map((slo) => {
            const ev = evaluations[slo.id];
            return (
              <div
                key={slo.id}
                className="bg-slate-950/60 border border-slate-800 p-4 rounded-xl space-y-4"
              >
                <div className="flex items-start justify-between">
                  <div>
                    <h4 className="text-sm font-bold text-white flex items-center space-x-1.5">
                      <span>{slo.slo_name}</span>
                      <span className="px-1.5 py-0.5 bg-indigo-950 text-indigo-300 text-[10px] rounded border border-indigo-800 font-mono">
                        {slo.slo_type}
                      </span>
                    </h4>
                    <p className="text-xs text-slate-400 mt-0.5 font-mono">
                      Target: <span className="text-emerald-400 font-bold">{slo.target_percentage}%</span> | Window: 30 Days
                    </p>
                  </div>
                </div>

                {ev ? (
                  <ErrorBudgetGauge
                    remainingPercentage={ev.remaining_budget_percentage}
                    effectiveBurnRate={ev.effective_burn_rate}
                    budgetStatus={ev.budget_status}
                  />
                ) : (
                  <div className="text-xs text-slate-500 font-mono italic">
                    Evaluating error budget metrics...
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
