import React from "react";
import { DashboardHeader } from "@/components/dashboard/DashboardHeader";
import { AIInsightBanner } from "@/components/dashboard/AIInsightBanner";
import { MetricsOverviewGrid } from "@/components/dashboard/MetricsOverviewGrid";
import { IncidentsFeedCard } from "@/components/dashboard/IncidentsFeedCard";
import { ServicesHealthGridCard } from "@/components/dashboard/ServicesHealthGridCard";

import { UnifiedControlPlaneCard } from "@/components/intelligence/UnifiedControlPlaneCard";

export const metadata = {
  title: "Dashboard Overview - RootGuard Enterprise",
  description: "Operational incident intelligence, system health score & telemetry throughput",
};

export default function DashboardPage() {
  return (
    <main
      aria-label="Operational Dashboard Overview"
      className="w-full space-y-6 p-4 md:p-6 text-zinc-100 max-w-[1600px] mx-auto"
    >
      {/* 1. Control Header */}
      <DashboardHeader />

      {/* F5.15 Unified Reliability Control Plane Card */}
      <UnifiedControlPlaneCard />

      {/* 2. Highlighted AI Insight Recommendation Banner */}
      <AIInsightBanner />

      {/* 3. System Key Performance Indicators Grid */}
      <MetricsOverviewGrid />

      {/* 4. Main Operational Data Grid (2-Column Desktop / 1-Column Mobile) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Incidents Feed (7 cols on desktop) */}
        <div className="xl:col-span-7">
          <IncidentsFeedCard />
        </div>

        {/* Services Health Grid (5 cols on desktop) */}
        <div className="xl:col-span-5">
          <ServicesHealthGridCard />
        </div>
      </div>
    </main>
  );
}
