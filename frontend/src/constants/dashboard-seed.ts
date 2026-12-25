import type {
  MetricCardData,
  DashboardIncidentItem,
  ServiceHealthSummary,
} from "@/types/dashboard";

/**
 * Deterministic In-Memory Seed Metrics for Sprint F5.1
 * 
 * Note: Sourced strictly in-memory for presentation and demo purposes.
 * Does not invoke backend APIs or fake network endpoints.
 */

export const INITIAL_METRIC_CARDS: MetricCardData[] = [
  {
    id: "active-incidents",
    title: "Active Incidents",
    value: 3,
    subtext: "1 Critical, 1 High, 1 Medium",
    change: "-2 vs yesterday",
    trend: "down",
    statusLevel: "DEGRADED",
  },
  {
    id: "system-health-score",
    title: "System Health Score",
    value: "94.2%",
    subtext: "Target SLA: >= 99.5%",
    change: "+1.4% recovery",
    trend: "up",
    statusLevel: "HEALTHY",
  },
  {
    id: "mttr",
    title: "Mean Time to Remediation",
    value: "4.2m",
    subtext: "Autonomous resolution rate 88%",
    change: "-1.1m improvement",
    trend: "up",
    statusLevel: "HEALTHY",
  },
  {
    id: "telemetry-throughput",
    title: "Telemetry Ingestion Rate",
    value: "14.8k /s",
    subtext: "Deterministic Demo Throughput",
    change: "Normal baseline",
    trend: "neutral",
    statusLevel: "HEALTHY",
  },
];

export const INITIAL_INCIDENTS_SEED: DashboardIncidentItem[] = [
  {
    id: "inc-101",
    title: "Redis Cluster Latency Spike & Cascading Connection Pool Exhaustion",
    service: "payment-gateway",
    environment: "production",
    severity: "CRITICAL",
    status: "REMEDIATING",
    impactedSla: "P99 Latency < 250ms (Actual: 890ms)",
    timestamp: "3m ago",
  },
  {
    id: "inc-102",
    title: "JWT Token Validation Cache Miss Rate Anomaly",
    service: "auth-service",
    environment: "production",
    severity: "HIGH",
    status: "INVESTIGATING",
    impactedSla: "Error Rate < 0.5% (Actual: 2.1%)",
    timestamp: "12m ago",
  },
  {
    id: "inc-103",
    title: "Database Deadlock in Inventory Lock Handler",
    service: "inventory-api",
    environment: "staging",
    severity: "MEDIUM",
    status: "IDENTIFIED",
    impactedSla: "Transaction Duration < 1.0s (Actual: 3.4s)",
    timestamp: "28m ago",
  },
];

export const INITIAL_SERVICES_SEED: ServiceHealthSummary[] = [
  {
    id: "srv-1",
    name: "payment-gateway",
    environment: "production",
    status: "CRITICAL",
    latencyMs: 420,
    errorRate: 3.8,
    p99LatencyMs: 890,
  },
  {
    id: "srv-2",
    name: "auth-service",
    environment: "production",
    status: "DEGRADED",
    latencyMs: 145,
    errorRate: 2.1,
    p99LatencyMs: 310,
  },
  {
    id: "srv-3",
    name: "inventory-api",
    environment: "staging",
    status: "DEGRADED",
    latencyMs: 98,
    errorRate: 1.2,
    p99LatencyMs: 240,
  },
  {
    id: "srv-4",
    name: "notification-worker",
    environment: "production",
    status: "HEALTHY",
    latencyMs: 24,
    errorRate: 0.02,
    p99LatencyMs: 45,
  },
  {
    id: "srv-5",
    name: "user-db-cluster",
    environment: "production",
    status: "HEALTHY",
    latencyMs: 12,
    errorRate: 0.0,
    p99LatencyMs: 28,
  },
];

export const DEMO_AI_INSIGHT = {
  id: "insight-001",
  title: "AI Root Cause Recommendation Active",
  summary:
    "Root cause identified for 'payment-gateway': Redis connection pool starvation caused by unclosed sockets in checkout worker v2.1.4.",
  suggestedAction: "Scale connection pool to 256 or trigger automated rollback to v2.1.3.",
  confidenceScore: 96.4,
  relatedIncidentId: "inc-101",
};
