import type { BaseEntity } from "./common";

/**
 * Pre-F5.4 baseline stub — retained for compatibility.
 */
export interface ReasoningResult extends BaseEntity {
  confidenceScore?: number;
}

// ---------------------------------------------------------------------------
// F5.4 — AI Root Cause Analysis & Autonomous Reasoning Engine DTOs
// ---------------------------------------------------------------------------

export type HypothesisCategory = "root_cause" | "contributing_factor" | "disproven";
export type HypothesisStatus = "CONFIRMED" | "INVESTIGATING" | "REJECTED";

export interface HypothesisNode {
  id: string;
  title: string;
  category: HypothesisCategory;
  confidenceScore: number; // 0–100
  summary: string;
  evidenceCount: number;
  status: HypothesisStatus;
}

export interface EvidenceLogItem {
  id: string;
  timestamp: string;
  service: string;
  logLevel: "ERROR" | "WARN" | "INFO";
  message: string;
  relevanceScore: number; // 0–100
}

export interface TraceSpanEvidence {
  id: string;
  timestamp: string;
  service: string;
  spanName: string;
  durationMs: number;
  p99BaselineMs: number;
  hasError: boolean;
}

export interface MetricAnomalyEvidence {
  id: string;
  timestamp: string;
  service: string;
  metricName: string;
  expectedValue: string;
  actualValue: string;
  deviationFactor: string; // e.g. "3.4x"
}

export type AgentToolAction =
  | "InspectTelemetryLogs"
  | "AnalyzeSpanLatency"
  | "QueryTopologyGraph"
  | "EvaluateHypothesis";

export interface ReasoningAgentStep {
  stepIndex: number;
  timestamp: string;
  agentName: string;
  actionType: string;
  toolAction: AgentToolAction;
  reasoningSummary: string;
  evidenceExamined: string[];
  hypothesisEvaluated: string;
  finding: string;
  confidenceDelta: string; // e.g. "+14%"
  recommendedAction: string;
}

export interface RcaDiagnosticSession extends BaseEntity {
  id: string;
  incidentId: string;
  serviceName: string;
  overallConfidenceScore: number;
  primaryRootCauseTitle: string;
  hypotheses: HypothesisNode[];
  evidenceLogs: EvidenceLogItem[];
  traceEvidence: TraceSpanEvidence[];
  metricAnomalies: MetricAnomalyEvidence[];
  reasoningSteps: ReasoningAgentStep[];
  recommendedRemediation: string;
  status: "ANALYSIS_COMPLETE" | "REASONING_IN_PROGRESS";
}
