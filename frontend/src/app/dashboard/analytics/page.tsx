"use client";

import React from "react";
import { SloOverviewCard } from "@/components/slo/SloOverviewCard";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";
import { EventStreamStatusBadge } from "@/components/common/EventStreamStatusBadge";

export default function AnalyticsPage() {
  return (
    <main
      aria-label="Analytics and Service Level Objective Dashboard"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto"
    >
      {/* Page Title Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3 font-mono">
            <h1 className="text-lg md:text-xl font-black tracking-tight text-zinc-100">
              Analytics &amp; SLA Tracking
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={true} />
            <EventStreamStatusBadge />
          </div>
          <p className="text-xs font-mono text-zinc-500 mt-0.5">
            Service Level Objectives (SLO) • Error budget tracking • Service Availability &amp; Latency SLAs
          </p>
        </div>
      </div>

      {/* Main Content Area */}
      <div className="space-y-6">
        <SloOverviewCard />
      </div>
    </main>
  );
}
