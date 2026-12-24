"use client";

import React, { useEffect, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { useRemediationStore } from "@/stores/remediation-store";
import { RemediationHeader } from "@/components/remediation/RemediationHeader";
import { PlaybookMatchingCard } from "@/components/remediation/PlaybookMatchingCard";
import { RemediationTimelinePanel } from "@/components/remediation/RemediationTimelinePanel";
import { RemediationRollbackPanel } from "@/components/remediation/RemediationRollbackPanel";
import { ValidationCriteriaCard } from "@/components/remediation/ValidationCriteriaCard";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";

import { PostMortemReportCard } from "@/components/post-mortem/PostMortemReportCard";
import { PreventiveGuardrailsCard } from "@/components/post-mortem/PreventiveGuardrailsCard";
import { postMortemAdapter } from "@/services/adapters/post-mortem-adapter";
import { PostMortemReport, PreventiveGuardrail } from "@/types/post-mortem";

function RemediationQueryHandler() {
  const searchParams = useSearchParams();
  const incidentParam = searchParams.get("incident") || "";
  const serviceParam = searchParams.get("service") || "";
  const planParam = searchParams.get("plan");
  const { activeOrg, loading: authLoading } = useAuth();
  const { plans, selectPlan, loadPlanFromAdapter, setOrganizationContext } = useRemediationStore();

  useEffect(() => {
    if (authLoading) return;
    if (activeOrg?.id) {
      setOrganizationContext(activeOrg.id);
    }
    loadPlanFromAdapter(incidentParam, serviceParam);
  }, [incidentParam, serviceParam, activeOrg?.id, authLoading, setOrganizationContext, loadPlanFromAdapter]);

  useEffect(() => {
    if (planParam) {
      const match = plans.find((p) => p.id === planParam);
      if (match) selectPlan(match.id);
    } else if (incidentParam) {
      const match = plans.find((p) => p.incidentId === incidentParam);
      if (match) selectPlan(match.id);
    } else if (serviceParam) {
      const match = plans.find((p) => p.serviceName === serviceParam);
      if (match) selectPlan(match.id);
    }
  }, [incidentParam, serviceParam, planParam, plans, selectPlan]);

  return null;
}

export default function RemediationPage() {
  const { isLiveBackend } = useRemediationStore();
  const [postMortem, setPostMortem] = React.useState<PostMortemReport | null>(null);
  const [guardrails, setGuardrails] = React.useState<PreventiveGuardrail[]>([]);

  const fetchPostMortemData = React.useCallback(async () => {
    try {
      const gList = await postMortemAdapter.listGuardrails();
      setGuardrails(gList);
      const pmList = await postMortemAdapter.listPostMortems();
      if (pmList.length > 0) {
        setPostMortem(pmList[0]);
      }
    } catch (err) {
      console.log("Post-mortem data fetch:", err);
    }
  }, []);

  useEffect(() => {
    fetchPostMortemData();
  }, [fetchPostMortemData]);

  return (
    <main
      aria-label="Autonomous Remediation and Mitigation Execution Engine Dashboard"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto"
    >
      <Suspense fallback={null}>
        <RemediationQueryHandler />
      </Suspense>

      {/* Page Title & Subtitle */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-lg md:text-xl font-black font-mono tracking-tight text-zinc-100">
              Autonomous Remediation & Closed-Loop Intelligence
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={isLiveBackend} />
          </div>
          <p className="text-xs font-mono text-zinc-500 mt-0.5">
            Deterministic execution simulation • Matched playbook policies • Post-Mortem Retrospectives • Advisory Guardrails
          </p>
        </div>
      </div>

      {/* Header Controls Bar — Target Plan Selector & Lineage Badges */}
      <RemediationHeader />

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-7 space-y-6">
          <PlaybookMatchingCard />
          <RemediationTimelinePanel />
          {postMortem && <PostMortemReportCard report={postMortem} />}
        </div>
        <div className="xl:col-span-5 space-y-6">
          <RemediationRollbackPanel />
          <ValidationCriteriaCard />
          <PreventiveGuardrailsCard guardrails={guardrails} onRefresh={fetchPostMortemData} />
        </div>
      </div>
    </main>
  );
}
