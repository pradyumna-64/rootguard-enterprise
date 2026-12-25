"use client";

import React from "react";
import { PostMortemReport } from "@/types/post-mortem";
import {
  Activity,
  CheckCircle2,
  Clock,
  FileText,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

interface PostMortemReportCardProps {
  report: PostMortemReport;
}

export function PostMortemReportCard({ report }: PostMortemReportCardProps) {
  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-6">
      {/* Header & Integrity Badge */}
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div>
          <div className="flex items-center space-x-2">
            <FileText className="w-5 h-5 text-indigo-400" />
            <h3 className="text-lg font-bold text-white">
              SRE Retrospective & Post-Mortem Report
            </h3>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Incident ID: <span className="font-mono text-indigo-300">{report.incident_id}</span> | Generated:{" "}
            {report.created_at ? new Date(report.created_at).toLocaleString() : "Recent"}
          </p>
        </div>
        <div className="flex items-center space-x-1 px-3 py-1 bg-emerald-950/60 border border-emerald-800 text-emerald-300 rounded-full text-xs font-mono">
          <ShieldCheck className="w-3.5 h-3.5" />
          <span>SHA-256 Verified: {report.report_integrity_hash.slice(0, 8)}...</span>
        </div>
      </div>

      {/* SRE Deterministic Metrics Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <div className="bg-slate-950/80 border border-slate-800/80 p-3 rounded-lg text-center">
          <div className="flex items-center justify-center space-x-1 text-slate-400 text-xs mb-1">
            <Clock className="w-3.5 h-3.5 text-blue-400" />
            <span>Mean Time to Detect</span>
          </div>
          <span className="text-lg font-bold font-mono text-blue-400">
            {report.mttd_seconds.toFixed(1)}s
          </span>
        </div>
        <div className="bg-slate-950/80 border border-slate-800/80 p-3 rounded-lg text-center">
          <div className="flex items-center justify-center space-x-1 text-slate-400 text-xs mb-1">
            <Activity className="w-3.5 h-3.5 text-amber-400" />
            <span>Mean Time to Remediate</span>
          </div>
          <span className="text-lg font-bold font-mono text-amber-400">
            {report.mttr_seconds.toFixed(1)}s
          </span>
        </div>
        <div className="bg-slate-950/80 border border-slate-800/80 p-3 rounded-lg text-center">
          <div className="flex items-center justify-center space-x-1 text-slate-400 text-xs mb-1">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
            <span>Mean Time to Verify</span>
          </div>
          <span className="text-lg font-bold font-mono text-emerald-400">
            {report.mttv_seconds.toFixed(1)}s
          </span>
        </div>
        <div className="bg-slate-950/80 border border-slate-800/80 p-3 rounded-lg text-center">
          <div className="flex items-center justify-center space-x-1 text-slate-400 text-xs mb-1">
            <ShieldAlert className="w-3.5 h-3.5 text-purple-400" />
            <span>Governance Latency</span>
          </div>
          <span className="text-lg font-bold font-mono text-purple-400">
            {report.governance_latency_seconds.toFixed(1)}s
          </span>
        </div>
      </div>

      {/* Executive Summary */}
      <div className="space-y-2">
        <h4 className="text-sm font-semibold text-slate-300">Executive Summary</h4>
        <p className="text-xs text-slate-300 bg-slate-950/60 border border-slate-800 p-3 rounded-lg leading-relaxed">
          {report.executive_summary}
        </p>
      </div>

      {/* Technical Retrospective Narrative */}
      <div className="space-y-2">
        <h4 className="text-sm font-semibold text-slate-300">Technical Retrospective & Fact Grounding</h4>
        <pre className="text-xs text-slate-300 font-sans whitespace-pre-wrap bg-slate-950/60 border border-slate-800 p-3 rounded-lg leading-relaxed">
          {report.root_cause_retrospective}
        </pre>
      </div>

      {/* Reconstructed HMAC Audit Timeline */}
      <div className="space-y-3">
        <h4 className="text-sm font-semibold text-slate-300">
          Reconstructed Cryptographic Event Timeline ({report.timeline.length} Events)
        </h4>
        <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
          {report.timeline.map((item, idx) => (
            <div
              key={idx}
              className="flex items-start justify-between bg-slate-950/40 border border-slate-800/60 p-2.5 rounded-lg text-xs"
            >
              <div className="space-y-0.5">
                <div className="flex items-center space-x-2">
                  <span className="font-mono text-slate-400 text-[11px]">
                    {new Date(item.timestamp).toLocaleTimeString()}
                  </span>
                  <span className="px-1.5 py-0.5 bg-indigo-950 text-indigo-300 rounded font-semibold text-[10px]">
                    {item.event_type}
                  </span>
                  <span className="text-slate-400 text-[11px]">• {item.actor}</span>
                </div>
                <p className="text-slate-300 text-[11px]">{item.description}</p>
              </div>
              {item.hmac_signature && item.hmac_signature !== "SYSTEM_ROOT_EVENT" && (
                <span className="font-mono text-[10px] text-slate-500 bg-slate-900 px-1.5 py-0.5 rounded border border-slate-800">
                  HMAC: {item.hmac_signature.slice(0, 6)}...
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
