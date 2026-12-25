"use client";

import React from "react";
import { TelemetryStreamTable } from "@/components/telemetry/TelemetryStreamTable";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";
import { EventStreamStatusBadge } from "@/components/common/EventStreamStatusBadge";

export default function TelemetryStreamPage() {
  return (
    <main
      aria-label="Telemetry Stream Console"
      className="w-full space-y-6 p-4 md:p-6 text-zinc-100 max-w-[1600px] mx-auto"
    >
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl md:text-2xl font-bold tracking-tight text-zinc-100 font-mono">
              Telemetry Stream Console
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={true} />
            <EventStreamStatusBadge />
          </div>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time multi-tier ingestion stream displaying live metrics, traces, status codes, and customer transactions
          </p>
        </div>
      </div>

      {/* Main Telemetry Stream Data Table */}
      <TelemetryStreamTable />
    </main>
  );
}
