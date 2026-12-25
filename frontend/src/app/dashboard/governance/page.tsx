"use client";

import React, { useEffect, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useGovernanceStore } from "@/stores/governance-store";
import { GovernanceHeader } from "@/components/governance/GovernanceHeader";
import { PolicyGuardrailsCard } from "@/components/governance/PolicyGuardrailsCard";
import { ApprovalQueuePanel } from "@/components/governance/ApprovalQueuePanel";
import { ApprovalRequestModal } from "@/components/governance/ApprovalRequestModal";
import { AuditTrailTable } from "@/components/governance/AuditTrailTable";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";
import { EventStreamStatusBadge } from "@/components/common/EventStreamStatusBadge";
import { SloOverviewCard } from "@/components/slo/SloOverviewCard";
import type { AuditEventType } from "@/types/governance";

function GovernanceQueryHandler() {
  const searchParams = useSearchParams();
  const requestParam = searchParams.get("request");
  const incidentParam = searchParams.get("incident");
  const serviceParam = searchParams.get("service");
  const filterParam = searchParams.get("filter");

  const { approvalRequests, selectRequest, openApprovalModal, setFilterEventType } =
    useGovernanceStore();

  useEffect(() => {
    if (requestParam) {
      const match = approvalRequests.find((r) => r.id === requestParam);
      if (match) {
        selectRequest(match.id);
      }
    } else if (incidentParam) {
      const match = approvalRequests.find((r) => r.incidentId === incidentParam);
      if (match) {
        selectRequest(match.id);
      }
    } else if (serviceParam) {
      const match = approvalRequests.find((r) => r.serviceName === serviceParam);
      if (match) {
        selectRequest(match.id);
      }
    } else if (approvalRequests.length > 0) {
      selectRequest(approvalRequests[0].id);
    }

    if (filterParam) {
      setFilterEventType(filterParam as AuditEventType | "ALL");
    }
  }, [requestParam, incidentParam, serviceParam, filterParam, approvalRequests, selectRequest, openApprovalModal, setFilterEventType]);

  return null;
}


export default function GovernancePage() {
  const { isLiveBackend, loadGovernanceFromAdapter } = useGovernanceStore();

  useEffect(() => {
    loadGovernanceFromAdapter();
  }, [loadGovernanceFromAdapter]);

  return (
    <main
      aria-label="Enterprise Policy Guardrails and Governance Dashboard"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto"
    >
      <Suspense fallback={null}>
        <GovernanceQueryHandler />
      </Suspense>

      {/* Page Title */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3 font-mono">
            <h1 className="text-lg md:text-xl font-black tracking-tight text-zinc-100">
              Policy Guardrails &amp; Governance
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={isLiveBackend} />
            <EventStreamStatusBadge />
          </div>
          <p className="text-xs font-mono text-zinc-500 mt-0.5">
            Deterministic policy verification • Human-in-the-loop sign-off queue • Simulated compliance audit trail
          </p>
        </div>
      </div>

      {/* Header Control Bar */}
      <GovernanceHeader />

      {/* Two-Column Grid Layout (≥ 1280px) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left Column — HITL Approval Queue & Policy Guardrails Table */}
        <div className="xl:col-span-7 space-y-6">
          <SloOverviewCard />
          <ApprovalQueuePanel />
          <PolicyGuardrailsCard />
        </div>

        {/* Right Column — Compliance Audit Trail Table */}
        <div className="xl:col-span-5 space-y-6">
          <AuditTrailTable />
        </div>
      </div>

      {/* Slide-Over Authorization Modal */}
      <ApprovalRequestModal />
    </main>
  );
}

