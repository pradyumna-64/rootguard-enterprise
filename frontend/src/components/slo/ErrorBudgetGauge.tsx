"use client";

import React from "react";
import { Activity, AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";

interface ErrorBudgetGaugeProps {
  remainingPercentage: number;
  effectiveBurnRate: number;
  budgetStatus: string;
}

export function ErrorBudgetGauge({
  remainingPercentage,
  effectiveBurnRate,
  budgetStatus,
}: ErrorBudgetGaugeProps) {
  const getStatusColor = (status: string) => {
    switch (status) {
      case "HEALTHY":
        return "text-emerald-400 border-emerald-800 bg-emerald-950/60";
      case "AT_RISK":
        return "text-amber-400 border-amber-800 bg-amber-950/60";
      case "BREACHING":
        return "text-orange-400 border-orange-800 bg-orange-950/60";
      case "EXHAUSTED":
        return "text-red-400 border-red-800 bg-red-950/60";
      default:
        return "text-slate-400 border-slate-800 bg-slate-950/60";
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case "HEALTHY":
        return <CheckCircle2 className="w-4 h-4 text-emerald-400" />;
      case "AT_RISK":
        return <AlertTriangle className="w-4 h-4 text-amber-400" />;
      case "BREACHING":
      case "EXHAUSTED":
        return <ShieldAlert className="w-4 h-4 text-red-400" />;
      default:
        return <Activity className="w-4 h-4 text-slate-400" />;
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-2">
          {getStatusIcon(budgetStatus)}
          <span className="text-xs font-semibold text-slate-300">
            Error Budget Status
          </span>
        </div>
        <span
          className={`px-2.5 py-0.5 rounded-full border text-[11px] font-mono font-bold ${getStatusColor(
            budgetStatus
          )}`}
        >
          {budgetStatus}
        </span>
      </div>

      {/* Progress Bar */}
      <div className="space-y-1">
        <div className="flex justify-between text-xs font-mono text-slate-400">
          <span>Remaining Budget:</span>
          <span className="font-bold text-white">
            {remainingPercentage.toFixed(1)}%
          </span>
        </div>
        <div className="w-full bg-slate-950 rounded-full h-2.5 overflow-hidden border border-slate-800">
          <div
            className={`h-2.5 transition-all duration-500 ${
              remainingPercentage > 50
                ? "bg-emerald-500"
                : remainingPercentage > 20
                ? "bg-amber-500"
                : "bg-red-500"
            }`}
            style={{ width: `${Math.max(0, Math.min(100, remainingPercentage))}%` }}
          />
        </div>
      </div>

      {/* Burn Rate Indicator */}
      <div className="flex items-center justify-between text-xs font-mono pt-1">
        <span className="text-slate-400">Effective Burn Rate:</span>
        <span className="text-indigo-300 font-bold">
          {effectiveBurnRate.toFixed(2)}x
        </span>
      </div>
    </div>
  );
}
