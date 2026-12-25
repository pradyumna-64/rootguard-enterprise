import type { RcaDiagnosticSession } from "@/types/ai";

/**
 * Deterministic AI Root Cause Analysis & Reasoning Seed Dataset — Sprint F5.4
 *
 * In-memory demo data only. Does NOT invoke LLM APIs, REST endpoints,
 * WebSocket streams, or claim live AI inference.
 *
 * Incident IDs match src/constants/incidents-seed.ts (F5.2 read-only integration).
 * Service names match src/constants/topology-seed.ts  (F5.3 read-only integration).
 */
export const INITIAL_RCA_SESSIONS_SEED: RcaDiagnosticSession[] = [
  // ─────────────────────────────────────────────────────────────────────────
  // Session 1: INC-9041 — Payment Gateway / Redis Connection Pool Exhaustion
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rca-session-9041",
    incidentId: "INC-9041",
    serviceName: "payment-gateway",
    overallConfidenceScore: 96.4,
    primaryRootCauseTitle:
      "Stale Redis Connection Pool & Downstream Socket Timeout in Payment Gateway",
    status: "ANALYSIS_COMPLETE",
    recommendedRemediation:
      "Rollback checkout-worker to v2.1.3 and set redis.maxConnections=512 in ConfigMap. " +
      "Apply Autonomous Circuit Breaker Policy #42 to prevent cascading failure.",

    hypotheses: [
      {
        id: "hyp-9041-1",
        title: "Redis Connection Pool Socket Starvation",
        category: "root_cause",
        confidenceScore: 96.4,
        status: "CONFIRMED",
        evidenceCount: 4,
        summary:
          "Max active Redis connections exhausted at 256/256, causing 504 Gateway Timeouts " +
          "across all checkout threads. Unclosed sockets in checkout-worker v2.1.4 introduced " +
          "a connection leak under load.",
      },
      {
        id: "hyp-9041-2",
        title: "PostgreSQL Lock Contention (user-db-cluster)",
        category: "contributing_factor",
        confidenceScore: 71.8,
        status: "CONFIRMED",
        evidenceCount: 2,
        summary:
          "Long-running transactions on payment_transactions table increased P99 DB latency " +
          "by +380 ms, compounding the connection timeout window.",
      },
      {
        id: "hyp-9041-3",
        title: "Kubernetes CPU Throttling on payment-gateway Pod",
        category: "disproven",
        confidenceScore: 8.2,
        status: "REJECTED",
        evidenceCount: 0,
        summary:
          "Container CPU usage held steady at 41% (well below 80% throttle threshold). " +
          "No CFS throttling events detected in cgroup metrics.",
      },
    ],

    evidenceLogs: [
      {
        id: "log-9041-1",
        timestamp: "2026-08-08T14:32:01.420Z",
        service: "payment-gateway",
        logLevel: "ERROR",
        message:
          "RedisConnectionPoolTimeout: Could not acquire connection within 5000 ms " +
          "(active=256, waiting=142, max=256). Operation: GET session_token",
        relevanceScore: 98,
      },
      {
        id: "log-9041-2",
        timestamp: "2026-08-08T14:32:04.110Z",
        service: "redis-cache",
        logLevel: "ERROR",
        message:
          "OOM command rejected: used_memory=2147483648 >= maxmemory=2147483648. " +
          "Consider increasing maxmemory or enabling eviction policy.",
        relevanceScore: 93,
      },
      {
        id: "log-9041-3",
        timestamp: "2026-08-08T14:32:08.890Z",
        service: "payment-gateway",
        logLevel: "WARN",
        message:
          "Upstream HTTP 504 returned to client. path=/v2/charge method=POST " +
          "latency=5002 ms tenant=org_enterprise_rootguard",
        relevanceScore: 89,
      },
      {
        id: "log-9041-4",
        timestamp: "2026-08-08T14:31:58.001Z",
        service: "payment-gateway",
        logLevel: "WARN",
        message:
          "checkout-worker[v2.1.4] opened 48 Redis connections in last 10 s without releasing. " +
          "Possible connection leak detected.",
        relevanceScore: 97,
      },
    ],

    traceEvidence: [
      {
        id: "trace-9041-1",
        timestamp: "2026-08-08T14:32:02.000Z",
        service: "payment-gateway",
        spanName: "redis.GET session_token",
        durationMs: 5002,
        p99BaselineMs: 12,
        hasError: true,
      },
      {
        id: "trace-9041-2",
        timestamp: "2026-08-08T14:32:03.500Z",
        service: "user-db-cluster",
        spanName: "postgres.COMMIT payment_record",
        durationMs: 472,
        p99BaselineMs: 28,
        hasError: false,
      },
      {
        id: "trace-9041-3",
        timestamp: "2026-08-08T14:32:01.800Z",
        service: "payment-gateway",
        spanName: "http.POST /v2/charge",
        durationMs: 5108,
        p99BaselineMs: 220,
        hasError: true,
      },
    ],

    metricAnomalies: [
      {
        id: "met-9041-1",
        timestamp: "2026-08-08T14:32:00Z",
        service: "redis-cache",
        metricName: "redis_connected_clients",
        expectedValue: "62 clients",
        actualValue: "256 clients (MAX)",
        deviationFactor: "4.1x",
      },
      {
        id: "met-9041-2",
        timestamp: "2026-08-08T14:32:05Z",
        service: "payment-gateway",
        metricName: "http_request_p99_latency_ms",
        expectedValue: "220 ms",
        actualValue: "890 ms",
        deviationFactor: "4.0x",
      },
      {
        id: "met-9041-3",
        timestamp: "2026-08-08T14:32:02Z",
        service: "redis-cache",
        metricName: "redis_used_memory_bytes",
        expectedValue: "1.1 GB",
        actualValue: "2.0 GB (LIMIT)",
        deviationFactor: "1.8x",
      },
    ],

    reasoningSteps: [
      {
        stepIndex: 1,
        timestamp: "14:32:10",
        agentName: "TelemetryIngressAgent",
        actionType: "Log Analysis",
        toolAction: "InspectTelemetryLogs",
        reasoningSummary:
          "Scanned payment-gateway telemetry logs following the HTTP 504 alert spike " +
          "triggered at 14:32:00. Searched for connection-related error patterns " +
          "correlated with the incident start time.",
        evidenceExamined: ["log-9041-1", "log-9041-4"],
        hypothesisEvaluated: "Redis Connection Pool Socket Starvation",
        finding:
          "Discovered RedisConnectionPoolTimeout at 14:32:01 (500/500 connections exhausted) " +
          "and a co-occurring connection leak warning from checkout-worker v2.1.4 " +
          "opened 48 connections in 10 s without releasing.",
        confidenceDelta: "+48%",
        recommendedAction:
          "Analyze distributed trace spans for redis.GET session_token to quantify latency impact.",
      },
      {
        stepIndex: 2,
        timestamp: "14:32:12",
        agentName: "TraceTopologyAgent",
        actionType: "Trace Latency Analysis",
        toolAction: "AnalyzeSpanLatency",
        reasoningSummary:
          "Analyzed distributed trace spans between payment-gateway and downstream " +
          "redis-cache / user-db-cluster. Measured observed duration against P99 baseline " +
          "for each critical span.",
        evidenceExamined: ["trace-9041-1", "trace-9041-2", "trace-9041-3"],
        hypothesisEvaluated: "Redis Connection Pool Socket Starvation",
        finding:
          "Span 'redis.GET session_token' spiked from 12 ms baseline to 5002 ms timeout. " +
          "Span 'http.POST /v2/charge' increased to 5108 ms (23× baseline). " +
          "DB commit span elevated to 472 ms (+16.8× baseline) — consistent with lock contention.",
        confidenceDelta: "+30%",
        recommendedAction:
          "Cross-reference topology graph to confirm redis-cache dependency and evaluate " +
          "DB lock contention as secondary contributing factor.",
      },
      {
        stepIndex: 3,
        timestamp: "14:32:14",
        agentName: "TopologyContextAgent",
        actionType: "Topology Graph Query",
        toolAction: "QueryTopologyGraph",
        reasoningSummary:
          "Queried the service topology graph to confirm dependency chain: " +
          "payment-gateway → redis-cache → user-db-cluster. " +
          "Verified blast radius affected by this failure path.",
        evidenceExamined: ["met-9041-1", "met-9041-3"],
        hypothesisEvaluated: "Redis Connection Pool Socket Starvation",
        finding:
          "redis-cache is a critical shared dependency of payment-gateway. " +
          "redis_connected_clients at 256/256 MAX (4.1× normal). " +
          "redis_used_memory_bytes at limit (2 GB). " +
          "Confirms starvation is systemic, not isolated to a single client.",
        confidenceDelta: "+12%",
        recommendedAction:
          "Synthesize all evidence to finalize root cause and evaluate CPU throttling hypothesis.",
      },
      {
        stepIndex: 4,
        timestamp: "14:32:16",
        agentName: "RcaSynthesisAgent",
        actionType: "Hypothesis Evaluation",
        toolAction: "EvaluateHypothesis",
        reasoningSummary:
          "Synthesized all log, trace, and metric evidence to finalize primary root cause, " +
          "confirm contributing factors, and formally reject the CPU throttling hypothesis. " +
          "Computed final confidence score delta.",
        evidenceExamined: ["log-9041-2", "log-9041-3", "met-9041-2"],
        hypothesisEvaluated: "Kubernetes CPU Throttling",
        finding:
          "CPU usage stable at 41% — no CFS throttle events observed. " +
          "CPU hypothesis REJECTED (8.2% confidence). " +
          "PostgreSQL lock contention CONFIRMED as contributing factor (71.8%). " +
          "Redis Connection Pool Starvation CONFIRMED as primary root cause (96.4%).",
        confidenceDelta: "+6.4%",
        recommendedAction:
          "Rollback checkout-worker to v2.1.3 and set redis.maxConnections=512. " +
          "Apply Circuit Breaker Policy #42.",
      },
    ],
  },

  // ─────────────────────────────────────────────────────────────────────────
  // Session 2: INC-8812 — Auth Service / JWT Cache Eviction Spike
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rca-session-8812",
    incidentId: "INC-8812",
    serviceName: "auth-service",
    overallConfidenceScore: 91.2,
    primaryRootCauseTitle:
      "JWT Verification Cache Eviction Spike Causing Synchronous DB Fallback Overload",
    status: "ANALYSIS_COMPLETE",
    recommendedRemediation:
      "Increase auth-service LRU cache maxmemory to 4 GB and flush stale " +
      "session keys. Apply rate-limiter on token refresh burst endpoints.",

    hypotheses: [
      {
        id: "hyp-8812-1",
        title: "Memcached LRU Eviction Burst — JWT Key Starvation",
        category: "root_cause",
        confidenceScore: 91.2,
        status: "CONFIRMED",
        evidenceCount: 3,
        summary:
          "Cache eviction rate exceeded 12,000 keys/sec, forcing 85.4% of authorization " +
          "requests to fall back to synchronous Postgres lookups, saturating the DB read pool.",
      },
      {
        id: "hyp-8812-2",
        title: "Upstream Tenant Token Refresh Burst",
        category: "contributing_factor",
        confidenceScore: 68.4,
        status: "CONFIRMED",
        evidenceCount: 2,
        summary:
          "A scheduled enterprise tenant credential rotation triggered 14,000 simultaneous " +
          "token refreshes, overwhelming cache write throughput and accelerating eviction.",
      },
      {
        id: "hyp-8812-3",
        title: "auth-service Pod OOMKill",
        category: "disproven",
        confidenceScore: 5.1,
        status: "REJECTED",
        evidenceCount: 0,
        summary:
          "Pod memory metrics show stable consumption at 1.2 GB against a 3 GB limit. " +
          "No OOMKill events in kubelet logs.",
      },
    ],

    evidenceLogs: [
      {
        id: "log-8812-1",
        timestamp: "2026-08-08T13:45:00Z",
        service: "auth-service",
        logLevel: "ERROR",
        message:
          "JwtCacheMiss: Token verification cache miss for 85.4% of incoming Authorization headers. " +
          "Falling back to synchronous Postgres lookup. cache_miss_rate=0.854",
        relevanceScore: 96,
      },
      {
        id: "log-8812-2",
        timestamp: "2026-08-08T13:44:55Z",
        service: "auth-service",
        logLevel: "WARN",
        message:
          "Memcached eviction rate critical: 12,184 evictions/sec. " +
          "LRU pressure from tenant_credential_rotation job (14,208 simultaneous refreshes).",
        relevanceScore: 94,
      },
      {
        id: "log-8812-3",
        timestamp: "2026-08-08T13:45:18Z",
        service: "auth-service",
        logLevel: "ERROR",
        message:
          "Database fallback query timeout: elapsed=1420 ms on SELECT jwt_public_key FROM tenant_auth. " +
          "DB read pool exhausted (connections=48/48).",
        relevanceScore: 91,
      },
    ],

    traceEvidence: [
      {
        id: "trace-8812-1",
        timestamp: "2026-08-08T13:45:02Z",
        service: "auth-service",
        spanName: "memcached.GET jwt_public_key",
        durationMs: 1,
        p99BaselineMs: 1,
        hasError: true,
      },
      {
        id: "trace-8812-2",
        timestamp: "2026-08-08T13:45:02Z",
        service: "auth-service",
        spanName: "postgres.SELECT jwt_public_key",
        durationMs: 1420,
        p99BaselineMs: 18,
        hasError: true,
      },
      {
        id: "trace-8812-3",
        timestamp: "2026-08-08T13:45:01Z",
        service: "auth-service",
        spanName: "http.POST /v1/auth/verify",
        durationMs: 1438,
        p99BaselineMs: 28,
        hasError: true,
      },
    ],

    metricAnomalies: [
      {
        id: "met-8812-1",
        timestamp: "2026-08-08T13:45:00Z",
        service: "auth-service",
        metricName: "cache_miss_ratio",
        expectedValue: "2.1%",
        actualValue: "85.4%",
        deviationFactor: "40.7x",
      },
      {
        id: "met-8812-2",
        timestamp: "2026-08-08T13:44:58Z",
        service: "auth-service",
        metricName: "memcached_evictions_per_sec",
        expectedValue: "42 ev/s",
        actualValue: "12,184 ev/s",
        deviationFactor: "290x",
      },
      {
        id: "met-8812-3",
        timestamp: "2026-08-08T13:45:05Z",
        service: "auth-service",
        metricName: "auth_p99_latency_ms",
        expectedValue: "28 ms",
        actualValue: "1,438 ms",
        deviationFactor: "51.4x",
      },
    ],

    reasoningSteps: [
      {
        stepIndex: 1,
        timestamp: "13:45:10",
        agentName: "TelemetryIngressAgent",
        actionType: "Log Analysis",
        toolAction: "InspectTelemetryLogs",
        reasoningSummary:
          "Inspected auth-service telemetry logs immediately following the HTTP 504 " +
          "gateway timeout alert at 13:45. Searched for cache miss and token verification " +
          "error patterns.",
        evidenceExamined: ["log-8812-1", "log-8812-2"],
        hypothesisEvaluated: "Memcached LRU Eviction Burst — JWT Key Starvation",
        finding:
          "JwtCacheMiss at 85.4% miss rate (13:45:00) coincides with Memcached eviction " +
          "burst of 12,184 evictions/sec driven by tenant_credential_rotation job.",
        confidenceDelta: "+62%",
        recommendedAction:
          "Analyze trace spans to quantify DB fallback latency impact.",
      },
      {
        stepIndex: 2,
        timestamp: "13:45:12",
        agentName: "TraceTopologyAgent",
        actionType: "Trace Latency Analysis",
        toolAction: "AnalyzeSpanLatency",
        reasoningSummary:
          "Measured span durations for auth token verification flow across memcached " +
          "GET and postgres SELECT paths. Confirmed DB fallback was the performance bottleneck.",
        evidenceExamined: ["trace-8812-2", "trace-8812-3"],
        hypothesisEvaluated: "Memcached LRU Eviction Burst — JWT Key Starvation",
        finding:
          "postgres.SELECT jwt_public_key spiked from 18 ms to 1420 ms (78.9× baseline). " +
          "http.POST /v1/auth/verify end-to-end latency at 1438 ms (51.4× baseline). " +
          "DB connection pool saturated (48/48).",
        confidenceDelta: "+22%",
        recommendedAction:
          "Cross-correlate metric anomaly signals to confirm eviction rate magnitude.",
      },
      {
        stepIndex: 3,
        timestamp: "13:45:14",
        agentName: "RcaSynthesisAgent",
        actionType: "Hypothesis Evaluation",
        toolAction: "EvaluateHypothesis",
        reasoningSummary:
          "Evaluated all three hypotheses against corroborating metric anomalies. " +
          "Finalized root cause confidence and rejected OOMKill hypothesis.",
        evidenceExamined: ["met-8812-1", "met-8812-2", "met-8812-3", "log-8812-3"],
        hypothesisEvaluated: "auth-service Pod OOMKill",
        finding:
          "Pod memory at 1.2 GB / 3 GB limit — no OOMKill events. OOMKill REJECTED (5.1%). " +
          "Tenant token burst CONFIRMED as contributing factor (68.4%). " +
          "Memcached LRU eviction CONFIRMED as primary root cause (91.2%).",
        confidenceDelta: "+7.2%",
        recommendedAction:
          "Increase auth-service LRU cache maxmemory to 4 GB. " +
          "Apply rate-limit to tenant credential rotation endpoints.",
      },
    ],
  },

  // ─────────────────────────────────────────────────────────────────────────
  // Session 3: INC-7430 — Inventory API / Database Deadlock
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: "rca-session-7430",
    incidentId: "INC-7430",
    serviceName: "inventory-api",
    overallConfidenceScore: 83.7,
    primaryRootCauseTitle:
      "Concurrent SKU Update Deadlock — Inconsistent Row-Lock Acquisition Order in Postgres",
    status: "ANALYSIS_COMPLETE",
    recommendedRemediation:
      "Enforce consistent ascending SKU-ID row lock ordering in inventory transaction handlers. " +
      "Deploy patch inventory-api@2026.08.09 to staging immediately.",

    hypotheses: [
      {
        id: "hyp-7430-1",
        title: "Postgres Row Lock Contention — Inconsistent Lock Order",
        category: "root_cause",
        confidenceScore: 83.7,
        status: "CONFIRMED",
        evidenceCount: 3,
        summary:
          "Concurrent inventory update transactions acquired row locks in inconsistent " +
          "order (Transaction A: SKU-1 → SKU-2; Transaction B: SKU-2 → SKU-1), " +
          "creating a classic deadlock cycle under concurrent load.",
      },
      {
        id: "hyp-7430-2",
        title: "External API Timeout Cascade from inventory-api",
        category: "contributing_factor",
        confidenceScore: 44.1,
        status: "INVESTIGATING",
        evidenceCount: 1,
        summary:
          "Downstream services calling inventory-api experienced elevated 503 error rates " +
          "during the deadlock window, though direct causation is still being confirmed.",
      },
    ],

    evidenceLogs: [
      {
        id: "log-7430-1",
        timestamp: "2026-08-08T12:18:44.209Z",
        service: "inventory-api",
        logLevel: "ERROR",
        message:
          "FATAL: deadlock detected. Process 4812 waits for ShareLock on transaction 891241; " +
          "blocked by process 4799. Process 4799 waits for ShareLock on transaction 891238; " +
          "blocked by process 4812.",
        relevanceScore: 99,
      },
      {
        id: "log-7430-2",
        timestamp: "2026-08-08T12:18:45.002Z",
        service: "inventory-api",
        logLevel: "WARN",
        message:
          "Transaction retry attempt 2/3 for SKU inventory update batch " +
          "(SKU-IDs: [38291, 38292]). Previous attempt aborted due to deadlock.",
        relevanceScore: 87,
      },
    ],

    traceEvidence: [
      {
        id: "trace-7430-1",
        timestamp: "2026-08-08T12:18:44Z",
        service: "inventory-api",
        spanName: "postgres.UPDATE inventory_items (batch)",
        durationMs: 3420,
        p99BaselineMs: 95,
        hasError: true,
      },
    ],

    metricAnomalies: [
      {
        id: "met-7430-1",
        timestamp: "2026-08-08T12:18:45Z",
        service: "inventory-api",
        metricName: "db_transaction_duration_p99_ms",
        expectedValue: "950 ms",
        actualValue: "3,420 ms",
        deviationFactor: "3.6x",
      },
      {
        id: "met-7430-2",
        timestamp: "2026-08-08T12:18:48Z",
        service: "inventory-api",
        metricName: "db_deadlock_rate_per_min",
        expectedValue: "0",
        actualValue: "18 deadlocks/min",
        deviationFactor: "∞",
      },
    ],

    reasoningSteps: [
      {
        stepIndex: 1,
        timestamp: "12:18:50",
        agentName: "TelemetryIngressAgent",
        actionType: "Log Analysis",
        toolAction: "InspectTelemetryLogs",
        reasoningSummary:
          "Scanned inventory-api logs for database error patterns following the " +
          "transaction duration alert. Identified deadlock detection events.",
        evidenceExamined: ["log-7430-1", "log-7430-2"],
        hypothesisEvaluated: "Postgres Row Lock Contention — Inconsistent Lock Order",
        finding:
          "Deadlock detected at 12:18:44 involving processes 4812 and 4799 on " +
          "transactions 891241 and 891238. Lock cycle consistent with inconsistent " +
          "SKU row lock acquisition order.",
        confidenceDelta: "+55%",
        recommendedAction:
          "Analyze trace spans to measure transaction duration impact.",
      },
      {
        stepIndex: 2,
        timestamp: "12:18:52",
        agentName: "RcaSynthesisAgent",
        actionType: "Hypothesis Evaluation",
        toolAction: "EvaluateHypothesis",
        reasoningSummary:
          "Correlated deadlock logs with trace duration and metric anomalies to " +
          "finalize root cause confidence. Flagged downstream cascade as open investigation.",
        evidenceExamined: ["trace-7430-1", "met-7430-1", "met-7430-2"],
        hypothesisEvaluated: "Postgres Row Lock Contention — Inconsistent Lock Order",
        finding:
          "Transaction duration spiked 3.6× above P99 baseline. Deadlock rate 18/min " +
          "(expected: 0). Root cause CONFIRMED at 83.7% confidence. " +
          "Downstream cascade hypothesis remains under investigation (44.1%).",
        confidenceDelta: "+28.7%",
        recommendedAction:
          "Enforce ascending SKU-ID lock ordering. Deploy inventory-api patch to staging.",
      },
    ],
  },
];
