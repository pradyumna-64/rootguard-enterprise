"use client";

import React from "react";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import { useTopologyStore } from "@/stores/topology-store"; // F5.3 READ-ONLY
import type { EvidenceLogItem, TraceSpanEvidence, MetricAnomalyEvidence } from "@/types/ai";
import type { DetailedTopologyNode } from "@/types/topology";

// ---------------------------------------------------------------------------
// F5.3 Topology Context — read-only helpers
// ---------------------------------------------------------------------------

function topologyStatusColor(status: DetailedTopologyNode["status"]): string {
  switch (status) {
    case "CRITICAL":
      return "text-red-400 border-red-500/40 bg-red-500/8";
    case "DEGRADED":
      return "text-amber-400 border-amber-500/40 bg-amber-500/8";
    default:
      return "text-emerald-400 border-emerald-500/40 bg-emerald-500/8";
  }
}

/**
 * Small topology context chip rendered next to service names.
 * Consumes useTopologyStore read-only — no mutations, no selectNode called.
 */
function TopologyServiceChip({ node }: { node: DetailedTopologyNode }) {
  return (
    <span
      title={`Topology: ${node.status} · ${node.errorRate}% err · ${node.p99LatencyMs} ms p99`}
      className={`inline-flex items-center gap-1 text-[9px] font-mono font-bold px-1.5 py-0.5 rounded border ml-1.5 ${topologyStatusColor(node.status)}`}
    >
      <span className="w-1 h-1 rounded-full bg-current opacity-70 shrink-0" />
      {node.status}
    </span>
  );
}

/**
 * Affected service topology context panel — shown at top of evidence panel.
 * Reads all services referenced in the active session, looks them up in the
 * F5.3 topology store (read-only), and renders their live health context.
 */
function TopologyContextBanner({
  affectedServices,
  topologyNodes,
}: {
  affectedServices: string[];
  topologyNodes: DetailedTopologyNode[];
}) {
  const matchedNodes = affectedServices
    .map((svc) => topologyNodes.find((n) => n.id === svc || n.name === svc))
    .filter((n): n is DetailedTopologyNode => n !== undefined);

  if (matchedNodes.length === 0) return null;

  return (
    <div
      role="region"
      aria-label="Affected services topology context from F5.3 Service Topology"
      className="mb-4 p-3 rounded-lg border border-purple-500/20 bg-purple-500/5"
    >
      <div className="flex items-center gap-2 mb-2">
        <span className="w-1.5 h-1.5 rounded-full bg-purple-400 shrink-0" />
        <span className="text-[10px] font-mono font-bold text-purple-400 uppercase tracking-widest">
          Topology Service Context
        </span>
        <span className="text-[10px] font-mono text-zinc-600">
          · from F5.3 Service Topology Store (read-only)
        </span>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
        {matchedNodes.map((node) => (
          <div
            key={node.id}
            className={`flex flex-col gap-0.5 px-2.5 py-2 rounded-lg border text-[10px] font-mono ${topologyStatusColor(node.status)}`}
          >
            <div className="flex items-center justify-between gap-1">
              <span className="font-bold text-zinc-200 truncate">{node.name}</span>
              <span className={`text-[9px] font-black uppercase tracking-wide ${topologyStatusColor(node.status)}`}>
                {node.status}
              </span>
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-zinc-500 mt-0.5">
              <span>
                err:{" "}
                <span className={node.errorRate != null && node.errorRate > 2 ? "text-red-400 font-bold" : "text-zinc-400"}>
                  {node.errorRate != null ? `${node.errorRate}%` : "N/A"}
                </span>
              </span>
              <span>
                p99:{" "}
                <span
                  className={
                    node.p99LatencyMs != null && node.slaLatencyTargetMs != null && node.p99LatencyMs > node.slaLatencyTargetMs
                      ? "text-amber-400 font-bold"
                      : "text-zinc-400"
                  }
                >
                  {node.p99LatencyMs != null ? `${node.p99LatencyMs} ms` : "N/A"}
                </span>
              </span>
              <span>
                sla:{" "}
                <span className="text-zinc-400">
                  {node.slaLatencyTargetMs != null ? `${node.slaLatencyTargetMs} ms` : "N/A"}
                </span>
              </span>
              <span>
                rps: <span className="text-zinc-400">{node.rps != null ? node.rps.toLocaleString() : "N/A"}</span>
              </span>
            </div>
            <span className="text-zinc-600 capitalize">{node.type} · {node.environment}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Evidence row renderers
// ---------------------------------------------------------------------------

const TABS = [
  { id: "logs" as const, label: "Error Logs" },
  { id: "traces" as const, label: "Trace Spans" },
  { id: "metrics" as const, label: "Metric Anomalies" },
];

function LogRow({
  item,
  topologyNodes,
}: {
  item: EvidenceLogItem;
  topologyNodes: DetailedTopologyNode[];
}) {
  const levelColors: Record<string, string> = {
    ERROR: "text-red-400 bg-red-500/10 border-red-500/30",
    WARN: "text-amber-400 bg-amber-500/10 border-amber-500/30",
    INFO: "text-sky-400 bg-sky-500/10 border-sky-500/30",
  };
  const topoNode = topologyNodes.find(
    (n) => n.id === item.service || n.name === item.service
  );
  return (
    <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 py-3 border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-800/20 transition-colors px-2 rounded-lg">
      <div className="col-span-2 flex flex-wrap items-center gap-2 mb-0.5">
        <span
          className={`text-[10px] font-mono font-bold px-1.5 py-0.5 rounded border ${
            levelColors[item.logLevel] ?? "text-zinc-400"
          }`}
        >
          {item.logLevel}
        </span>
        <span className="text-[10px] font-mono text-cyan-400 font-semibold inline-flex items-center">
          {item.service}
          {topoNode && <TopologyServiceChip node={topoNode} />}
        </span>
        <span className="text-[10px] font-mono text-zinc-600">
          {item.timestamp.replace("T", " ").replace("Z", " UTC")}
        </span>
        <span className="ml-auto text-[10px] font-mono font-bold text-cyan-400">
          {item.relevanceScore}% relevant
        </span>
      </div>
      <span className="text-[11px] font-mono text-zinc-300 leading-relaxed col-span-2 pl-1">
        {item.message}
      </span>
      <div className="col-span-2 h-0.5 rounded-full bg-zinc-800 overflow-hidden mt-1">
        <div
          className="h-full bg-cyan-500/60 rounded-full"
          style={{ width: `${item.relevanceScore}%` }}
        />
      </div>
    </div>
  );
}

function TraceRow({
  item,
  topologyNodes,
}: {
  item: TraceSpanEvidence;
  topologyNodes: DetailedTopologyNode[];
}) {
  const deviation = ((item.durationMs - item.p99BaselineMs) / item.p99BaselineMs) * 100;
  const isSevere = deviation > 300;
  const topoNode = topologyNodes.find(
    (n) => n.id === item.service || n.name === item.service
  );
  return (
    <div className="py-3 border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-800/20 transition-colors px-2 rounded-lg">
      <div className="flex flex-wrap items-center gap-2 mb-1">
        <span className="text-[10px] font-mono text-cyan-400 font-semibold inline-flex items-center">
          {item.service}
          {topoNode && <TopologyServiceChip node={topoNode} />}
        </span>
        <span className="text-[10px] font-mono text-zinc-600">
          {item.timestamp.replace("T", " ").replace("Z", " UTC")}
        </span>
        {item.hasError && (
          <span className="text-[10px] font-mono font-bold text-red-400 bg-red-500/10 border border-red-500/30 px-1.5 py-0.5 rounded">
            ERROR
          </span>
        )}
      </div>
      <div className="text-[11px] font-mono font-bold text-zinc-200 mb-2">
        {item.spanName}
      </div>
      <div className="flex flex-wrap gap-4 text-[10px] font-mono">
        <span>
          Duration:{" "}
          <span
            className={
              isSevere ? "text-red-400 font-bold" : "text-amber-400 font-bold"
            }
          >
            {item.durationMs.toLocaleString()} ms
          </span>
        </span>
        <span>
          P99 Baseline: <span className="text-zinc-400">{item.p99BaselineMs} ms</span>
        </span>
        <span>
          Deviation:{" "}
          <span
            className={
              isSevere ? "text-red-400 font-bold" : "text-amber-400 font-bold"
            }
          >
            +{Math.round(deviation)}%
          </span>
        </span>
      </div>
    </div>
  );
}

function MetricRow({
  item,
  topologyNodes,
}: {
  item: MetricAnomalyEvidence;
  topologyNodes: DetailedTopologyNode[];
}) {
  const topoNode = topologyNodes.find(
    (n) => n.id === item.service || n.name === item.service
  );
  return (
    <div className="py-3 border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-800/20 transition-colors px-2 rounded-lg">
      <div className="flex flex-wrap items-center gap-2 mb-1">
        <span className="text-[10px] font-mono text-cyan-400 font-semibold inline-flex items-center">
          {item.service}
          {topoNode && <TopologyServiceChip node={topoNode} />}
        </span>
        <span className="text-[10px] font-mono text-zinc-600">
          {item.timestamp.replace("T", " ").replace("Z", " UTC")}
        </span>
      </div>
      <div className="text-[11px] font-mono font-bold text-zinc-200 mb-2">
        {item.metricName}
      </div>
      <div className="flex flex-wrap gap-4 text-[10px] font-mono">
        <span>
          Expected:{" "}
          <span className="text-emerald-400 font-bold">{item.expectedValue}</span>
        </span>
        <span>
          Actual: <span className="text-red-400 font-bold">{item.actualValue}</span>
        </span>
        <span className="ml-auto">
          Deviation:{" "}
          <span className="text-red-400 font-black">{item.deviationFactor}</span>
        </span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

/**
 * EvidenceCorrelationPanel — Sprint F5.4
 *
 * Three-tab panel: Logs, Traces, Metrics.
 *
 * F5.3 Topology Store integration (READ-ONLY):
 *   - useTopologyStore().nodes consumed to look up topology health context
 *     for each service referenced in the RCA evidence.
 *   - Displays a "Topology Service Context" banner (status, errorRate,
 *     p99LatencyMs, rps) sourced directly from the F5.3 store.
 *   - Topology status chips appear inline on every evidence row's service name.
 *   - No topology store mutations. No selectNode, closeDrawer, or any write
 *     action is called. topology-store.ts is not modified.
 *
 * F5.2 Incident Store: not used here (consumed in AIReasoningHeader only).
 */
export function EvidenceCorrelationPanel() {
  // F5.4 store
  const { sessions, activeSessionId, activeEvidenceTab, setEvidenceTab } =
    useAiReasoningStore();

  // F5.3 topology store — READ-ONLY (only `nodes` is destructured)
  const { nodes: topologyNodes } = useTopologyStore();

  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;

  if (!activeSession) return null;

  // Collect all unique service names referenced in the active session's evidence
  const affectedServices = Array.from(
    new Set([
      ...activeSession.evidenceLogs.map((l) => l.service),
      ...activeSession.traceEvidence.map((t) => t.service),
      ...activeSession.metricAnomalies.map((m) => m.service),
    ])
  );

  return (
    <div
      role="region"
      aria-label="Evidence Correlation Panel"
      className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md shadow-xl flex flex-col"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-zinc-800/60 mb-4">
        <h3 className="text-sm font-bold font-mono text-zinc-100 tracking-tight">
          Evidence Correlation
        </h3>
        <span className="text-[10px] font-mono text-zinc-600">
          Deterministic seed · topology context from F5.3
        </span>
      </div>

      {/* F5.3 Topology Context Banner — read-only */}
      <TopologyContextBanner
        affectedServices={affectedServices}
        topologyNodes={topologyNodes}
      />

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Evidence tabs"
        className="flex items-center gap-1 mb-4 p-1 rounded-lg bg-zinc-950/60 border border-zinc-800/40"
      >
        {TABS.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            id={`evidence-tab-${tab.id}`}
            aria-selected={activeEvidenceTab === tab.id}
            aria-controls={`evidence-panel-${tab.id}`}
            tabIndex={activeEvidenceTab === tab.id ? 0 : -1}
            onClick={() => setEvidenceTab(tab.id)}
            onKeyDown={(e) => {
              const tabs = TABS.map((t) => t.id);
              const idx = tabs.indexOf(tab.id);
              if (e.key === "ArrowRight") {
                e.preventDefault();
                setEvidenceTab(tabs[(idx + 1) % tabs.length]);
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                setEvidenceTab(tabs[(idx - 1 + tabs.length) % tabs.length]);
              }
            }}
            className={`flex-1 text-[11px] font-mono font-bold py-1.5 px-2 rounded-md transition-all duration-150 outline-none
              focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-900
              ${
                activeEvidenceTab === tab.id
                  ? "bg-cyan-500/15 text-cyan-400 border border-cyan-500/30"
                  : "text-zinc-500 hover:text-zinc-300 hover:bg-zinc-800/40"
              }`}
          >
            {tab.label}
            <span className="ml-1.5 text-[10px] opacity-60">
              {tab.id === "logs"
                ? `(${activeSession.evidenceLogs.length})`
                : tab.id === "traces"
                ? `(${activeSession.traceEvidence.length})`
                : `(${activeSession.metricAnomalies.length})`}
            </span>
          </button>
        ))}
      </div>

      {/* Tab Panels */}
      <div className="overflow-y-auto max-h-[440px] pr-1">
        {activeEvidenceTab === "logs" && (
          <div
            role="tabpanel"
            id="evidence-panel-logs"
            aria-labelledby="evidence-tab-logs"
          >
            {activeSession.evidenceLogs.length === 0 ? (
              <p className="text-xs font-mono text-zinc-600 italic py-4">
                No log evidence captured.
              </p>
            ) : (
              activeSession.evidenceLogs.map((log) => (
                <LogRow key={log.id} item={log} topologyNodes={topologyNodes} />
              ))
            )}
          </div>
        )}

        {activeEvidenceTab === "traces" && (
          <div
            role="tabpanel"
            id="evidence-panel-traces"
            aria-labelledby="evidence-tab-traces"
          >
            {activeSession.traceEvidence.length === 0 ? (
              <p className="text-xs font-mono text-zinc-600 italic py-4">
                No trace evidence captured.
              </p>
            ) : (
              activeSession.traceEvidence.map((trace) => (
                <TraceRow
                  key={trace.id}
                  item={trace}
                  topologyNodes={topologyNodes}
                />
              ))
            )}
          </div>
        )}

        {activeEvidenceTab === "metrics" && (
          <div
            role="tabpanel"
            id="evidence-panel-metrics"
            aria-labelledby="evidence-tab-metrics"
          >
            {activeSession.metricAnomalies.length === 0 ? (
              <p className="text-xs font-mono text-zinc-600 italic py-4">
                No metric anomalies captured.
              </p>
            ) : (
              activeSession.metricAnomalies.map((metric) => (
                <MetricRow
                  key={metric.id}
                  item={metric}
                  topologyNodes={topologyNodes}
                />
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
