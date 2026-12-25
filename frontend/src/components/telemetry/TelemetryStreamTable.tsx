"use client";

import React, { useEffect, useState, useMemo } from "react";
import { fetchTelemetryEvents, TelemetryEventDTO } from "@/services/adapters/telemetry-adapter";

export function TelemetryStreamTable() {
  const [events, setEvents] = useState<TelemetryEventDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [selectedEventType, setSelectedEventType] = useState<string>("ALL");
  const [selectedStatus, setSelectedStatus] = useState<string>("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const loadEvents = async () => {
    setLoading(true);
    const data = await fetchTelemetryEvents(150);
    setEvents(data);
    setLoading(false);
  };

  useEffect(() => {
    loadEvents();
  }, []);

  useEffect(() => {
    if (!autoRefresh) return;
    const interval = setInterval(() => {
      fetchTelemetryEvents(150).then((data) => setEvents(data));
    }, 5000);
    return () => clearInterval(interval);
  }, [autoRefresh]);

  // Derived Stats
  const totalEvents = events.length;
  const avgLatency = useMemo(() => {
    const latencies = events.map((e) => e.latency_ms).filter((l): l is number => l !== undefined && l !== null);
    if (latencies.length === 0) return 0;
    return Math.round(latencies.reduce((a, b) => a + b, 0) / latencies.length);
  }, [events]);

  const totalErrors = useMemo(() => {
    return events.reduce((sum, e) => sum + (e.error_count || (e.status_code && e.status_code >= 500 ? 1 : 0)), 0);
  }, [events]);

  // Filtered Events
  const filteredEvents = useMemo(() => {
    return events.filter((e) => {
      // Event Type Filter
      if (selectedEventType !== "ALL" && e.event_type !== selectedEventType) {
        return false;
      }
      // Status Code Filter
      if (selectedStatus === "200" && (e.status_code && e.status_code >= 300)) {
        return false;
      }
      if (selectedStatus === "500" && (!e.status_code || e.status_code < 500)) {
        return false;
      }

      // Search Query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const serviceName = (e.payload_json?.service_name || e.payload_json?.app_name || e.service_id || "").toString().toLowerCase();
        const traceId = (e.trace_id || e.payload_json?.customer_checkout_tx_id || e.span_id || "").toString().toLowerCase();
        const exceptionClass = (e.payload_json?.exception_class || "").toString().toLowerCase();
        const metricName = (e.metric_name || "").toString().toLowerCase();

        return serviceName.includes(q) || traceId.includes(q) || exceptionClass.includes(q) || metricName.includes(q);
      }

      return true;
    });
  }, [events, selectedEventType, selectedStatus, searchQuery]);

  const getServiceName = (e: TelemetryEventDTO) => {
    if (e.payload_json?.service_name) return e.payload_json.service_name;
    if (e.payload_json?.app_name) return e.payload_json.app_name;
    if (e.service_id) return `Svc-${e.service_id.slice(0, 8)}`;
    return "Unknown Service";
  };

  const getTraceOrTxId = (e: TelemetryEventDTO) => {
    if (e.trace_id) return e.trace_id;
    if (e.payload_json?.customer_checkout_tx_id) return e.payload_json.customer_checkout_tx_id;
    if (e.span_id) return e.span_id;
    return "N/A";
  };

  return (
    <div className="space-y-6">
      {/* Top Overview Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 backdrop-blur-md">
          <span className="text-[11px] uppercase tracking-wider text-zinc-400">Total Ingested Events</span>
          <div className="text-2xl font-bold text-zinc-100 mt-1">{totalEvents}</div>
          <span className="text-[10px] text-emerald-400">Real-time PostgreSQL Stream</span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 backdrop-blur-md">
          <span className="text-[11px] uppercase tracking-wider text-zinc-400">Avg Ingestion Latency</span>
          <div className="text-2xl font-bold text-cyan-400 mt-1">{avgLatency} ms</div>
          <span className="text-[10px] text-zinc-500">P99 Evaluated</span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 backdrop-blur-md">
          <span className="text-[11px] uppercase tracking-wider text-zinc-400">Total Error Count</span>
          <div className="text-2xl font-bold text-red-400 mt-1">{totalErrors}</div>
          <span className="text-[10px] text-red-400/80">HTTP 5xx &amp; Exceptions</span>
        </div>

        <div className="p-4 rounded-xl bg-zinc-900/60 border border-zinc-800 backdrop-blur-md">
          <span className="text-[11px] uppercase tracking-wider text-zinc-400">Stream Status</span>
          <div className="text-2xl font-bold text-emerald-400 mt-1">ACTIVE</div>
          <span className="text-[10px] text-zinc-400">5s Poll Interval</span>
        </div>
      </div>

      {/* Filter and Control Bar */}
      <div className="p-4 rounded-xl bg-zinc-900/80 border border-zinc-800 flex flex-col md:flex-row md:items-center justify-between gap-4 font-mono">
        <div className="flex flex-wrap items-center gap-3">
          {/* Search Input */}
          <input
            type="text"
            placeholder="Filter trace_id, service, tx_id..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="px-3 py-1.5 bg-zinc-950 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:ring-1 focus:ring-cyan-500 outline-none w-64"
          />

          {/* Event Type Filter */}
          <select
            value={selectedEventType}
            onChange={(e) => setSelectedEventType(e.target.value)}
            className="px-3 py-1.5 bg-zinc-950 border border-zinc-800 rounded-lg text-xs text-zinc-300 outline-none"
          >
            <option value="ALL">All Event Types</option>
            <option value="METRIC">METRIC</option>
            <option value="TRACE">TRACE</option>
            <option value="LOG">LOG</option>
            <option value="ERROR">ERROR</option>
          </select>

          {/* Status Code Filter */}
          <select
            value={selectedStatus}
            onChange={(e) => setSelectedStatus(e.target.value)}
            className="px-3 py-1.5 bg-zinc-950 border border-zinc-800 rounded-lg text-xs text-zinc-300 outline-none"
          >
            <option value="ALL">All Status Codes</option>
            <option value="200">HTTP 2xx (Success)</option>
            <option value="500">HTTP 5xx (Errors)</option>
          </select>
        </div>

        <div className="flex items-center space-x-3">
          <label className="flex items-center space-x-2 text-xs text-zinc-400 cursor-pointer">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="accent-cyan-500 rounded"
            />
            <span>Auto-Refresh (5s)</span>
          </label>

          <button
            type="button"
            onClick={loadEvents}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-bold text-zinc-200 border border-zinc-700 transition-colors cursor-pointer disabled:opacity-50"
          >
            {loading ? "Loading..." : "🔄 Refresh"}
          </button>
        </div>
      </div>

      {/* Main Telemetry Table */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 overflow-hidden font-mono">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-300">
            <thead className="bg-zinc-950 text-zinc-400 uppercase tracking-wider text-[11px] border-b border-zinc-800">
              <tr>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Service / Source</th>
                <th className="px-4 py-3">Event Type</th>
                <th className="px-4 py-3">Latency</th>
                <th className="px-4 py-3">HTTP Status</th>
                <th className="px-4 py-3">Error Count</th>
                <th className="px-4 py-3">Trace / Tx ID</th>
                <th className="px-4 py-3 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60">
              {loading && events.length === 0 ? (
                <tr>
                  <td colSpan={8} className="p-8 text-center text-zinc-500">
                    Loading telemetry stream from RootGuard API...
                  </td>
                </tr>
              ) : filteredEvents.length === 0 ? (
                <tr>
                  <td colSpan={8} className="p-8 text-center text-zinc-500">
                    No telemetry events matched your filter. Execute customer checkouts or trigger demo outage to stream telemetry.
                  </td>
                </tr>
              ) : (
                filteredEvents.map((event) => {
                  const serviceName = getServiceName(event);
                  const traceId = getTraceOrTxId(event);
                  const isError = (event.status_code && event.status_code >= 500) || (event.error_count && event.error_count > 0);
                  const isExpanded = expandedId === event.id;

                  return (
                    <React.Fragment key={event.id}>
                      <tr className={`hover:bg-zinc-800/40 transition-colors ${isError ? "bg-red-500/5" : ""}`}>
                        <td className="px-4 py-3 text-zinc-400 whitespace-nowrap">
                          {new Date(event.timestamp).toLocaleString("en-US", {
                            hour12: false,
                            month: "short",
                            day: "2-digit",
                            hour: "2-digit",
                            minute: "2-digit",
                            second: "2-digit",
                          })}
                        </td>
                        <td className="px-4 py-3 font-bold text-zinc-200">
                          <span className="px-2 py-0.5 rounded bg-zinc-800 border border-zinc-700 text-cyan-300">
                            {serviceName}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                            event.event_type === "ERROR"
                              ? "bg-red-500/20 border-red-500/40 text-red-400"
                              : "bg-blue-500/20 border-blue-500/40 text-blue-300"
                          }`}>
                            {event.event_type}
                          </span>
                        </td>
                        <td className="px-4 py-3 font-semibold">
                          {event.latency_ms !== undefined && event.latency_ms !== null ? (
                            <span className={event.latency_ms > 1000 ? "text-red-400" : event.latency_ms > 300 ? "text-amber-400" : "text-emerald-400"}>
                              {event.latency_ms.toFixed(1)} ms
                            </span>
                          ) : (
                            <span className="text-zinc-500">—</span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          {event.status_code ? (
                            <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                              event.status_code >= 500
                                ? "bg-red-500/20 border-red-500/40 text-red-400"
                                : event.status_code >= 400
                                ? "bg-amber-500/20 border-amber-500/40 text-amber-400"
                                : "bg-emerald-500/20 border-emerald-500/40 text-emerald-300"
                            }`}>
                              {event.status_code}
                            </span>
                          ) : (
                            <span className="text-zinc-500">—</span>
                          )}
                        </td>
                        <td className="px-4 py-3 font-bold">
                          {event.error_count && event.error_count > 0 ? (
                            <span className="text-red-400">⚠️ {event.error_count}</span>
                          ) : (
                            <span className="text-zinc-500">0</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-zinc-400 truncate max-w-[140px]" title={traceId}>
                          {traceId}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => setExpandedId(isExpanded ? null : event.id)}
                            className="px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-[11px] text-zinc-300 transition-colors cursor-pointer"
                          >
                            {isExpanded ? "Hide" : "Inspect Payload"}
                          </button>
                        </td>
                      </tr>

                      {/* Expandable JSON Detail View */}
                      {isExpanded && (
                        <tr className="bg-zinc-950/80 border-b border-zinc-800">
                          <td colSpan={8} className="p-4 space-y-2">
                            <div className="flex items-center justify-between text-xs text-zinc-400">
                              <span className="font-bold text-cyan-400">Telemetry Event Payload Breakdown (ID: {event.id})</span>
                              <span>Source ID: {event.source_id}</span>
                            </div>
                            <pre className="p-3 rounded bg-zinc-900 border border-zinc-800 text-[11px] text-zinc-300 overflow-x-auto">
                              {JSON.stringify(
                                {
                                  id: event.id,
                                  organization_id: event.organization_id,
                                  source_id: event.source_id,
                                  service_id: event.service_id,
                                  event_type: event.event_type,
                                  metric_name: event.metric_name,
                                  latency_ms: event.latency_ms,
                                  status_code: event.status_code,
                                  error_count: event.error_count,
                                  trace_id: event.trace_id,
                                  span_id: event.span_id,
                                  timestamp: event.timestamp,
                                  payload_json: event.payload_json,
                                },
                                null,
                                2
                              )}
                            </pre>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
