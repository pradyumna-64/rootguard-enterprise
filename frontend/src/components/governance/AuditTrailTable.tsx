"use client";

import React from "react";
import Link from "next/link";
import { useGovernanceStore } from "@/stores/governance-store";
import type { AuditEventType } from "@/types/governance";

function eventTypeBadgeStyle(type: AuditEventType): string {
  switch (type) {
    case "APPROVAL_GRANTED":
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
    case "APPROVAL_REJECTED":
      return "text-red-400 border-red-500/40 bg-red-500/10 font-bold";
    case "GUARDRAIL_TRIGGERED":
      return "text-amber-400 border-amber-500/40 bg-amber-500/10 font-bold";
    case "EMERGENCY_BRAKE_ACTIVATED":
      return "text-red-400 border-red-500/40 bg-red-500/15 font-black animate-pulse";
    case "SIMULATED_EXECUTION":
      return "text-cyan-400 border-cyan-500/40 bg-cyan-500/10";
    case "APPROVAL_REQUESTED":
      return "text-purple-400 border-purple-500/40 bg-purple-500/10";
    case "POLICY_EVALUATED":
      return "text-sky-400 border-sky-500/40 bg-sky-500/10";
  }
}

/**
 * AuditTrailTable — Sprint F5.6
 *
 * Append-only compliance audit trail table displaying event logs,
 * lineage links, outcomes, and simulated SHA-256 HMAC integrity hashes.
 */
export function AuditTrailTable() {
  const { auditEvents, filterEventType, setFilterEventType } = useGovernanceStore();

  const filteredEvents = auditEvents.filter(
    (e) => filterEventType === "ALL" || e.eventType === filterEventType
  );

  return (
    <div
      role="region"
      aria-label="Compliance Audit Trail"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl space-y-4 font-mono text-xs"
    >
      {/* Table Header & Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-zinc-800">
        <div>
          <h3 className="text-sm font-bold text-zinc-100 uppercase tracking-wider">
            Compliance Audit Trail &amp; Event Logs
          </h3>
          <p className="text-[11px] text-zinc-400">
            Append-only event log &bull; Simulated HMAC SHA-256 integrity verification
          </p>
        </div>

        {/* Filter Dropdown */}
        <div className="flex items-center gap-2">
          <label htmlFor="audit-filter-select" className="text-[10px] uppercase text-zinc-500 font-bold">
            Filter Event:
          </label>
          <select
            id="audit-filter-select"
            aria-label="Filter audit events by event type"
            value={filterEventType}
            onChange={(e) => setFilterEventType(e.target.value as AuditEventType | "ALL")}
            className="bg-zinc-950 border border-zinc-700 text-cyan-400 text-xs rounded-lg px-3 py-1.5 outline-none focus:ring-2 focus:ring-cyan-500 cursor-pointer"
          >
            <option value="ALL">All Audit Events ({auditEvents.length})</option>
            <option value="APPROVAL_GRANTED">APPROVAL_GRANTED</option>
            <option value="APPROVAL_REJECTED">APPROVAL_REJECTED</option>
            <option value="APPROVAL_REQUESTED">APPROVAL_REQUESTED</option>
            <option value="GUARDRAIL_TRIGGERED">GUARDRAIL_TRIGGERED</option>
            <option value="SIMULATED_EXECUTION">SIMULATED_EXECUTION</option>
            <option value="EMERGENCY_BRAKE_ACTIVATED">EMERGENCY_BRAKE_ACTIVATED</option>
            <option value="POLICY_EVALUATED">POLICY_EVALUATED</option>
          </select>
        </div>
      </div>

      {/* Events Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-zinc-800 text-[10px] uppercase text-zinc-500 tracking-wider">
              <th className="pb-2 pr-3">Timestamp &amp; Event ID</th>
              <th className="pb-2 px-3">Event Type</th>
              <th className="pb-2 px-3">Actor / Agent</th>
              <th className="pb-2 px-3">Target Lineage</th>
              <th className="pb-2 px-3">Summary &amp; Action</th>
              <th className="pb-2 pl-3 text-right">Simulated Integrity Hash</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/60">
            {filteredEvents.map((evt) => (
              <tr key={evt.id} className="hover:bg-zinc-950/40 transition-colors">
                {/* Timestamp & ID */}
                <td className="py-3 pr-3 whitespace-nowrap space-y-0.5">
                  <span className="text-zinc-200 font-bold block">{evt.id}</span>
                  <span className="text-zinc-500 text-[10px] block">{evt.timestamp}</span>
                </td>

                {/* Event Type */}
                <td className="py-3 px-3 whitespace-nowrap">
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] uppercase font-bold border ${eventTypeBadgeStyle(
                      evt.eventType
                    )}`}
                  >
                    {evt.eventType.replace(/_/g, " ")}
                  </span>
                </td>

                {/* Actor */}
                <td className="py-3 px-3 whitespace-nowrap">
                  <span className="text-cyan-400 font-semibold text-[11px]">{evt.actor}</span>
                </td>

                {/* Lineage Links */}
                <td className="py-3 px-3 whitespace-nowrap space-y-0.5 text-[10px]">
                  <Link
                    href={`/dashboard/incidents?incident=${encodeURIComponent(evt.incidentId)}`}
                    className="text-amber-400 hover:underline block"
                  >
                    Incident: {evt.incidentId}
                  </Link>
                  <Link
                    href={`/dashboard/remediation?incident=${encodeURIComponent(evt.incidentId)}`}
                    className="text-cyan-400 hover:underline block"
                  >
                    Plan: {evt.remediationPlanId}
                  </Link>
                </td>

                {/* Action & Summary */}
                <td className="py-3 px-3 max-w-[260px] space-y-0.5">
                  <p className="text-zinc-200 text-[11px] font-bold">{evt.action}</p>
                  <p className="text-zinc-400 text-[10px] leading-snug">{evt.summary}</p>
                </td>

                {/* Simulated HMAC Hash */}
                <td className="py-3 pl-3 text-right whitespace-nowrap">
                  <code className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-purple-400 text-[9px] font-mono inline-block">
                    {evt.simulatedIntegrityHash}
                  </code>
                </td>
              </tr>
            ))}

            {filteredEvents.length === 0 && (
              <tr>
                <td colSpan={6} className="py-6 text-center text-zinc-500 italic">
                  No audit events found matching event type filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <p className="text-[10px] text-zinc-600 italic">
        * Note: HMAC SHA-256 hashes and digital signatures displayed are simulated demonstration representations for audit trail UI visualization.
      </p>
    </div>
  );
}
