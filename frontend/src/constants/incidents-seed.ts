import type { DetailedIncident } from "@/types/incident";

/**
 * Deterministic In-Memory Seed Dataset for Sprint F5.2 (Incident Command Center)
 * 
 * Note: Sourced strictly in-memory for presentation and demo purposes.
 * Does not invoke backend APIs or fake network endpoints.
 */

export const INITIAL_DETAILED_INCIDENTS_SEED: DetailedIncident[] = [
  {
    id: "INC-9041",
    title: "Redis Cluster Latency Spike & Cascading Connection Pool Exhaustion",
    service: "payment-gateway",
    environment: "production",
    severity: "CRITICAL",
    status: "REMEDIATING",
    impactedSla: "P99 Latency < 250ms (Actual: 890ms)",
    blastRadiusScore: 84,
    rootCauseSummary:
      "Root cause identified as unclosed connection sockets in checkout worker v2.1.4, causing Redis connection starvation under 14.8k req/s load.",
    logSnippet: `[ERROR] 2026-08-08T20:41:02.124Z redis.pool [conn_err]: TimeoutAcquiringConnection: Connection pool exhausted (max_connections=256, active=256, waiting=142)
[WARN] 2026-08-08T20:41:03.011Z payment.checkout: Fallback circuit breaker tripped for tenant org_enterprise_rootguard`,
    remediationStatus: "Autonomous Connection Pool Scaling Action Triggered (256 -> 512 connections)",
    timestamp: "3m ago",
    acknowledgedBy: "Pradyumna Admin",
    events: [
      {
        id: "evt-1",
        timestamp: "3m ago",
        type: "ALERT",
        message: "High P99 latency threshold breached on payment-gateway (> 800ms)",
        actor: "Monitoring Engine",
      },
      {
        id: "evt-2",
        timestamp: "2m ago",
        type: "AI_DIAGNOSIS",
        message: "AI Root Cause Engine matched pattern: Redis Connection Pool Exhaustion (96.4% confidence)",
        actor: "RootGuard AI",
      },
      {
        id: "evt-3",
        timestamp: "1m ago",
        type: "ACTION_TRIGGERED",
        message: "Autonomous Remediation Policy #42 applied: Connection pool target scaled to 512",
        actor: "Remediation Planner",
      },
    ],
  },
  {
    id: "INC-8812",
    title: "JWT Token Validation Cache Miss Rate Anomaly",
    service: "auth-service",
    environment: "production",
    severity: "HIGH",
    status: "INVESTIGATING",
    impactedSla: "Error Rate < 0.5% (Actual: 2.1%)",
    blastRadiusScore: 62,
    rootCauseSummary:
      "Increased latency on user profile resolution due to Memcached cache key eviction during tenant token refresh burst.",
    logSnippet: `[WARN] 2026-08-08T20:32:15.801Z auth.jwt: KeyEvictionWarning: Memcached cache memory pressure >= 92%. Evicting active tenant sessions.
[ERROR] 2026-08-08T20:32:18.410Z auth.profile: Database fallback query timeout (elapsed: 1420ms)`,
    remediationStatus: "Investigating Root Cause & Evaluating Memcached Memory Scaling",
    timestamp: "12m ago",
    events: [
      {
        id: "evt-4",
        timestamp: "12m ago",
        type: "ALERT",
        message: "Authentication latency spike detected (HTTP 504 gateway timeouts: 2.1%)",
        actor: "Monitoring Engine",
      },
      {
        id: "evt-5",
        timestamp: "8m ago",
        type: "AI_DIAGNOSIS",
        message: "AI Diagnosis: Memcached LRU cache eviction causing upstream DB read pressure",
        actor: "RootGuard AI",
      },
    ],
  },
  {
    id: "INC-7430",
    title: "Database Deadlock in Inventory Lock Handler",
    service: "inventory-api",
    environment: "staging",
    severity: "MEDIUM",
    status: "IDENTIFIED",
    impactedSla: "Transaction Duration < 1.0s (Actual: 3.4s)",
    blastRadiusScore: 35,
    rootCauseSummary:
      "Concurrent transaction updates on SKU inventory items resulting in Postgres row lock contention.",
    logSnippet: `[ERROR] 2026-08-08T20:18:44.209Z db.postgres: ERROR: deadlock detected (Process 4812 waits for ShareLock on transaction 891241)
[INFO] 2026-08-08T20:18:45.002Z inventory.lock: Retrying transaction (attempt 2 of 3)`,
    remediationStatus: "Root Cause Identified: SKU Row Lock Reordering Recommended",
    timestamp: "28m ago",
    events: [
      {
        id: "evt-6",
        timestamp: "28m ago",
        type: "ALERT",
        message: "Database transaction deadlock alert on inventory-api (Staging)",
        actor: "Monitoring Engine",
      },
    ],
  },
  {
    id: "INC-6104",
    title: "Notification Queue Backlog Accumulation",
    service: "notification-worker",
    environment: "production",
    severity: "LOW",
    status: "RESOLVED",
    impactedSla: "Queue Delivery Delay < 5.0s (Actual: 0.8s)",
    blastRadiusScore: 12,
    rootCauseSummary:
      "Transient SMTP Gateway throttling during scheduled digest dispatch resolved automatically via worker concurrency boost.",
    logSnippet: `[INFO] 2026-08-08T19:45:00.000Z worker.smtp: Worker concurrency scaled from 4 to 12
[INFO] 2026-08-08T19:46:12.110Z worker.queue: Backlog fully drained. Zero pending messages.`,
    remediationStatus: "Resolved - Worker Concurrency Auto-Scaled",
    timestamp: "1h ago",
    acknowledgedBy: "Pradyumna Admin",
    events: [
      {
        id: "evt-7",
        timestamp: "1h ago",
        type: "ALERT",
        message: "Queue backlog threshold warning on notification-worker",
        actor: "Monitoring Engine",
      },
      {
        id: "evt-8",
        timestamp: "58m ago",
        type: "RESOLVED",
        message: "Queue backlog cleared automatically. Incident marked RESOLVED.",
        actor: "Remediation Engine",
      },
    ],
  },
];
