"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useGovernanceStore } from "@/stores/governance-store";
import type { ApprovalStatus } from "@/types/governance";

function riskBadgeStyle(level: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"): string {
  switch (level) {
    case "CRITICAL":
      return "text-red-400 border-red-500/40 bg-red-500/10";
    case "HIGH":
      return "text-orange-400 border-orange-500/40 bg-orange-500/10";
    case "MEDIUM":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10";
    case "LOW":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
  }
}

function statusBadgeStyle(status: ApprovalStatus): string {
  switch (status) {
    case "PENDING":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10 font-bold animate-pulse";
    case "APPROVED":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
    case "REJECTED":
      return "text-red-400 border-red-500/40 bg-red-500/10 font-bold";
  }
}

/**
 * ApprovalQueuePanel — Sprint F5.6
 *
 * Panel rendering pending Human-in-the-Loop (HITL) approval requests
 * with lineage links, policy violations, and review triggers.
 */
export function ApprovalQueuePanel() {
  const { approvalRequests, openApprovalModal } = useGovernanceStore();
  const [statusFilter, setStatusFilter] = useState<ApprovalStatus | "ALL">("ALL");

  const filteredRequests = approvalRequests.filter(
    (r) => statusFilter === "ALL" || r.status === statusFilter
  );

  return (
    <div
      role="region"
      aria-label="HITL Approval Queue"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4 font-mono text-xs"
    >
      {/* Card Header & Filter Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-zinc-800">
        <div>
          <h3 className="text-sm font-bold text-zinc-100 uppercase tracking-wider">
            Human-in-the-Loop Approval Queue
          </h3>
          <p className="text-[11px] text-zinc-400">
            Multi-signature authorization gatekeeping &bull; Simulated HITL approval workflow
          </p>
        </div>

        {/* Filter Tabs */}
        <div className="flex flex-wrap gap-1 bg-zinc-950 p-1 rounded-lg border border-zinc-800">
          {(["ALL", "PENDING", "APPROVED", "REJECTED"] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-2.5 py-1 rounded text-[10px] font-semibold transition-colors outline-none focus:ring-1 focus:ring-cyan-500 cursor-pointer ${
                statusFilter === st
                  ? "bg-cyan-500/20 text-cyan-400 border border-cyan-500/40 font-bold"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Requests List */}
      <div className="space-y-3">
        {filteredRequests.map((req) => (
          <div
            key={req.id}
            className={`p-4 rounded-xl border transition-all ${
              req.status === "PENDING"
                ? "bg-zinc-950/80 border-amber-500/30 hover:border-amber-500/50"
                : "bg-zinc-950/40 border-zinc-800"
            }`}
          >
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-2 border-b border-zinc-800/60">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-cyan-400 font-bold text-xs">{req.id}</span>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] uppercase font-bold border ${riskBadgeStyle(
                    req.riskLevel
                  )}`}
                >
                  {req.riskLevel} RISK
                </span>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] uppercase border ${statusBadgeStyle(
                    req.status
                  )}`}
                >
                  {req.status}
                </span>
                <span className="text-[10px] text-zinc-500">
                  Required Role: <strong className="text-zinc-300">{req.requiredRole}</strong>
                </span>
              </div>

              {/* Lineage Links */}
              <div className="flex flex-wrap gap-2 text-[10px]">
                <Link
                  href={`/dashboard/incidents?incident=${encodeURIComponent(req.incidentId)}`}
                  className="text-amber-400 hover:underline"
                >
                  Incident: {req.incidentId}
                </Link>
                <span className="text-zinc-600">&bull;</span>
                <Link
                  href={`/dashboard/topology?service=${encodeURIComponent(req.serviceName)}`}
                  className="text-sky-400 hover:underline"
                >
                  Service: {req.serviceName}
                </Link>
                <span className="text-zinc-600">&bull;</span>
                <Link
                  href={`/dashboard/remediation?incident=${encodeURIComponent(req.incidentId)}&service=${encodeURIComponent(req.serviceName)}`}
                  className="text-cyan-400 hover:underline"
                >
                  Plan: {req.remediationPlanId}
                </Link>
              </div>
            </div>

            {/* Request Body */}
            <div className="pt-3 space-y-2">
              <h4 className="text-xs font-bold text-zinc-200">{req.actionTitle}</h4>
              <p className="text-[11px] text-zinc-400">
                Requested by: <span className="text-zinc-300 font-semibold">{req.requestedBy}</span> at{" "}
                <span className="text-zinc-400">{req.requestedAt}</span>
              </p>

              {/* Policy Violations */}
              {req.policyViolations.length > 0 && (
                <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-[11px] space-y-1">
                  <span className="font-bold block uppercase tracking-wider text-[10px]">
                    Policy Guardrail Violations:
                  </span>
                  {req.policyViolations.map((v, i) => (
                    <p key={i} className="text-[10px]">
                      &bull; {v}
                    </p>
                  ))}
                </div>
              )}

              {/* Reviewed Metadata if Decision Made */}
              {req.reviewedBy && (
                <div className="p-2.5 rounded-lg bg-zinc-900 border border-zinc-800 text-[11px] space-y-1">
                  <p className="text-zinc-400">
                    Reviewed by: <span className="text-cyan-400 font-semibold">{req.reviewedBy}</span> at{" "}
                    <span className="text-zinc-400">{req.reviewedAt}</span>
                  </p>
                  {req.approvalJustification && (
                    <p className="text-emerald-400 text-[10px]">
                      &check; Justification: {req.approvalJustification}
                    </p>
                  )}
                  {req.rejectionReason && (
                    <p className="text-red-400 text-[10px]">
                      &cross; Rejection Reason: {req.rejectionReason}
                    </p>
                  )}
                </div>
              )}

              {/* Actions Footer */}
              <div className="pt-2 flex justify-end">
                {req.status === "PENDING" ? (
                  <button
                    type="button"
                    onClick={() => openApprovalModal(req.id)}
                    aria-label={`Review approval request ${req.id}`}
                    className="px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-zinc-950 font-bold text-xs transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer shadow-md shadow-cyan-500/20"
                  >
                    Review &amp; Authorize Action &rarr;
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => openApprovalModal(req.id)}
                    className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 text-xs font-semibold transition-colors outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
                  >
                    View Audit Log Detail
                  </button>
                )}
              </div>
            </div>
          </div>
        ))}

        {filteredRequests.length === 0 && (
          <div className="p-8 rounded-xl bg-emerald-500/5 border border-emerald-500/30 text-center space-y-2">
            <div className="w-8 h-8 rounded-full bg-emerald-500/20 text-emerald-400 mx-auto flex items-center justify-center font-bold text-lg">
              &check;
            </div>
            <h4 className="text-xs font-bold text-emerald-400 uppercase tracking-wider">
              No Pending Approval Requests
            </h4>
            <p className="text-[11px] text-zinc-400 italic max-w-md mx-auto">
              All remediation actions comply with active safety guardrails. No human-in-the-loop sign-offs are currently required.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
