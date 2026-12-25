"use client";

import React, { useEffect, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import { useIncidentStore } from "@/stores/incident-store";
import { AIReasoningHeader } from "@/components/ai-reasoning/AIReasoningHeader";
import { RCAHypothesisGraph } from "@/components/ai-reasoning/RCAHypothesisGraph";
import { EvidenceCorrelationPanel } from "@/components/ai-reasoning/EvidenceCorrelationPanel";
import { AgenticReasoningTrace } from "@/components/ai-reasoning/AgenticReasoningTrace";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";

import { useDemoStore } from "@/stores/demo-store";

function AIReasoningQueryHandler() {
  const isDemoMode = useDemoStore((s) => s.isDemoMode);
  const searchParams = useSearchParams();
  const incidentParam = searchParams.get("incident") || "";
  const serviceParam = searchParams.get("service") || (incidentParam === "INC-9041" ? "payment-gateway" : (incidentParam ? "my-checkout-service" : ""));
  const sessionParam = searchParams.get("session");
  const { sessions, selectSession, loadRcaFromAdapter } = useAiReasoningStore();

  useEffect(() => {
    if (!incidentParam && !serviceParam && !isDemoMode) {
      useAiReasoningStore.setState({ sessions: [], activeSessionId: null, selectedHypothesisId: null });
      return;
    }
    loadRcaFromAdapter(incidentParam, serviceParam);
  }, [incidentParam, serviceParam, isDemoMode, loadRcaFromAdapter]);

  useEffect(() => {
    if (sessionParam) {
      const match = sessions.find((s) => s.id === sessionParam);
      if (match) selectSession(match.id);
    } else if (incidentParam) {
      const match = sessions.find((s) => s.incidentId === incidentParam);
      if (match) selectSession(match.id);
    } else if (serviceParam) {
      const match = sessions.find((s) => s.serviceName === serviceParam);
      if (match) selectSession(match.id);
    }
  }, [incidentParam, serviceParam, sessionParam, sessions, selectSession]);

  return null;
}

export default function AIReasoningPage() {
  const { isLiveBackend, aiProviderStatus } = useAiReasoningStore();
  const { loadIncidentsFromAdapter } = useIncidentStore();

  useEffect(() => {
    loadIncidentsFromAdapter();
  }, [loadIncidentsFromAdapter]);

  const badgeLabel =
    aiProviderStatus === "LIVE_API_BACKEND_AI"
      ? "LIVE API + BACKEND AI"
      : aiProviderStatus === "LIVE_API_DETERMINISTIC"
        ? "LIVE API + DETERMINISTIC FALLBACK"
        : "SEED FALLBACK";

  return (
    <main
      aria-label="AI Root Cause Analysis Dashboard"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto"
    >
      <Suspense fallback={null}>
        <AIReasoningQueryHandler />
      </Suspense>

      {/* Page Title */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-lg md:text-xl font-black font-mono tracking-tight text-zinc-100">
              AI Root Cause Analysis
            </h1>
            <ApiConnectionStatusBadge
              isLiveBackend={isLiveBackend}
              labelOverride={badgeLabel}
            />
          </div>
          <p className="text-xs font-mono text-zinc-500 mt-0.5">
            Explainable agent reasoning · Telemetry evidence correlation · Zero thought leakage
          </p>
        </div>
      </div>

      {/* Header Control Bar — incident selector + score + status */}
      <AIReasoningHeader />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <RCAHypothesisGraph />
        <EvidenceCorrelationPanel />
      </div>

      {/* Full-width Explainable Reasoning Trace + Remediation */}
      <AgenticReasoningTrace />
    </main>
  );
}

