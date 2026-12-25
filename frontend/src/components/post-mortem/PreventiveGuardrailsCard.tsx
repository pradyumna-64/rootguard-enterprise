"use client";

import React, { useState } from "react";
import { PreventiveGuardrail } from "@/types/post-mortem";
import { postMortemAdapter } from "@/services/adapters/post-mortem-adapter";
import {
  Check,
  CheckCircle2,
  Clock,
  Play,
  Shield,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  X,
} from "lucide-react";

interface PreventiveGuardrailsCardProps {
  guardrails: PreventiveGuardrail[];
  onRefresh?: () => void;
}

export function PreventiveGuardrailsCard({
  guardrails,
  onRefresh,
}: PreventiveGuardrailsCardProps) {
  const [loadingId, setLoadingId] = useState<string | null>(null);

  const handleDecision = async (id: string, decision: "APPROVE" | "REJECT") => {
    try {
      setLoadingId(id);
      await postMortemAdapter.submitGuardrailDecision(
        id,
        decision,
        "Alex Chen (Lead SRE)",
        "Decision submitted via RootGuard Console."
      );
      if (onRefresh) onRefresh();
    } catch (err) {
      console.error("Guardrail decision error:", err);
    } finally {
      setLoadingId(null);
    }
  };

  const handleActivate = async (id: string) => {
    try {
      setLoadingId(id);
      await postMortemAdapter.activateGuardrail(id);
      if (onRefresh) onRefresh();
    } catch (err) {
      console.error("Guardrail activate error:", err);
    } finally {
      setLoadingId(null);
    }
  };

  const handleDeactivate = async (id: string) => {
    try {
      setLoadingId(id);
      await postMortemAdapter.deactivateGuardrail(id);
      if (onRefresh) onRefresh();
    } catch (err) {
      console.error("Guardrail deactivate error:", err);
    } finally {
      setLoadingId(null);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "PROPOSED":
        return (
          <span className="px-2 py-0.5 bg-amber-950 text-amber-300 border border-amber-800 rounded-full text-[10px] font-semibold flex items-center space-x-1">
            <Clock className="w-3 h-3" />
            <span>PROPOSED</span>
          </span>
        );
      case "APPROVED":
        return (
          <span className="px-2 py-0.5 bg-blue-950 text-blue-300 border border-blue-800 rounded-full text-[10px] font-semibold flex items-center space-x-1">
            <CheckCircle2 className="w-3 h-3" />
            <span>APPROVED</span>
          </span>
        );
      case "ACTIVE":
        return (
          <span className="px-2 py-0.5 bg-emerald-950 text-emerald-300 border border-emerald-800 rounded-full text-[10px] font-semibold flex items-center space-x-1 animate-pulse">
            <ShieldCheck className="w-3 h-3" />
            <span>ACTIVE (ADVISORY)</span>
          </span>
        );
      case "REJECTED":
        return (
          <span className="px-2 py-0.5 bg-red-950 text-red-300 border border-red-800 rounded-full text-[10px] font-semibold flex items-center space-x-1">
            <X className="w-3 h-3" />
            <span>REJECTED</span>
          </span>
        );
      case "DEACTIVATED":
        return (
          <span className="px-2 py-0.5 bg-slate-800 text-slate-400 border border-slate-700 rounded-full text-[10px] font-semibold flex items-center space-x-1">
            <ShieldOff className="w-3 h-3" />
            <span>DEACTIVATED</span>
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-6">
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div className="flex items-center space-x-2">
          <Shield className="w-5 h-5 text-emerald-400" />
          <div>
            <h3 className="text-lg font-bold text-white">
              Preventive Guardrail Policy Rules
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Closed-Loop Synthesis • Human Governance Approval Required • Simulated Advisory Telemetry Evaluation
            </p>
          </div>
        </div>
        <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2.5 py-1 rounded border border-slate-800">
          Total Rules: {guardrails.length}
        </span>
      </div>

      {guardrails.length === 0 ? (
        <div className="text-center py-8 text-slate-400 text-xs">
          No preventive guardrail rules synthesized yet. Generate a post-mortem report to synthesize guardrails.
        </div>
      ) : (
        <div className="space-y-4">
          {guardrails.map((gr) => (
            <div
              key={gr.id}
              className="bg-slate-950/60 border border-slate-800 p-4 rounded-xl space-y-3"
            >
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center space-x-2">
                    <h4 className="text-sm font-bold text-white">
                      {gr.guardrail_name}
                    </h4>
                    {getStatusBadge(gr.status)}
                    {gr.occurrence_count > 1 && (
                      <span className="px-1.5 py-0.5 bg-indigo-950 text-indigo-300 text-[10px] rounded border border-indigo-800 font-mono">
                        {gr.occurrence_count}x Recurred
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-400 mt-1 font-mono">
                    Rule ID: {gr.id} | Signature: {gr.rule_signature.slice(0, 10)}...
                  </p>
                </div>
                <div className="text-right">
                  <span className="text-xs font-semibold text-emerald-400">
                    {(gr.confidence_score * 100).toFixed(0)}% Confidence
                  </span>
                </div>
              </div>

              {/* Rule Target & Condition */}
              <div className="bg-slate-900/80 border border-slate-800/80 p-2.5 rounded-lg flex items-center justify-between text-xs font-mono">
                <span className="text-indigo-300 font-semibold">
                  IF {gr.metric_name} {gr.comparison_operator} {gr.threshold_value}
                </span>
                <span className="text-slate-400">
                  Target Service: <span className="text-white">{gr.service_id || "GENERAL"}</span>
                </span>
              </div>

              {/* Rationale & Benefit */}
              <div className="text-xs space-y-1 text-slate-300">
                <p>
                  <span className="font-semibold text-slate-400">Rationale:</span> {gr.rationale}
                </p>
                <p>
                  <span className="font-semibold text-slate-400">Prevention Benefit:</span>{" "}
                  {gr.expected_prevention_benefit}
                </p>
              </div>

              {/* Governance & Activation Action Controls */}
              <div className="flex items-center justify-end space-x-2 pt-2 border-t border-slate-800/60">
                {gr.status === "PROPOSED" && (
                  <>
                    <button
                      onClick={() => handleDecision(gr.id, "REJECT")}
                      disabled={loadingId === gr.id}
                      className="px-3 py-1 bg-red-950/80 hover:bg-red-900 text-red-200 text-xs rounded border border-red-800 transition-colors flex items-center space-x-1"
                    >
                      <X className="w-3 h-3" />
                      <span>Reject</span>
                    </button>
                    <button
                      onClick={() => handleDecision(gr.id, "APPROVE")}
                      disabled={loadingId === gr.id}
                      className="px-3 py-1 bg-emerald-900/80 hover:bg-emerald-800 text-emerald-200 text-xs rounded border border-emerald-700 transition-colors flex items-center space-x-1 font-semibold"
                    >
                      <Check className="w-3 h-3" />
                      <span>Approve</span>
                    </button>
                  </>
                )}

                {gr.status === "APPROVED" && (
                  <button
                    onClick={() => handleActivate(gr.id)}
                    disabled={loadingId === gr.id}
                    className="px-3 py-1 bg-indigo-900/80 hover:bg-indigo-800 text-indigo-200 text-xs rounded border border-indigo-700 transition-colors flex items-center space-x-1 font-semibold"
                  >
                    <Play className="w-3 h-3" />
                    <span>Activate Advisory Evaluator</span>
                  </button>
                )}

                {gr.status === "ACTIVE" && (
                  <button
                    onClick={() => handleDeactivate(gr.id)}
                    disabled={loadingId === gr.id}
                    className="px-3 py-1 bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs rounded border border-slate-700 transition-colors flex items-center space-x-1"
                  >
                    <ShieldOff className="w-3 h-3" />
                    <span>Deactivate</span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
