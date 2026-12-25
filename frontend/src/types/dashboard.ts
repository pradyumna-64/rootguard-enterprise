import type { IncidentSeverity, IncidentStatus } from "./incident";

export type { IncidentSeverity, IncidentStatus };

/**
 * Dashboard Types & DTO Contracts - Sprint F5.1
 */

export type MetricTrend = "up" | "down" | "neutral";
export type HealthStatusLevel = "HEALTHY" | "DEGRADED" | "CRITICAL";
export type DashboardEnvironmentFilter = "all" | "production" | "staging";

export interface MetricCardData {
  id: string;
  title: string;
  value: string | number;
  subtext: string;
  change?: string;
  trend?: MetricTrend;
  statusLevel?: HealthStatusLevel;
}

export interface DashboardIncidentItem {
  id: string;
  title: string;
  service: string;
  environment: "production" | "staging";
  severity: IncidentSeverity;
  status: IncidentStatus;
  impactedSla: string;
  timestamp: string;
}

export interface ServiceHealthSummary {
  id: string;
  name: string;
  environment: "production" | "staging";
  status: HealthStatusLevel;
  latencyMs: number;
  errorRate: number;
  p99LatencyMs: number;
}
