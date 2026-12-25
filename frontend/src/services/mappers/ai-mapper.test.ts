import { mapBackendReasoningToFrontend, type BackendReasoningResultDTO } from "./ai-mapper";

function runTests() {
  console.log("Running ai-mapper evidence grounding tests...");

  // Test 1: Real backend telemetry evidence logs and traces are correctly mapped
  const mockPayload: BackendReasoningResultDTO = {
    session_id: "rca-session-9041",
    incident_id: "INC-9041",
    confidence_score: 92.5,
    primary_root_cause: {
      title: "Root Cause Analysis: CAPACITY_SATURATION in payment-gateway",
      description: "Service payment-gateway experienced CRITICAL degradation",
      fault_category: "CAPACITY_SATURATION",
      confidence_score: 0.925,
    },
    hypotheses: [
      {
        id: "hyp-01",
        title: "Root Cause Analysis: CAPACITY_SATURATION in payment-gateway",
        description: "Connection pool exhaustion",
        confidence_score: 0.925,
        status: "CONFIRMED",
      },
    ],
    telemetry_evidence: {
      logs_examined: 1,
      spans_examined: 1,
      metrics_examined: 1,
      logs: [
        {
          log_id: "log-abc123",
          timestamp: "2026-08-18T14:32:00.000Z",
          service_name: "payment-gateway",
          severity_level: "ERROR",
          message: "ConnectionTimeoutException: PostgreSQL connection pool exhaustion [tx_id: tx-a13867ea30]",
          error_code: "ConnectionTimeoutException",
          stack_trace_snippet: "ConnectionTimeoutException: PostgreSQL connection pool exhaustion",
        },
      ],
      traces: [
        {
          trace_id: "tr-test-01",
          span_id: "sp-test-01",
          service_name: "payment-gateway",
          operation_name: "POST /api/v1/checkout",
          duration_ms: 2580.0,
          status_code: 500,
          timestamp: "2026-08-18T14:32:00.000Z",
        },
      ],
    },
    explainable_summary: "Deterministic fault correlation confirmed CAPACITY_SATURATION.",
  };

  const result = mapBackendReasoningToFrontend(mockPayload, "INC-9041");

  if (result.evidenceLogs.length !== 1) {
    throw new Error(`Expected 1 evidence log, got ${result.evidenceLogs.length}`);
  }
  if (result.evidenceLogs[0].message !== "ConnectionTimeoutException: PostgreSQL connection pool exhaustion [tx_id: tx-a13867ea30]") {
    throw new Error(`Unexpected log message: ${result.evidenceLogs[0].message}`);
  }
  if (result.traceEvidence.length !== 1) {
    throw new Error(`Expected 1 trace span, got ${result.traceEvidence.length}`);
  }
  if (result.traceEvidence[0].id !== "sp-test-01") {
    throw new Error(`Unexpected span ID: ${result.traceEvidence[0].id}`);
  }
  if (result.traceEvidence[0].durationMs !== 2580.0) {
    throw new Error(`Unexpected duration: ${result.traceEvidence[0].durationMs}`);
  }

  // Test 2: Empty evidence payload returns empty evidence arrays and honest fallback title
  const emptyPayload: BackendReasoningResultDTO = {
    session_id: "rca-session-empty",
    incident_id: "INC-9999",
    confidence_score: 0.0,
    primary_root_cause: {
      title: "Root Cause Analysis: Telemetry Evidence Unavailable",
      description: "No telemetry evidence recorded for this organization and service.",
      fault_category: "UNKNOWN",
      confidence_score: 0.0,
    },
    telemetry_evidence: {
      logs_examined: 0,
      spans_examined: 0,
      metrics_examined: 0,
      logs: [],
      traces: [],
    },
    explainable_summary: "Telemetry evidence unavailable for active organization.",
  };

  const emptyResult = mapBackendReasoningToFrontend(emptyPayload, "INC-9999");

  if (emptyResult.evidenceLogs.length !== 0) {
    throw new Error(`Expected 0 evidence logs, got ${emptyResult.evidenceLogs.length}`);
  }
  if (emptyResult.traceEvidence.length !== 0) {
    throw new Error(`Expected 0 trace evidence, got ${emptyResult.traceEvidence.length}`);
  }
  if (emptyResult.primaryRootCauseTitle !== "Root Cause Analysis: Telemetry Evidence Unavailable") {
    throw new Error(`Unexpected fallback title: ${emptyResult.primaryRootCauseTitle}`);
  }

  console.log("All ai-mapper evidence grounding tests passed successfully!");
}

runTests();
