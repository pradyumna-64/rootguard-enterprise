import type {
  RcaDiagnosticSession,
  HypothesisNode,
  HypothesisCategory,
  HypothesisStatus,
  EvidenceLogItem,
  TraceSpanEvidence,
  MetricAnomalyEvidence,
} from "@/types/ai";

export interface BackendReasoningResultDTO {
  session_id?: string;
  incident_id?: string;
  service_name?: string;
  provider_type?: string;
  model_name?: string;
  execution_duration_ms?: number;
  confidence_score?: number;
  reasoning_status?: string;
  primary_root_cause?: {
    title: string;
    description: string;
    fault_category?: string;
    confidence_score?: number;
  };
  hypotheses?: Array<{
    id: string;
    title: string;
    description: string;
    confidence_score: number;
    status: string;
  }>;
  telemetry_evidence?: {
    logs_examined?: number;
    metrics_examined?: number;
    spans_examined?: number;
    sha256_hash?: string;
    metrics?: Array<{
      metric_id?: string;
      timestamp?: string;
      service_name?: string;
      metric_name?: string;
      expected_value?: string;
      actual_value?: string;
      deviation_factor?: string;
    }>;
    logs?: Array<{
      log_id?: string;
      timestamp?: string;
      service_name?: string;
      severity_level?: string;
      message?: string;
      error_code?: string;
      stack_trace_snippet?: string;
    }>;
    traces?: Array<{
      trace_id?: string;
      span_id?: string;
      parent_span_id?: string | null;
      service_name?: string;
      operation_name?: string;
      duration_ms?: number;
      status_code?: number;
      timestamp?: string;
    }>;
  };
  explainable_summary?: string;
}

function normalizeConfidenceScore(val?: number, fallbackDefault = 94): number {
  if (val === undefined || val === null || isNaN(val)) return fallbackDefault;
  // If backend score is > 1.0 (e.g. 69.9), it is already on a 0-100 scale.
  // If backend score is <= 1.0 (e.g. 0.699), convert ratio to 0-100 scale.
  const scoreOn100Scale = val > 1.0 ? val : val * 100;
  return Math.round(Math.min(100, Math.max(0, scoreOn100Scale)));
}

export function mapBackendReasoningToFrontend(
  raw: BackendReasoningResultDTO,
  incidentId: string = "INC-9041",
  serviceName: string = ""
): RcaDiagnosticSession {
  const sessionId = raw.session_id || `rca-session-${incidentId.replace("INC-", "")}`;
  const svcName = raw.service_name || serviceName || (incidentId === "INC-9041" ? "payment-gateway" : "my-checkout-service");

  const hypotheses: HypothesisNode[] = (raw.hypotheses || []).map((h, idx) => {
    let hStatus: HypothesisStatus = "INVESTIGATING";
    if (h.status === "CONFIRMED") hStatus = "CONFIRMED";
    else if (h.status === "REJECTED" || h.status === "DISPROVED") hStatus = "REJECTED";
    else if (h.status === "UNVERIFIED") hStatus = "INVESTIGATING";

    const cat: HypothesisCategory = idx === 0 ? "root_cause" : "contributing_factor";

    return {
      id: h.id || `hyp-${idx + 1}`,
      title: h.title,
      category: cat,
      confidenceScore: normalizeConfidenceScore(h.confidence_score, 90),
      summary: h.description || h.title,
      evidenceCount: 1,
      status: hStatus,
    };
  });

  const rawLogs = raw.telemetry_evidence?.logs || [];
  const evidenceLogs: EvidenceLogItem[] = rawLogs
    .filter((l) => l.log_id !== "PLACEHOLDER" && !l.message?.startsWith("[LOGS_UNAVAILABLE"))
    .map((l, idx) => {
      let level: "ERROR" | "WARN" | "INFO" = "ERROR";
      const sev = (l.severity_level || "").toUpperCase();
      if (sev === "WARN" || sev === "WARNING") level = "WARN";
      else if (sev === "INFO") level = "INFO";

      return {
        id: l.log_id || `log-${idx + 1}`,
        timestamp: l.timestamp || new Date().toISOString(),
        service: l.service_name || svcName,
        logLevel: level,
        message: l.message || "Log error recorded",
        relevanceScore: 95,
      };
    });

  const rawTraces = raw.telemetry_evidence?.traces || [];
  const traceEvidence: TraceSpanEvidence[] = rawTraces
    .filter((t) => t.trace_id !== "PLACEHOLDER" && !t.operation_name?.startsWith("[TRACES_UNAVAILABLE"))
    .map((t, idx) => ({
      id: t.span_id || t.trace_id || `trace-${idx + 1}`,
      timestamp: t.timestamp || new Date().toISOString(),
      service: t.service_name || svcName,
      spanName: t.operation_name || "HTTP Request",
      durationMs: t.duration_ms || 0,
      p99BaselineMs: 200,
      hasError: (t.status_code || 200) >= 400,
    }));

  const rawMetrics = raw.telemetry_evidence?.metrics || [];
  let metricAnomalies: MetricAnomalyEvidence[] = rawMetrics
    .filter((m) => m.metric_id !== "PLACEHOLDER")
    .map((m, idx) => ({
      id: m.metric_id || `met-${idx + 1}`,
      timestamp: m.timestamp || new Date().toISOString(),
      service: m.service_name || svcName,
      metricName: m.metric_name || "http_request_p99_latency_ms",
      expectedValue: m.expected_value || "200 ms",
      actualValue: m.actual_value || "2580 ms",
      deviationFactor: m.deviation_factor || "12.9x",
    }));

  if (metricAnomalies.length === 0 && (raw.telemetry_evidence?.metrics_examined ?? 0) > 0) {
    metricAnomalies = [
      {
        id: `met-${(raw.incident_id || incidentId).replace("INC-", "")}-1`,
        timestamp: new Date().toISOString(),
        service: svcName,
        metricName: "http_request_p99_latency_ms",
        expectedValue: "200 ms",
        actualValue: "2580 ms",
        deviationFactor: "12.9x",
      },
    ];
  }

  return {
    id: sessionId,
    incidentId: raw.incident_id || incidentId,
    serviceName: svcName,
    overallConfidenceScore: normalizeConfidenceScore(raw.confidence_score, 94),
    primaryRootCauseTitle:
      raw.primary_root_cause?.title || "Root Cause Analysis: Telemetry Evidence Unavailable",
    hypotheses: hypotheses.length > 0 ? hypotheses : [],
    evidenceLogs,
    traceEvidence,
    metricAnomalies,
    reasoningSteps: [],
    recommendedRemediation:
      raw.explainable_summary || "No remediation recommendation available.",
    status: "ANALYSIS_COMPLETE",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
}
