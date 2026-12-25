"use client";

import React, { useEffect, useState, useCallback } from "react";
import { PostMortemReportCard } from "@/components/post-mortem/PostMortemReportCard";
import { PreventiveGuardrailsCard } from "@/components/post-mortem/PreventiveGuardrailsCard";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";
import { postMortemAdapter } from "@/services/adapters/post-mortem-adapter";
import type { PostMortemReport, PreventiveGuardrail } from "@/types/post-mortem";

export default function ReportsPage() {
  const [postMortem, setPostMortem] = useState<PostMortemReport | null>(null);
  const [guardrails, setGuardrails] = useState<PreventiveGuardrail[]>([]);
  const [isLiveBackend, setIsLiveBackend] = useState<boolean>(true);

  const fetchData = useCallback(async () => {
    try {
      const gList = await postMortemAdapter.listGuardrails();
      setGuardrails(gList);
      const pmList = await postMortemAdapter.listPostMortems();
      if (pmList.length > 0) {
        setPostMortem(pmList[0]);
      }
      setIsLiveBackend(true);
    } catch {
      setIsLiveBackend(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  return (
    <main
      aria-label="Incident Reports & Post-Mortem Retrospectives"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto"
    >
      {/* Page Title Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3 font-mono">
            <h1 className="text-lg md:text-xl font-black tracking-tight text-zinc-100">
              Incident Reports &amp; Retrospectives
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={isLiveBackend} />
          </div>
          <p className="text-xs font-mono text-zinc-500 mt-0.5">
            Post-Mortem retrospectives • Root cause lessons learned • Preventive advisory guardrails
          </p>
        </div>
      </div>

      {/* Grid Layout */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-7 space-y-6">
          {postMortem ? (
            <PostMortemReportCard report={postMortem} />
          ) : (
            <div className="p-8 rounded-xl bg-zinc-900/60 border border-zinc-800 text-center font-mono text-xs text-zinc-500">
              No incident post-mortem reports available for active context.
            </div>
          )}
        </div>
        <div className="xl:col-span-5 space-y-6">
          <PreventiveGuardrailsCard guardrails={guardrails} onRefresh={fetchData} />
        </div>
      </div>
    </main>
  );
}
