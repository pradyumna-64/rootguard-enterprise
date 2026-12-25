"use client";

import React from "react";
import Link from "next/link";

export interface LifecycleLineageBarProps {
  activeIncidentId?: string | null;
  activeServiceName?: string | null;
  activeRcaSessionId?: string | null;
  activeRemediationPlanId?: string | null;
  activeApprovalRequestId?: string | null;
  currentStage?: "incident" | "service" | "rca" | "remediation" | "governance";
  className?: string;
}

/**
 * LifecycleLineageBar — Reusable visual lifecycle breadcrumb bar
 *
 * Connects Incident → Service → RCA → Remediation → Governance into one seamless product flow.
 * Clicking available stage chips navigates to that stage with the active entity pre-selected.
 */
import { useDemoStore } from "@/stores/demo-store";

export function LifecycleLineageBar({
  activeIncidentId = "",
  activeServiceName = "",
  activeRcaSessionId = "",
  activeRemediationPlanId = "",
  activeApprovalRequestId = "",
  currentStage = "incident",
  className = "",
}: LifecycleLineageBarProps) {
  const isDemoMode = useDemoStore((s) => s.isDemoMode);

  const incId = activeIncidentId || (isDemoMode ? "INC-9041" : "");
  const svcName = activeServiceName || (incId === "INC-9041" ? "payment-gateway" : (incId ? "my-checkout-service" : ""));
  const rcaId = activeRcaSessionId || (incId ? (incId.startsWith("INC-") ? `rca-session-${incId.replace("INC-", "")}` : "rca-session-9041") : "");
  const remId = activeRemediationPlanId || (incId ? (incId.startsWith("INC-") ? `rem-plan-${incId.replace("INC-", "")}` : "rem-plan-9041") : "");
  const reqId = activeApprovalRequestId || (incId ? (incId.startsWith("INC-") ? `REQ-APP-${incId.replace("INC-", "")}` : "REQ-APP-9041") : "");

  const stages = [
    {
      key: "incident",
      label: "Incident",
      value: incId,
      href: `/dashboard/incidents?incident=${encodeURIComponent(incId)}`,
      badgeColor: "text-amber-400 border-amber-500/30 bg-amber-500/10",
    },
    {
      key: "service",
      label: "Service",
      value: svcName,
      href: `/dashboard/topology?service=${encodeURIComponent(svcName)}`,
      badgeColor: "text-sky-400 border-sky-500/30 bg-sky-500/10",
    },
    {
      key: "rca",
      label: "RCA Engine",
      value: rcaId,
      href: `/dashboard/ai-reasoning?incident=${encodeURIComponent(incId)}`,
      badgeColor: "text-purple-400 border-purple-500/30 bg-purple-500/10",
    },
    {
      key: "remediation",
      label: "Remediation",
      value: remId,
      href: `/dashboard/remediation?incident=${encodeURIComponent(incId)}${svcName ? `&service=${encodeURIComponent(svcName)}` : ""}`,
      badgeColor: "text-cyan-400 border-cyan-500/30 bg-cyan-500/10",
    },
    {
      key: "governance",
      label: "Governance",
      value: reqId,
      href: `/dashboard/governance?incident=${encodeURIComponent(incId)}${svcName ? `&service=${encodeURIComponent(svcName)}` : ""}${reqId ? `&request=${encodeURIComponent(reqId)}` : ""}`,
      badgeColor: "text-emerald-400 border-emerald-500/30 bg-emerald-500/10",
    },

  ];

  if (!incId) {
    return (
      <nav
        aria-label="Incident Lifecycle Lineage"
        className={`p-2.5 rounded-xl border bg-zinc-950/80 border-zinc-800/80 backdrop-blur-md flex flex-wrap items-center gap-2 font-mono text-xs ${className}`}
      >
        <span className="text-[10px] text-zinc-500 uppercase tracking-widest font-bold pr-1">
          Lifecycle Lineage:
        </span>
        <span className="text-zinc-500 italic">No Active Incident Lineage</span>
      </nav>
    );
  }

  return (
    <nav
      aria-label="Incident Lifecycle Lineage"
      className={`p-2.5 rounded-xl border bg-zinc-950/80 border-zinc-800/80 backdrop-blur-md flex flex-wrap items-center gap-2 font-mono text-xs ${className}`}
    >
      <span className="text-[10px] text-zinc-500 uppercase tracking-widest font-bold pr-1">
        Lifecycle Lineage:
      </span>

      {stages.map((st, idx) => {
        const isActive = currentStage === st.key;
        return (
          <React.Fragment key={st.key}>
            {idx > 0 && <span className="text-zinc-700 font-bold">&rarr;</span>}
            <Link
              href={st.href}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition-all duration-150 outline-none
                focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950
                ${
                  isActive
                    ? `${st.badgeColor} font-bold ring-1 ring-cyan-500/40 shadow-sm shadow-cyan-500/10`
                    : "text-zinc-400 border-zinc-800 bg-zinc-900/60 hover:text-zinc-200 hover:border-zinc-700"
                }`}
            >
              <span className="text-[9px] text-zinc-500 uppercase tracking-wider">
                {st.label}:
              </span>
              <span className="font-semibold">{st.value}</span>
            </Link>
          </React.Fragment>
        );
      })}
    </nav>
  );
}
