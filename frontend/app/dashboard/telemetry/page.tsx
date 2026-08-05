"use client";

import React, { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import {
  telemetryApiClient,
  TelemetrySource,
  TelemetryEvent,
  DeadLetterTelemetry,
  TelemetryStats,
} from "@/lib/telemetry-api";
import { projectApiClient, Service, BusinessFlow } from "@/lib/project-api";
import {
  Activity,
  Radio,
  ShieldCheck,
  AlertTriangle,
  Plus,
  RefreshCw,
  Server,
  Layers,
  Cpu,
  Globe,
  Database,
  Trash2,
  Edit3,
  CheckCircle2,
  XCircle,
  Clock,
  Filter,
  FileCode,
  Zap,
} from "lucide-react";

export default function TelemetryDashboardPage() {
  const { activeOrg, accessToken } = useAuth();

  // Tab State
  const [activeTab, setActiveTab] = useState<"sources" | "feed" | "dlq">("sources");

  // Data States
  const [sources, setSources] = useState<TelemetrySource[]>([]);
  const [events, setEvents] = useState<TelemetryEvent[]>([]);
  const [dlqEvents, setDlqEvents] = useState<DeadLetterTelemetry[]>([]);
  const [stats, setStats] = useState<TelemetryStats | null>(null);

  const [services, setServices] = useState<Service[]>([]);
  const [flows, setFlows] = useState<BusinessFlow[]>([]);

  // Filter States for Live Feed
  const [selectedEventType, setSelectedEventType] = useState<string>("ALL");
  const [selectedSourceId, setSelectedSourceId] = useState<string>("ALL");

  // Loading & Action States
  const [loading, setLoading] = useState(true);
  const [polling, setPolling] = useState(true);
  const [showCreateSourceModal, setShowCreateSourceModal] = useState(false);
  const [showIngestTestModal, setShowIngestTestModal] = useState(false);

  // Form States for Create Source
  const [newSourceName, setNewSourceName] = useState("");
  const [newSourceType, setNewSourceType] = useState<string>("CUSTOM_WEBHOOK");

  // Form States for Ingest Test
  const [testSourceId, setTestSourceId] = useState<string>("");
  const [testServiceId, setTestServiceId] = useState<string>("");
  const [testEventType, setTestEventType] = useState<string>("METRIC");
  const [testLatency, setTestLatency] = useState<number>(150);
  const [testMetricName, setTestMetricName] = useState<string>("http_request_duration_ms");
  const [ingestSuccessMsg, setIngestSuccessMsg] = useState<string | null>(null);

  // Selected Detail Modal
  const [inspectEvent, setInspectEvent] = useState<TelemetryEvent | DeadLetterTelemetry | null>(null);

  // 1. Initial Load & Polling Loop
  useEffect(() => {
    if (!accessToken || !activeOrg) return;
    loadInitialData();

    const interval = setInterval(() => {
      if (polling && accessToken && activeOrg) {
        refreshLiveData();
      }
    }, 3000);

    return () => clearInterval(interval);
  }, [activeOrg, accessToken, polling, selectedEventType, selectedSourceId]);

  const loadInitialData = async () => {
    if (!accessToken || !activeOrg) return;
    try {
      setLoading(true);
      const [srcList, statData, dlqData, evList] = await Promise.all([
        telemetryApiClient.listSources(accessToken),
        telemetryApiClient.getStats(accessToken),
        telemetryApiClient.listDeadLetter(accessToken),
        telemetryApiClient.listEvents(accessToken, {
          event_type: selectedEventType !== "ALL" ? selectedEventType : undefined,
          source_id: selectedSourceId !== "ALL" ? selectedSourceId : undefined,
          limit: 50,
        }),
      ]);

      setSources(srcList);
      setStats(statData);
      setDlqEvents(dlqData);
      setEvents(evList);

      if (srcList.length > 0) {
        setTestSourceId(srcList[0].id);
      }

      // Load projects/environments/services by resolving target environment from active Business Flows
      try {
        const projs = await projectApiClient.listProjects(accessToken, activeOrg.id);
        const discoveredFlows: BusinessFlow[] = [];
        const targetEnvIds = new Set<string>();

        // 1. Traverse projects and environments to locate active Business Flows
        for (const proj of projs) {
          try {
            const envs = await projectApiClient.listEnvironments(accessToken, proj.id);
            for (const env of envs) {
              const flowList = await projectApiClient.listBusinessFlows(accessToken, env.id);
              if (flowList.length > 0) {
                discoveredFlows.push(...flowList);
                targetEnvIds.add(env.id);
              }
            }
          } catch (envErr) {
            console.warn(`Error scanning environments for project ${proj.id}:`, envErr);
          }
        }

        setFlows(discoveredFlows);

        // Selection Strategy:
        // Priority 1: Environments containing active Business Flows
        // Priority 2: Fallback - scan all environments if no Business Flows exist in organization
        let selectedEnvsToFetch: string[] = Array.from(targetEnvIds);

        if (selectedEnvsToFetch.length === 0) {
          for (const proj of projs) {
            try {
              const envs = await projectApiClient.listEnvironments(accessToken, proj.id);
              for (const env of envs) {
                selectedEnvsToFetch.push(env.id);
              }
            } catch (err) {
              // Ignore fallback scan error
            }
          }
        }

        // 2. Fetch services for the resolved Business Flow environment(s)
        const resolvedServices: Service[] = [];
        const seenSvcIds = new Set<string>();

        for (const envId of selectedEnvsToFetch) {
          try {
            const svcList = await projectApiClient.listServices(accessToken, envId);
            for (const svc of svcList) {
              if (!seenSvcIds.has(svc.id)) {
                seenSvcIds.add(svc.id);
                resolvedServices.push(svc);
              }
            }
          } catch (svcErr) {
            console.warn(`Error fetching services for environment ${envId}:`, svcErr);
          }
        }

        setServices(resolvedServices);
        if (resolvedServices.length > 0) {
          setTestServiceId((prev) => (prev && seenSvcIds.has(prev) ? prev : resolvedServices[0].id));
        }
      } catch (err) {
        console.warn("Service load note:", err);
      }
    } catch (err) {
      console.error("Telemetry data load error:", err);
    } finally {
      setLoading(false);
    }
  };

  const refreshLiveData = async () => {
    if (!accessToken) return;
    try {
      const [statData, dlqData, evList] = await Promise.all([
        telemetryApiClient.getStats(accessToken),
        telemetryApiClient.listDeadLetter(accessToken),
        telemetryApiClient.listEvents(accessToken, {
          event_type: selectedEventType !== "ALL" ? selectedEventType : undefined,
          source_id: selectedSourceId !== "ALL" ? selectedSourceId : undefined,
          limit: 50,
        }),
      ]);
      setStats(statData);
      setDlqEvents(dlqData);
      setEvents(evList);
    } catch (err) {
      console.error("Live telemetry poll error:", err);
    }
  };

  // Actions
  const handleCreateSource = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrg || !newSourceName.trim()) return;
    try {
      await telemetryApiClient.createSource(
        accessToken,
        activeOrg.id,
        newSourceName.trim(),
        newSourceType
      );
      setNewSourceName("");
      setShowCreateSourceModal(false);
      loadInitialData();
    } catch (err: any) {
      alert(err.message || "Failed to create telemetry source");
    }
  };

  const handleDeleteSource = async (id: string) => {
    if (!accessToken || !confirm("Are you sure you want to delete this telemetry source?")) return;
    try {
      await telemetryApiClient.deleteSource(accessToken, id);
      loadInitialData();
    } catch (err: any) {
      alert(err.message || "Failed to delete source");
    }
  };

  const handleTestIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !testSourceId) return;
    try {
      const res = await telemetryApiClient.ingest(accessToken, {
        source_id: testSourceId,
        service_id: testServiceId || undefined,
        event_type: testEventType,
        metric_name: testMetricName,
        metric_value: testLatency,
        latency_ms: testLatency,
        request_count: 1,
        error_count: testLatency > 1000 ? 1 : 0,
        status_code: testLatency > 1000 ? 500 : 200,
        timestamp: new Date().toISOString(),
      });

      setIngestSuccessMsg(
        res.status === "ACCEPTED"
          ? `✓ Telemetry Ingested: ${res.message}`
          : `⚠ Rejected to DLQ: ${res.message} [Rule: ${res.validation_rule_code}]`
      );
      setTimeout(() => setIngestSuccessMsg(null), 4000);
      refreshLiveData();
    } catch (err: any) {
      alert(err.message || "Ingest test failed");
    }
  };

  const getSourceIcon = (type: string) => {
    switch (type) {
      case "OTLP":
        return <Radio className="h-4 w-4 text-indigo-400" />;
      case "PROMETHEUS":
        return <Cpu className="h-4 w-4 text-amber-400" />;
      case "CLOUDWATCH":
        return <Globe className="h-4 w-4 text-sky-400" />;
      default:
        return <Activity className="h-4 w-4 text-emerald-400" />;
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
            <Radio className="h-6 w-6 text-primary" />
            Telemetry Stream Foundation
          </h1>
          <p className="text-sm text-muted-foreground">
            Multi-Tenant Ingestion Gateway, Validation Hygiene Filters & Live Event Stream
          </p>
        </div>

        {/* Action Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setPolling(!polling)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
              polling
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                : "border-border bg-card text-muted-foreground"
            }`}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? "animate-spin" : ""}`} />
            {polling ? "Live Polling Active (3s)" : "Polling Paused"}
          </button>

          <button
            onClick={() => setShowIngestTestModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-3 py-2 text-xs font-semibold text-primary hover:bg-primary/20 transition"
          >
            <Zap className="h-3.5 w-3.5" />
            Test Ingestion Payload
          </button>

          <button
            onClick={() => setShowCreateSourceModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90 transition"
          >
            <Plus className="h-4 w-4" />
            Add Telemetry Source
          </button>
        </div>
      </div>

      {ingestSuccessMsg && (
        <div className="p-4 rounded-xl bg-primary/10 border border-primary/20 text-primary text-xs font-medium flex items-center justify-between">
          <span>{ingestSuccessMsg}</span>
          <button onClick={() => setIngestSuccessMsg(null)}>✕</button>
        </div>
      )}

      {/* Top Overview Metric Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        {/* Total Ingested */}
        <div className="rounded-xl border border-border bg-card p-5 space-y-2 shadow-sm">
          <div className="flex items-center justify-between text-xs text-muted-foreground uppercase font-semibold">
            <span>Total Ingested</span>
            <Activity className="h-4 w-4 text-primary" />
          </div>
          <div className="text-2xl font-extrabold text-foreground">
            {stats?.total_ingested ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground">Processed by BFIE Collector</div>
        </div>

        {/* Validated Events */}
        <div className="rounded-xl border border-border bg-card p-5 space-y-2 shadow-sm">
          <div className="flex items-center justify-between text-xs text-emerald-400 uppercase font-semibold">
            <span>Validated & Normalized</span>
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-extrabold text-emerald-400">
            {stats?.validated_events ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground">Passed all hygiene validation rules</div>
        </div>

        {/* Dead Letter Queue */}
        <div className="rounded-xl border border-border bg-card p-5 space-y-2 shadow-sm">
          <div className="flex items-center justify-between text-xs text-rose-400 uppercase font-semibold">
            <span>Dead Letter Queue (DLQ)</span>
            <AlertTriangle className="h-4 w-4 text-rose-400" />
          </div>
          <div className="text-2xl font-extrabold text-rose-400">
            {stats?.dead_letter_events ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground">Rejected malformed/invalid payloads</div>
        </div>

        {/* Active Sources */}
        <div className="rounded-xl border border-border bg-card p-5 space-y-2 shadow-sm">
          <div className="flex items-center justify-between text-xs text-sky-400 uppercase font-semibold">
            <span>Telemetry Sources</span>
            <Radio className="h-4 w-4 text-sky-400" />
          </div>
          <div className="text-2xl font-extrabold text-foreground">
            {sources.length}
          </div>
          <div className="text-[11px] text-muted-foreground">OTLP / Prometheus / Webhooks</div>
        </div>
      </div>

      {/* Tabs Control */}
      <div className="border-b border-border flex items-center gap-6 text-sm font-semibold">
        <button
          onClick={() => setActiveTab("sources")}
          className={`pb-3 transition border-b-2 ${
            activeTab === "sources"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          Telemetry Sources ({sources.length})
        </button>
        <button
          onClick={() => setActiveTab("feed")}
          className={`pb-3 transition border-b-2 flex items-center gap-2 ${
            activeTab === "feed"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
          Live Event Stream ({events.length})
        </button>
        <button
          onClick={() => setActiveTab("dlq")}
          className={`pb-3 transition border-b-2 flex items-center gap-2 ${
            activeTab === "dlq"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          Validation & DLQ ({dlqEvents.length})
        </button>
      </div>

      {/* Tab 1: Telemetry Sources */}
      {activeTab === "sources" && (
        <div className="rounded-xl border border-border bg-card p-6 space-y-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-foreground text-base">Configured Ingestion Sources</h3>
            <button
              onClick={() => setShowCreateSourceModal(true)}
              className="text-xs text-primary font-semibold hover:underline flex items-center gap-1"
            >
              + Add New Source
            </button>
          </div>

          {sources.length === 0 ? (
            <div className="text-center p-8 rounded-xl border border-dashed border-border space-y-3">
              <Radio className="h-10 w-10 text-muted-foreground/40 mx-auto" />
              <div className="font-semibold text-foreground text-sm">No Telemetry Sources Configured</div>
              <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                Create your first ingestion source (OTLP, Prometheus, CloudWatch, Custom Webhook) to begin collecting microservice telemetry.
              </p>
              <button
                onClick={() => setShowCreateSourceModal(true)}
                className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90"
              >
                + Create Telemetry Source
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-accent/30 text-muted-foreground uppercase text-[10px] font-semibold">
                  <tr>
                    <th className="p-3">Source Name</th>
                    <th className="p-3">Type</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Source ID</th>
                    <th className="p-3">Created</th>
                    <th className="p-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {sources.map((src) => (
                    <tr key={src.id} className="hover:bg-accent/20 transition">
                      <td className="p-3 font-semibold text-foreground flex items-center gap-2">
                        {getSourceIcon(src.source_type)}
                        {src.name}
                      </td>
                      <td className="p-3 font-mono">
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-primary/10 text-primary border border-primary/20">
                          {src.source_type}
                        </span>
                      </td>
                      <td className="p-3">
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          ACTIVE
                        </span>
                      </td>
                      <td className="p-3 font-mono text-[11px] text-muted-foreground">
                        {src.id}
                      </td>
                      <td className="p-3 text-muted-foreground">
                        {new Date(src.created_at).toLocaleTimeString()}
                      </td>
                      <td className="p-3 text-right">
                        <button
                          onClick={() => handleDeleteSource(src.id)}
                          className="p-1 text-muted-foreground hover:text-rose-400 rounded hover:bg-rose-500/10"
                          title="Delete Source"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Live Event Stream */}
      {activeTab === "feed" && (
        <div className="rounded-xl border border-border bg-card p-6 space-y-4 shadow-sm">
          {/* Filters Bar */}
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-primary" />
              <span className="font-bold text-sm text-foreground">Filter Live Event Stream</span>
            </div>

            <div className="flex items-center gap-3">
              {/* Event Type Filter */}
              <select
                value={selectedEventType}
                onChange={(e) => setSelectedEventType(e.target.value)}
                className="rounded-md border border-input bg-background px-3 py-1.5 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              >
                <option value="ALL">All Event Types</option>
                <option value="METRIC">Metrics</option>
                <option value="TRACE">Traces</option>
                <option value="LOG">Logs</option>
                <option value="SYNTHETIC">Synthetics</option>
              </select>

              {/* Source Filter */}
              <select
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
                className="rounded-md border border-input bg-background px-3 py-1.5 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              >
                <option value="ALL">All Telemetry Sources</option>
                {sources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.source_type})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {events.length === 0 ? (
            <div className="text-center p-8 rounded-xl border border-dashed border-border space-y-3">
              <Radio className="h-10 w-10 text-muted-foreground/40 mx-auto" />
              <div className="font-semibold text-foreground text-sm">No Events in Telemetry Stream</div>
              <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                Use the "Test Ingestion Payload" button to send sample metrics and traces through the validation pipeline.
              </p>
              <button
                onClick={() => setShowIngestTestModal(true)}
                className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90"
              >
                <Zap className="h-4 w-4" /> Send Test Payload
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-accent/30 text-muted-foreground uppercase text-[10px] font-semibold">
                  <tr>
                    <th className="p-3">Timestamp</th>
                    <th className="p-3">Type</th>
                    <th className="p-3">Metric / Operation</th>
                    <th className="p-3">Latency / Value</th>
                    <th className="p-3">Status Code</th>
                    <th className="p-3">Trace ID</th>
                    <th className="p-3 text-right">Inspect</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60 font-mono">
                  {events.map((ev) => (
                    <tr key={ev.id} className="hover:bg-accent/20 transition">
                      <td className="p-3 text-muted-foreground">
                        {new Date(ev.timestamp).toLocaleTimeString()}
                      </td>
                      <td className="p-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            ev.event_type === "METRIC"
                              ? "bg-sky-500/10 text-sky-400 border border-sky-500/20"
                              : ev.event_type === "TRACE"
                              ? "bg-indigo-500/10 text-indigo-400 border border-indigo-500/20"
                              : "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                          }`}
                        >
                          {ev.event_type}
                        </span>
                      </td>
                      <td className="p-3 text-foreground font-semibold">
                        {ev.metric_name || "HTTP Request"}
                      </td>
                      <td className="p-3 text-emerald-400 font-semibold">
                        {ev.latency_ms !== null ? `${ev.latency_ms}ms` : ev.metric_value ?? "-"}
                      </td>
                      <td className="p-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            (ev.status_code || 200) < 400
                              ? "text-emerald-400"
                              : "text-rose-400"
                          }`}
                        >
                          {ev.status_code || 200}
                        </span>
                      </td>
                      <td className="p-3 text-muted-foreground truncate max-w-[120px]">
                        {ev.trace_id || "-"}
                      </td>
                      <td className="p-3 text-right">
                        <button
                          onClick={() => setInspectEvent(ev)}
                          className="px-2.5 py-1 rounded bg-primary/10 text-primary font-semibold text-[11px] hover:bg-primary/20 transition"
                        >
                          Payload
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab 3: Validation & Dead Letter Queue */}
      {activeTab === "dlq" && (
        <div className="space-y-6">
          {/* Rules Breakdown Grid */}
          <div className="rounded-xl border border-border bg-card p-6 space-y-4 shadow-sm">
            <h3 className="font-bold text-foreground text-base">BFIE Validation Rules & Rejection Breakdown</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs">
              <div className="p-3.5 rounded-lg border border-border bg-background space-y-1">
                <div className="font-semibold text-rose-400 uppercase text-[10px]">MISSING_SERVICE_ID</div>
                <div className="text-xl font-extrabold text-foreground">
                  {stats?.rejection_breakdown["MISSING_SERVICE_ID"] || 0}
                </div>
                <div className="text-[10px] text-muted-foreground">Missing service reference</div>
              </div>

              <div className="p-3.5 rounded-lg border border-border bg-background space-y-1">
                <div className="font-semibold text-rose-400 uppercase text-[10px]">INVALID_TIMESTAMP</div>
                <div className="text-xl font-extrabold text-foreground">
                  {stats?.rejection_breakdown["INVALID_TIMESTAMP"] || 0}
                </div>
                <div className="text-[10px] text-muted-foreground">Future &gt;30s or &gt;1h old</div>
              </div>

              <div className="p-3.5 rounded-lg border border-border bg-background space-y-1">
                <div className="font-semibold text-rose-400 uppercase text-[10px]">NEGATIVE_LATENCY</div>
                <div className="text-xl font-extrabold text-foreground">
                  {stats?.rejection_breakdown["NEGATIVE_LATENCY"] || 0}
                </div>
                <div className="text-[10px] text-muted-foreground">Negative metrics/latency</div>
              </div>

              <div className="p-3.5 rounded-lg border border-border bg-background space-y-1">
                <div className="font-semibold text-rose-400 uppercase text-[10px]">DUPLICATE_EVENT</div>
                <div className="text-xl font-extrabold text-foreground">
                  {stats?.rejection_breakdown["DUPLICATE_EVENT"] || 0}
                </div>
                <div className="text-[10px] text-muted-foreground">Identical event signature</div>
              </div>
            </div>
          </div>

          {/* DLQ Inspector Table */}
          <div className="rounded-xl border border-border bg-card p-6 space-y-4 shadow-sm">
            <h3 className="font-bold text-foreground text-base">Dead Letter Queue (DLQ) Inspector</h3>

            {dlqEvents.length === 0 ? (
              <div className="text-center p-8 rounded-xl border border-dashed border-border space-y-2">
                <ShieldCheck className="h-10 w-10 text-emerald-400/60 mx-auto" />
                <div className="font-semibold text-foreground text-sm">Dead Letter Queue Empty</div>
                <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                  No invalid telemetry frames rejected. All ingested payloads passed hygiene validation rules.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-accent/30 text-muted-foreground uppercase text-[10px] font-semibold">
                    <tr>
                      <th className="p-3">Rejected At</th>
                      <th className="p-3">Validation Rule Code</th>
                      <th className="p-3">Rejection Reason</th>
                      <th className="p-3 text-right">Inspect Raw Payload</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {dlqEvents.map((dlq) => (
                      <tr key={dlq.id} className="hover:bg-accent/20 transition">
                        <td className="p-3 font-mono text-muted-foreground">
                          {new Date(dlq.created_at).toLocaleTimeString()}
                        </td>
                        <td className="p-3 font-mono">
                          <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-500/10 text-rose-400 border border-rose-500/20">
                            {dlq.validation_rule_code}
                          </span>
                        </td>
                        <td className="p-3 text-foreground font-medium max-w-md truncate">
                          {dlq.rejection_reason}
                        </td>
                        <td className="p-3 text-right">
                          <button
                            onClick={() => setInspectEvent(dlq)}
                            className="px-2.5 py-1 rounded bg-rose-500/10 text-rose-400 font-semibold text-[11px] hover:bg-rose-500/20 transition"
                          >
                            Inspect Raw Payload
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Modal: Create Telemetry Source */}
      {showCreateSourceModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-foreground">Create Telemetry Source</h3>
            <form onSubmit={handleCreateSource} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Source Name
                </label>
                <input
                  type="text"
                  required
                  value={newSourceName}
                  onChange={(e) => setNewSourceName(e.target.value)}
                  placeholder="Production OTLP Collector"
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Source Type
                </label>
                <select
                  value={newSourceType}
                  onChange={(e) => setNewSourceType(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  <option value="CUSTOM_WEBHOOK">Custom HTTP Webhook</option>
                  <option value="OTLP">OpenTelemetry (OTLP gRPC/HTTP)</option>
                  <option value="PROMETHEUS">Prometheus Metrics Scraper</option>
                  <option value="CLOUDWATCH">AWS CloudWatch Logs/Metrics</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateSourceModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
                >
                  Create Source
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal: Test Ingestion Payload */}
      {showIngestTestModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-foreground">Test Telemetry Ingestion Payload</h3>
            <form onSubmit={handleTestIngest} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Target Telemetry Source
                </label>
                <select
                  value={testSourceId}
                  onChange={(e) => setTestSourceId(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  {sources.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.source_type})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Target Service
                </label>
                <select
                  value={testServiceId}
                  onChange={(e) => setTestServiceId(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  {services.map((svc) => (
                    <option key={svc.id} value={svc.id}>
                      {svc.name} ({svc.service_type})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Event Type
                </label>
                <select
                  value={testEventType}
                  onChange={(e) => setTestEventType(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  <option value="METRIC">Metric</option>
                  <option value="TRACE">Trace</option>
                  <option value="LOG">Log</option>
                  <option value="SYNTHETIC">Synthetic</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Latency (ms)
                </label>
                <input
                  type="number"
                  value={testLatency}
                  onChange={(e) => setTestLatency(parseInt(e.target.value) || 0)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
                <p className="text-[10px] text-muted-foreground pt-1">
                  Tip: Enter a negative latency (e.g. -50) to test DLQ rejection rule.
                </p>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowIngestTestModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
                >
                  Ingest Payload
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal: Payload Inspector */}
      {inspectEvent && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-lg space-y-4 shadow-xl">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <h3 className="text-lg font-bold text-foreground">Payload Inspector</h3>
              <button onClick={() => setInspectEvent(null)} className="text-muted-foreground hover:text-foreground">
                ✕
              </button>
            </div>

            <div className="p-4 rounded-lg bg-background border border-border overflow-auto max-h-96 text-xs font-mono">
              <pre>{JSON.stringify(inspectEvent, null, 2)}</pre>
            </div>

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setInspectEvent(null)}
                className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
