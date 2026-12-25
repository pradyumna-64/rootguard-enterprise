"use client";

import React, { useEffect, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useIncidentStore } from "@/stores/incident-store";
import { IncidentsFilterBar } from "@/components/incidents/IncidentsFilterBar";
import { IncidentsDataTable } from "@/components/incidents/IncidentsDataTable";
import { IncidentCommandDrawer } from "@/components/incidents/IncidentCommandDrawer";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";
import { EventStreamStatusBadge } from "@/components/common/EventStreamStatusBadge";

function IncidentsQueryHandler() {
  const searchParams = useSearchParams();
  const incidentParam = searchParams.get("incident");
  const { incidents, selectIncident } = useIncidentStore();

  useEffect(() => {
    if (incidentParam) {
      const matched = incidents.find((i) => i.id === incidentParam);
      if (matched) {
        selectIncident(matched.id);
      }
    }
  }, [incidentParam, incidents, selectIncident]);

  return null;
}

export default function IncidentsPage() {
  const { isLiveBackend, loadIncidentsFromAdapter } = useIncidentStore();

  useEffect(() => {
    loadIncidentsFromAdapter();
  }, [loadIncidentsFromAdapter]);

  return (
    <main
      aria-label="Incident Command Center"
      className="w-full space-y-6 p-4 md:p-6 text-zinc-100 max-w-[1600px] mx-auto"
    >
      <Suspense fallback={null}>
        <IncidentsQueryHandler />
      </Suspense>

      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl md:text-2xl font-bold tracking-tight text-zinc-100 font-mono">
              Incident Command Center
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={isLiveBackend} />
            <EventStreamStatusBadge />
          </div>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time incident triage, blast radius assessment &amp; autonomous remediation policy execution
          </p>
        </div>
      </div>

      {/* Filter Controls Bar */}
      <IncidentsFilterBar />

      {/* Main Incidents Table */}
      <IncidentsDataTable />

      {/* Slide-Over Detail Drawer */}
      <IncidentCommandDrawer />
    </main>
  );
}

