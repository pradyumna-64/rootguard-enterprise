import type { RemediationPlan } from "@/types/remediation";

/**
 * Deterministic AI Remediation & Mitigation Seed Dataset — Sprint F5.5
 *
 * In-memory demo data only. Does NOT invoke real infrastructure commands,
 * cloud provider APIs, shell scripts, or live WebSocket streams.
 *
 * rcaSessionId matches src/constants/ai-reasoning-seed.ts (F5.4 read-only integration).
 * incidentId    matches src/constants/incidents-seed.ts    (F5.2 read-only integration).
 * serviceName   matches src/constants/topology-seed.ts     (F5.3 read-only integration).
 */
export const INITIAL_REMEDIATION_PLANS_SEED: RemediationPlan[] = [
  // ─────────────────────────────────────────────────────────────────────────
  // Plan 1: REM-9041 — Redis Connection Pool Recovery for payment-gateway
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rem-plan-9041",
    rcaSessionId: "rca-session-9041",
    incidentId: "INC-9041",
    serviceName: "payment-gateway",
    title: "Redis Connection Pool Drain & Image Rollback Mitigation Plan",
    overallPlanRiskScore: 18, // Low Risk
    overallRiskLevel: "LOW",
    status: "READY_FOR_APPROVAL",

    matchedPlaybook: {
      playbookId: "PB-REDIS-DRAIN-042",
      playbookName: "Redis Socket Leak Containment & Worker Rollback Playbook",
      version: "v3.1.0",
      matchConfidence: 96.4,
      matchedCategory: "Redis Connection Pool Exhaustion",
      rationale:
        "Matched with 96.4% confidence based on confirmed root cause 'Redis Connection Pool Socket Starvation' " +
        "and checkout-worker v2.1.4 socket leak indicators in telemetry logs.",
      safetyGuardrails: [
        "DO NOT terminate primary Redis node while active socket count > 100.",
        "Verify ConfigMap redis.maxConnections changes via dry-run before applying.",
        "Ensure payment-gateway circuit breaker Policy #42 is active prior to worker pod drain.",
      ],
    },

    actions: [
      {
        id: "act-9041-1",
        stepNumber: 1,
        title: "Activate Autonomous Circuit Breaker Policy #42",
        actionType: "CONTAINMENT",
        phase: "immediate",
        targetService: "payment-gateway",
        commandSnippet: "kubectl apply -f k8s/policies/circuit-breaker-policy-42.yaml",
        estimatedDurationMinutes: 1,
        riskLevel: "LOW",
        requiredApprovalRole: "AUTOMATED",
        status: "RECOMMENDED",
        description:
          "Enforce rate-limiting on payment-gateway checkout endpoints to shed load and restrict new Redis connection acquisition bursts.",
      },
      {
        id: "act-9041-2",
        stepNumber: 2,
        title: "Reconfigure Redis Max Active Connections to 512 in ConfigMap",
        actionType: "CONFIGURATION",
        phase: "immediate",
        targetService: "redis-cache",
        commandSnippet: "kubectl patch configmap redis-config -p '{\"data\":{\"maxConnections\":\"512\"}}'",
        estimatedDurationMinutes: 3,
        riskLevel: "LOW",
        requiredApprovalRole: "SRE_LEAD",
        status: "RECOMMENDED",
        description:
          "Dynamically expand Redis server connection limit from 256 to 512 to relieve socket starvation while worker rollback is staged.",
      },
      {
        id: "act-9041-3",
        stepNumber: 3,
        title: "Rollback checkout-worker deployment to stable release v2.1.3",
        actionType: "ROLLBACK",
        phase: "short_term",
        targetService: "payment-gateway",
        commandSnippet: "kubectl rollout undo deployment/checkout-worker --to-revision=42",
        estimatedDurationMinutes: 5,
        riskLevel: "MEDIUM",
        requiredApprovalRole: "INCIDENT_COMMANDER",
        status: "RECOMMENDED",
        description:
          "Revert checkout-worker deployment from v2.1.4 to v2.1.3 to eliminate the socket connection leak introduced in the latest release.",
      },
      {
        id: "act-9041-4",
        stepNumber: 4,
        title: "Execute Post-Mitigation Redis Health & Latency Validation Suite",
        actionType: "VALIDATION",
        phase: "long_term",
        targetService: "redis-cache",
        commandSnippet: "helm test redis-cache-suite --logs",
        estimatedDurationMinutes: 10,
        riskLevel: "LOW",
        requiredApprovalRole: "AUTOMATED",
        status: "RECOMMENDED",
        description:
          "Run automated synthetic health checks to confirm connection count drops below 100 and HTTP 504 error rate drops to 0%.",
      },
    ],

    rollbackStrategy: {
      rollbackTitle: "Emergency Reversion to Pre-Mitigation Baseline",
      triggerConditions: [
        "P99 latency remains > 500 ms for 3 consecutive minutes after worker rollback.",
        "Redis connected client count exceeds 480 connections after ConfigMap update.",
      ],
      executionSteps: [
        "Restore checkout-worker image tag to v2.1.4-hotfix-previous.",
        "Revert Redis ConfigMap maxConnections back to 256.",
        "Disable Circuit Breaker Policy #42 via emergency override flag.",
      ],
      estimatedRollbackMinutes: 4,
    },

    validationCriteria: [
      {
        id: "val-9041-1",
        metricOrLogQuery: "redis_connected_clients",
        targetThreshold: "< 100 clients (Normal: 62)",
        currentStatus: "PENDING",
      },
      {
        id: "val-9041-2",
        metricOrLogQuery: "http_request_p99_latency_ms{service='payment-gateway'}",
        targetThreshold: "< 250 ms (Baseline: 220 ms)",
        currentStatus: "PENDING",
      },
      {
        id: "val-9041-3",
        metricOrLogQuery: "http_requests_total{status='504'}",
        targetThreshold: "0 errors/min",
        currentStatus: "PENDING",
      },
    ],
  },

  // ─────────────────────────────────────────────────────────────────────────
  // Plan 2: REM-8812 — JWT Cache Expansion & Rate-Limiter for auth-service
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rem-plan-8812",
    rcaSessionId: "rca-session-8812",
    incidentId: "INC-8812",
    serviceName: "auth-service",
    title: "Memcached LRU Capacity Expansion & Credential Burst Rate Limit Plan",
    overallPlanRiskScore: 24, // Low/Medium Risk
    overallRiskLevel: "MEDIUM",
    status: "READY_FOR_APPROVAL",

    matchedPlaybook: {
      playbookId: "PB-AUTH-CACHE-088",
      playbookName: "Memcached LRU Cache Eviction Stabilization Playbook",
      version: "v2.4.1",
      matchConfidence: 91.2,
      matchedCategory: "Memcached LRU Eviction & DB Saturation",
      rationale:
        "Matched with 91.2% confidence based on confirmed root cause 'Memcached LRU Eviction Burst' " +
        "and 85.4% token verification cache miss rate.",
      safetyGuardrails: [
        "Verify host node memory availability prior to Memcached maxmemory resize.",
        "Do NOT purge public key cache during active enterprise credential rotation window.",
      ],
    },

    actions: [
      {
        id: "act-8812-1",
        stepNumber: 1,
        title: "Apply Token Refresh Rate Limiter Policy on Auth Ingress",
        actionType: "CONTAINMENT",
        phase: "immediate",
        targetService: "auth-service",
        commandSnippet: "kubectl apply -f k8s/ingress/auth-rate-limit-policy.yaml",
        estimatedDurationMinutes: 2,
        riskLevel: "LOW",
        requiredApprovalRole: "AUTOMATED",
        status: "RECOMMENDED",
        description:
          "Cap credential rotation bursts at 1,000 req/sec to prevent LRU eviction cascades.",
      },
      {
        id: "act-8812-2",
        stepNumber: 2,
        title: "Expand Memcached Cache Allocator Memory to 4 GB",
        actionType: "SCALING",
        phase: "short_term",
        targetService: "auth-service",
        commandSnippet: "kubectl set resources deployment/memcached -limits=memory=4Gi",
        estimatedDurationMinutes: 4,
        riskLevel: "MEDIUM",
        requiredApprovalRole: "SRE_LEAD",
        status: "RECOMMENDED",
        description:
          "Increase Memcached container memory limit to absorb token refresh spikes without triggering LRU key evictions.",
      },
      {
        id: "act-8812-3",
        stepNumber: 3,
        title: "Flush Stale JWT Session Key Hashes and Pre-warm Public Keys",
        actionType: "RECOVERY",
        phase: "short_term",
        targetService: "auth-service",
        commandSnippet: "auth-cli cache prewarm --keyspace=tenant_auth --threads=8",
        estimatedDurationMinutes: 3,
        riskLevel: "LOW",
        requiredApprovalRole: "SRE_LEAD",
        status: "RECOMMENDED",
        description:
          "Pre-warm JWT public verification keys in Memcached to drop DB fallback load to < 2%.",
      },
    ],

    rollbackStrategy: {
      rollbackTitle: "Memcached Scaling Rollback Protocol",
      triggerConditions: [
        "auth-service memory utilization > 95% post-resizing.",
        "DB connection pool errors persist > 5 minutes.",
      ],
      executionSteps: [
        "Revert Memcached deployment resource limit to 3 GB.",
        "Disable auth ingress rate limiter policy.",
      ],
      estimatedRollbackMinutes: 3,
    },

    validationCriteria: [
      {
        id: "val-8812-1",
        metricOrLogQuery: "cache_miss_ratio{service='auth-service'}",
        targetThreshold: "< 5.0% (Current: 85.4%)",
        currentStatus: "PENDING",
      },
      {
        id: "val-8812-2",
        metricOrLogQuery: "auth_p99_latency_ms",
        targetThreshold: "< 35 ms (Baseline: 28 ms)",
        currentStatus: "PENDING",
      },
    ],
  },

  // ─────────────────────────────────────────────────────────────────────────
  // Plan 3: REM-7430 — SKU Lock Ordering Patch for inventory-api
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rem-plan-7430",
    rcaSessionId: "rca-session-7430",
    incidentId: "INC-7430",
    serviceName: "inventory-api",
    title: "Ascending SKU Lock Ordering & Transaction Retry Tuning Plan",
    overallPlanRiskScore: 35, // Medium Risk
    overallRiskLevel: "MEDIUM",
    status: "READY_FOR_APPROVAL",

    matchedPlaybook: {
      playbookId: "PB-DB-DEADLOCK-074",
      playbookName: "PostgreSQL Row Lock Ordering & Deadlock Resolution Playbook",
      version: "v1.8.0",
      matchConfidence: 83.7,
      matchedCategory: "Postgres Database Lock Contention",
      rationale:
        "Matched with 83.7% confidence based on confirmed root cause 'Concurrent SKU Update Deadlock' " +
        "and 18 deadlocks/min telemetry alerts.",
      safetyGuardrails: [
        "Perform schema/patch deployment during low transaction rate window if possible.",
        "Verify DB connection pool retry backoff is active.",
      ],
    },

    actions: [
      {
        id: "act-7430-1",
        stepNumber: 1,
        title: "Deploy Ascending SKU Row-Lock Ordering Patch inventory-api@v2026.08.09",
        actionType: "RECOVERY",
        phase: "short_term",
        targetService: "inventory-api",
        commandSnippet: "kubectl set image deployment/inventory-api app=registry.rootguard.io/inventory-api:v2026.08.09",
        estimatedDurationMinutes: 6,
        riskLevel: "HIGH",
        requiredApprovalRole: "INCIDENT_COMMANDER",
        status: "RECOMMENDED",
        description:
          "Enforce deterministic ascending SKU ID sorting prior to acquiring SQL SELECT FOR UPDATE locks in inventory transactions.",
      },
      {
        id: "act-7430-2",
        stepNumber: 2,
        title: "Tune DB Transaction Timeout & Exponential Backoff Settings",
        actionType: "CONFIGURATION",
        phase: "short_term",
        targetService: "inventory-api",
        commandSnippet: "kubectl patch configmap inventory-config -p '{\"data\":{\"lockTimeout\":\"2000ms\"}}'",
        estimatedDurationMinutes: 2,
        riskLevel: "LOW",
        requiredApprovalRole: "SRE_LEAD",
        status: "RECOMMENDED",
        description:
          "Reduce PostgreSQL lock timeout from 5000 ms to 2000 ms to abort deadlocks faster and trigger automatic retries.",
      },
    ],

    rollbackStrategy: {
      rollbackTitle: "Inventory Patch Rollback",
      triggerConditions: [
        "inventory-api HTTP 500 rate exceeds 2% after image deployment.",
        "Database deadlock rate increases > 30/min.",
      ],
      executionSteps: [
        "Rollback inventory-api deployment to image inventory-api:v2026.08.08.",
        "Revert lockTimeout ConfigMap to 5000ms.",
      ],
      estimatedRollbackMinutes: 5,
    },

    validationCriteria: [
      {
        id: "val-7430-1",
        metricOrLogQuery: "db_deadlock_rate_per_min",
        targetThreshold: "0 deadlocks/min (Current: 18)",
        currentStatus: "PENDING",
      },
      {
        id: "val-7430-2",
        metricOrLogQuery: "db_transaction_duration_p99_ms",
        targetThreshold: "< 1,000 ms (Current: 3,420 ms)",
        currentStatus: "PENDING",
      },
    ],
  },
];
