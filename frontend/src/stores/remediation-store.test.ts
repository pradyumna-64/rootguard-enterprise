import assert from "node:assert";
import { ApiError } from "@/lib/api-client";
import { mapBackendRemediationToFrontend, type BackendExecutionRecordDTO } from "@/services/mappers/remediation-mapper";
import { useEventStreamStore } from "./event-stream-store";
import { useRemediationStore } from "./remediation-store";

async function runStoreTests() {
  const orgA = "11111111-1111-1111-1111-111111111111";
  const orgB = "22222222-2222-2222-2222-222222222222";

  const makePlan = (status: string, retryCount = 0, score: number | null = 20) =>
    mapBackendRemediationToFrontend({}, "INC-200", "payment-gateway", {
      execution_id: "EXEC-200",
      incident_id: "INC-200",
      status,
      current_step: status === "PENDING" ? 0 : 2,
      total_steps: 2,
      health_verification_status: status === "FAILED_ROLLBACK" ? "FAILED" : null,
      health_score_post: status === "FAILED_ROLLBACK" ? score : null,
      governance_status: "APPROVED",
      retry_count: retryCount,
      max_retries: 3,
      last_error: status === "FAILED_ROLLBACK" ? "Health check failed" : null,
    });

  // Reset store cleanly
  useRemediationStore.getState().setOrganizationContext(orgA);

  // 8. HTTP 400/403/404/409/503 error preservation & no false success or auto-retry
  const initialPlan = makePlan("FAILED_ROLLBACK", 0, 0);
  useRemediationStore.setState({
    plans: [initialPlan],
    activePlanId: initialPlan.id,
    activeIncidentId: "INC-200",
    activeServiceName: "payment-gateway",
    isLiveBackend: true,
  });

  for (const [statusCode, detail] of [
    [400, "Cannot retry execution 'EXEC-200' with status 'SUCCESS'."],
    [403, "Demo viewer accounts are strictly read-only."],
    [404, "Remediation execution 'EXEC-200' not found."],
    [409, "Maximum retry attempts (3/3) exhausted."],
    [503, "Production queue service unavailable."],
  ] as Array<[number, string]>) {
    let calls = 0;
    const ok = await useRemediationStore.getState().retryExecution("EXEC-200", "retry", {
      retryExecution: async () => {
        calls++;
        throw new ApiError(statusCode, detail);
      },
      isDemoMode: () => false,
    });
    assert.strictEqual(ok, false);
    assert.strictEqual(calls, 1, `HTTP ${statusCode} must not auto-retry`);
    assert.strictEqual(useRemediationStore.getState().retryError, detail);
    assert.strictEqual(useRemediationStore.getState().retryNotice, null);
    assert.strictEqual(useRemediationStore.getState().plans[0].status, "ROLLBACK_REQUIRED");
  }

  // 9. Duplicate retry prevention while in-flight
  let deferredResolve!: (v: BackendExecutionRecordDTO) => void;
  let postCount = 0;
  const inflightPromise = useRemediationStore.getState().retryExecution("EXEC-200", "first click", {
    retryExecution: () => {
      postCount++;
      return new Promise<BackendExecutionRecordDTO>((resolve) => {
        deferredResolve = resolve;
      });
    },
    fetchPlan: async () => ({ data: makePlan("PENDING", 1), isLiveBackend: true }),
    isDemoMode: () => false,
  });
  assert.strictEqual(useRemediationStore.getState().isRetrying, true);

  const dupResult = await useRemediationStore.getState().retryExecution("EXEC-200", "double click", {
    retryExecution: async () => {
      postCount++;
      throw new Error("Should not fire duplicate POST");
    },
  });
  assert.strictEqual(dupResult, false);
  assert.strictEqual(postCount, 1);

  deferredResolve({
    id: "EXEC-200",
    organization_id: orgA,
    incident_id: "INC-200",
    remediation_plan_id: initialPlan.id,
    governance_request_id: "GOV-200",
    status: "PENDING",
    current_step: 0,
    total_steps: 2,
    health_verification_status: null,
    health_score_post: null,
    verification_started_at: null,
    verification_deadline_at: null,
    started_at: null,
    completed_at: null,
    last_error: null,
    retry_count: 1,
    max_retries: 3,
    updated_at: new Date().toISOString(),
  });
  const firstOk = await inflightPromise;
  assert.strictEqual(firstOk, true);
  assert.strictEqual(useRemediationStore.getState().isRetrying, false);
  assert.strictEqual(useRemediationStore.getState().plans[0].status, "PENDING");
  assert.strictEqual(useRemediationStore.getState().plans[0].retryCount, 1);
  assert.strictEqual(useRemediationStore.getState().plans[0].healthVerificationStatus, undefined);
  assert.strictEqual(useRemediationStore.getState().plans[0].healthScorePost, undefined);

  // 10. Out-of-order HTTP response rejection (stale earlier GET must not overwrite newer PENDING retry)
  let resolveSlowGet!: (v: { data: ReturnType<typeof makePlan> | null; isLiveBackend: boolean }) => void;
  const slowGet = useRemediationStore.getState().loadPlanFromAdapter("INC-200", "payment-gateway", {
    deps: {
      fetchPlan: () =>
        new Promise((resolve) => {
          resolveSlowGet = resolve;
        }),
      isDemoMode: () => false,
    },
  });

  // Newer retry finishes BEFORE slow GET resolves
  const fastRetryOk = await useRemediationStore.getState().retryExecution("EXEC-200", "newer retry", {
    retryExecution: async () => ({
      id: "EXEC-200",
      organization_id: orgA,
      incident_id: "INC-200",
      remediation_plan_id: initialPlan.id,
      governance_request_id: "GOV-200",
      status: "PENDING",
      current_step: 0,
      total_steps: 2,
      retry_count: 2,
      max_retries: 3,
      updated_at: new Date().toISOString(),
    }),
    fetchPlan: async () => ({ data: makePlan("PENDING", 2), isLiveBackend: true }),
    isDemoMode: () => false,
  });
  assert.strictEqual(fastRetryOk, true);

  // Slow pre-retry GET finally returns stale FAILED_ROLLBACK -> must be discarded!
  resolveSlowGet({ data: makePlan("FAILED_ROLLBACK", 0), isLiveBackend: true });
  await slowGet;
  assert.strictEqual(useRemediationStore.getState().plans[0].status, "PENDING");
  assert.strictEqual(useRemediationStore.getState().plans[0].retryCount, 2);

  // 11. Duplicate & stale SSE event rejection
  const newerTs = new Date(Date.now() + 60_000).toISOString();
  const staleTs = new Date(Date.now() - 60_000).toISOString();
  let sseFetches = 0;

  // Stale timestamp rejected
  await useRemediationStore.getState().handleStreamEvent(
    {
      eventId: "evt-stale",
      eventType: "REMEDIATION_HEALTH_VERIFICATION_FAILED",
      timestamp: staleTs,
      entityType: "REMEDIATION_PLAN",
      entityId: initialPlan.id,
      organizationId: orgA,
      payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
    },
    {
      fetchPlan: async () => {
        sseFetches++;
        return { data: makePlan("FAILED_ROLLBACK", 0), isLiveBackend: true };
      },
      isDemoMode: () => false,
    }
  );
  assert.strictEqual(sseFetches, 0);

  // Newer event processed once, duplicate eventId rejected
  const eventPayload = {
    eventId: "evt-fresh-1",
    eventType: "REMEDIATION_EXECUTION_STARTED",
    timestamp: newerTs,
    entityType: "REMEDIATION_PLAN",
    entityId: initialPlan.id,
    organizationId: orgA,
    payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
  };
  await useRemediationStore.getState().handleStreamEvent(eventPayload, {
    fetchPlan: async () => {
      sseFetches++;
      return { data: makePlan("EXECUTING", 2), isLiveBackend: true };
    },
    isDemoMode: () => false,
  });
  await useRemediationStore.getState().handleStreamEvent(eventPayload, {
    fetchPlan: async () => {
      sseFetches++;
      return { data: makePlan("FAILED", 2), isLiveBackend: true };
    },
    isDemoMode: () => false,
  });
  assert.strictEqual(sseFetches, 1);
  assert.strictEqual(useRemediationStore.getState().plans[0].status, "EXECUTION_SIMULATED");

  // Wrong organization SSE event ignored
  await useRemediationStore.getState().handleStreamEvent(
    {
      ...eventPayload,
      eventId: "evt-foreign-org",
      organizationId: orgB,
    },
    {
      fetchPlan: async () => {
        sseFetches++;
        return { data: makePlan("SUCCESS", 2), isLiveBackend: true };
      },
      isDemoMode: () => false,
    }
  );
  assert.strictEqual(sseFetches, 1);

  // 12. Organization switch clears prior state & polling fallback binds cleanly
  useRemediationStore.getState().setOrganizationContext(orgB);
  assert.strictEqual(useRemediationStore.getState().plans.length, 0);
  assert.strictEqual(useRemediationStore.getState().activeOrgId, orgB);

  let refreshedCount = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-300", "orders", {
    deps: {
      fetchPlan: async () => {
        refreshedCount++;
        return { data: makePlan("FAILED", 1), isLiveBackend: true };
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(refreshedCount, 1);
  await useRemediationStore.getState().refreshActivePlan({
    deps: {
      fetchPlan: async () => {
        refreshedCount++;
        return { data: makePlan("PENDING", 2), isLiveBackend: true };
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(refreshedCount, 2);

  // Verify EventStreamStore polling toggle starts & stops timer cleanly without leaking
  const origSetInterval = global.setInterval;
  const origClearInterval = global.clearInterval;
  let cleared = false;
  (global as any).setInterval = () => 999 as any;
  (global as any).clearInterval = () => {
    cleared = true;
  };
  try {
    useEventStreamStore.getState().setStreamState("LIVE_STREAM");
    useEventStreamStore.getState().setStreamState("OFFLINE");
    assert.ok(useEventStreamStore.getState().pollingTimer !== null);
    useEventStreamStore.getState().setStreamState("LIVE_STREAM");
    assert.strictEqual(cleared, true);
    assert.strictEqual(useEventStreamStore.getState().pollingTimer, null);
  } finally {
    global.setInterval = origSetInterval;
    global.clearInterval = origClearInterval;
  }

  // 13. Cold-load & deep-link race (activeOrg initially null during auth bootstrap -> AuthProvider resolves Org A)
  useRemediationStore.setState({
    activeOrgId: null,
    plans: [],
    activePlanId: null,
    selectedActionId: null,
    activeIncidentId: null,
    activeServiceName: null,
    isAuthBootstrapping: false,
    pendingBootstrapLoad: null,
    isLoading: false,
    isRetrying: false,
    retryError: null,
    retryNotice: null,
    lastEventTimestampMs: 0,
    seenStreamEventIds: [],
  });
  useRemediationStore.getState().setAuthBootstrapping(true);
  let resolvePreOrgFetch!: (v: { data: ReturnType<typeof makePlan> | null; isLiveBackend: boolean }) => void;
  let bootstrapCalls = 0;
  const preOrgPlan = { ...makePlan("FAILED", 0), id: "pre-org-stale-plan" };
  const orgAPlan = { ...makePlan("FAILED_ROLLBACK", 1), id: "org-a-deep-link-plan", incidentId: "INC-DEEP", serviceName: "billing" };

  const deepLinkPromise = useRemediationStore.getState().loadPlanFromAdapter("INC-DEEP", "billing", {
    deps: {
      fetchPlan: async (incId, svc) => {
        bootstrapCalls++;
        assert.strictEqual(incId, "INC-DEEP");
        assert.strictEqual(svc, "billing");
        if (bootstrapCalls === 1) {
          return new Promise((resolve) => {
            resolvePreOrgFetch = resolve;
          });
        }
        return { data: orgAPlan, isLiveBackend: true };
      },
      isDemoMode: () => false,
    },
  });

  // AuthProvider resolves Org A while initial deep-link request is in flight
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.getState().setAuthBootstrapping(false);
  // Pre-org request resolves late with stale data; must be discarded!
  resolvePreOrgFetch({ data: preOrgPlan, isLiveBackend: true });
  await deepLinkPromise;
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.strictEqual(bootstrapCalls, 2);
  assert.strictEqual(useRemediationStore.getState().activeOrgId, orgA);
  assert.strictEqual(useRemediationStore.getState().plans[0]?.id, "org-a-deep-link-plan");
  assert.strictEqual(useRemediationStore.getState().activeIncidentId, "INC-DEEP");

  // 13b. Bootstrap lifecycle edge cases (early settlement, superseding, failures, no-org finish, unauth/demo, sign-out, repeated transitions)
  const resetForBootstrapTest = (bootstrapping = true) => {
    useRemediationStore.setState({
      activeOrgId: null,
      plans: [],
      activePlanId: null,
      selectedActionId: null,
      activeIncidentId: null,
      activeServiceName: null,
      isAuthBootstrapping: bootstrapping,
      pendingBootstrapLoad: null,
      isLoading: false,
      isRetrying: false,
      retryError: null,
      retryNotice: null,
      lastEventTimestampMs: 0,
      seenStreamEventIds: [],
    });
  };

  // (i) Early-settled bootstrap request survives until org resolves and replays once
  resetForBootstrapTest(true);
  let earlyCalls = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-EARLY", "payments", {
    deps: {
      fetchPlan: async () => {
        earlyCalls++;
        if (earlyCalls === 1) {
          return { data: null, isLiveBackend: true };
        }
        return {
          data: { ...makePlan("FAILED", 0), id: "early-replayed-plan", incidentId: "INC-EARLY", serviceName: "payments" },
          isLiveBackend: true,
        };
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(earlyCalls, 1);
  assert.ok(useRemediationStore.getState().pendingBootstrapLoad !== null);
  useRemediationStore.getState().setOrganizationContext(orgA);
  // Repeated bootstrap state transitions must NOT duplicate replay
  useRemediationStore.getState().setAuthBootstrapping(true);
  useRemediationStore.getState().setAuthBootstrapping(true);
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.getState().setAuthBootstrapping(false);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(earlyCalls, 2);
  assert.strictEqual(useRemediationStore.getState().plans[0]?.id, "early-replayed-plan");

  // (ii) Newer incident request supersedes previous pending bootstrap request
  resetForBootstrapTest(true);
  let supersededReplayedInc = "";
  let resolveOldSuperseded!: (v: { data: ReturnType<typeof makePlan> | null; isLiveBackend: boolean }) => void;
  const oldSupersededPromise = useRemediationStore.getState().loadPlanFromAdapter("INC-OLD-1", "svc1", {
    deps: {
      fetchPlan: async (inc) => {
        supersededReplayedInc += `${inc},`;
        return new Promise((resolve) => {
          resolveOldSuperseded = resolve;
        });
      },
      isDemoMode: () => false,
    },
  });
  await useRemediationStore.getState().loadPlanFromAdapter("INC-NEW-2", "svc2", {
    deps: {
      fetchPlan: async (inc) => {
        supersededReplayedInc += `${inc},`;
        return {
          data: { ...makePlan("FAILED", 0), id: "new-2-plan", incidentId: inc, serviceName: "svc2" },
          isLiveBackend: true,
        };
      },
      isDemoMode: () => false,
    },
  });
  resolveOldSuperseded({ data: { ...makePlan("SUCCESS", 0), id: "stale-old-1", incidentId: "INC-OLD-1" }, isLiveBackend: true });
  await oldSupersededPromise;
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.getState().setAuthBootstrapping(false);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(supersededReplayedInc, "INC-OLD-1,INC-NEW-2,INC-NEW-2,");
  assert.strictEqual(useRemediationStore.getState().plans[0]?.id, "new-2-plan");

  // (iii) Failed bootstrap request clears pendingBootstrapLoad and cannot replay
  resetForBootstrapTest(true);
  let failedCalls = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-FAIL-BOOT", "payments", {
    deps: {
      fetchPlan: async () => {
        failedCalls++;
        throw new Error("Network failure");
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.getState().setAuthBootstrapping(false);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(failedCalls, 1);

  // (iv) Auth completes without an organization -> pendingBootstrapLoad cleared
  resetForBootstrapTest(true);
  let noOrgCalls = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-NO-ORG", "payments", {
    deps: {
      fetchPlan: async () => {
        noOrgCalls++;
        return { data: null, isLiveBackend: true };
      },
      isDemoMode: () => false,
    },
  });
  assert.ok(useRemediationStore.getState().pendingBootstrapLoad !== null);
  useRemediationStore.getState().setAuthBootstrapping(false);
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);
  useRemediationStore.getState().setOrganizationContext(orgA);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(noOrgCalls, 1);

  // (v) Ordinary unauthenticated request (isAuthBootstrapping === false) does NOT replay on later login
  resetForBootstrapTest(false);
  let unauthCalls = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-UNAUTH", "payments", {
    deps: {
      fetchPlan: async () => {
        unauthCalls++;
        return { data: null, isLiveBackend: true };
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);
  useRemediationStore.getState().setOrganizationContext(orgA);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(unauthCalls, 1);

  // (vi) Demo-mode request does NOT replay on later login
  resetForBootstrapTest(true);
  let demoCalls = 0;
  await useRemediationStore.getState().loadPlanFromAdapter("INC-DEMO", "payments", {
    deps: {
      fetchPlan: async () => {
        demoCalls++;
        return { data: null, isLiveBackend: false };
      },
      isDemoMode: () => true,
    },
  });
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.getState().setAuthBootstrapping(false);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(demoCalls, 1);

  // (vii) Sign-out (orgA -> null) and orgA -> orgB switch clear tenant state and pending work
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.setState({
    plans: [makePlan("FAILED", 0)],
    activePlanId: initialPlan.id,
    activeIncidentId: "INC-200",
    activeServiceName: "payment-gateway",
  });
  useRemediationStore.getState().setOrganizationContext(orgB);
  assert.strictEqual(useRemediationStore.getState().plans.length, 0);
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);

  useRemediationStore.getState().setOrganizationContext(null);
  assert.strictEqual(useRemediationStore.getState().activeOrgId, null);
  assert.strictEqual(useRemediationStore.getState().plans.length, 0);
  assert.strictEqual(useRemediationStore.getState().pendingBootstrapLoad, null);
  useRemediationStore.getState().setOrganizationContext(orgB);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.strictEqual(useRemediationStore.getState().plans.length, 0);

  // 14. Client-vs-server clock skew: fast browser clock (Date.now ahead +1h) must NOT drop server SSE events
  const serverBaseMs = Date.parse("2026-12-24T10:00:00.000Z");
  const origDateNow = Date.now;
  Date.now = () => serverBaseMs + 3_600_000;
  try {
    useRemediationStore.getState().setOrganizationContext(orgA);
    // Use orgB -> orgA switch cleanly to reset watermark
    useRemediationStore.setState({
      plans: [makePlan("FAILED_ROLLBACK", 0)],
      activePlanId: initialPlan.id,
      activeIncidentId: "INC-200",
      activeServiceName: "payment-gateway",
      lastEventTimestampMs: 0,
      seenStreamEventIds: [],
      isLiveBackend: true,
    });

    const retryOkWithSkew = await useRemediationStore.getState().retryExecution("EXEC-200", "clock skew retry", {
      retryExecution: async () => ({
        id: "EXEC-200",
        organization_id: orgA,
        incident_id: "INC-200",
        remediation_plan_id: initialPlan.id,
        governance_request_id: "GOV-200",
        status: "PENDING",
        current_step: 0,
        total_steps: 2,
        retry_count: 1,
        max_retries: 3,
        updated_at: "2026-12-24T10:00:00.000Z",
      }),
      fetchPlan: async () => ({ data: makePlan("PENDING", 1), isLiveBackend: true }),
      isDemoMode: () => false,
    });
    assert.strictEqual(retryOkWithSkew, true);
    assert.strictEqual(useRemediationStore.getState().lastEventTimestampMs, serverBaseMs);

    let skewSseRefreshes = 0;
    // Server SSE event 2s after server updated_at (still 59m58s behind skewed browser clock) -> MUST be accepted
    await useRemediationStore.getState().handleStreamEvent(
      {
        eventId: "evt-skew-ok",
        eventType: "REMEDIATION_EXECUTION_STARTED",
        timestamp: "2026-12-24T10:00:02.000Z",
        entityType: "REMEDIATION_PLAN",
        entityId: initialPlan.id,
        organizationId: orgA,
        payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
      },
      {
        fetchPlan: async () => {
          skewSseRefreshes++;
          return { data: makePlan("EXECUTING", 1), isLiveBackend: true };
        },
        isDemoMode: () => false,
      }
    );
    assert.strictEqual(skewSseRefreshes, 1);
    assert.strictEqual(useRemediationStore.getState().plans[0].status, "EXECUTION_SIMULATED");

    // Pre-retry delayed server event still rejected
    await useRemediationStore.getState().handleStreamEvent(
      {
        eventId: "evt-pre-retry-stale",
        eventType: "REMEDIATION_HEALTH_VERIFICATION_FAILED",
        timestamp: "2026-12-24T09:59:50.000Z",
        entityType: "REMEDIATION_PLAN",
        entityId: initialPlan.id,
        organizationId: orgA,
        payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
      },
      {
        fetchPlan: async () => {
          skewSseRefreshes++;
          return { data: makePlan("FAILED", 0), isLiveBackend: true };
        },
        isDemoMode: () => false,
      }
    );
    assert.strictEqual(skewSseRefreshes, 1);

    // Event with missing timestamp refreshes safely without corrupting watermark
    const watermarkBeforeMissingTs = useRemediationStore.getState().lastEventTimestampMs;
    await useRemediationStore.getState().handleStreamEvent(
      {
        eventId: "evt-missing-ts",
        eventType: "REMEDIATION_STEP_COMPLETED",
        timestamp: "",
        entityType: "REMEDIATION_PLAN",
        entityId: initialPlan.id,
        organizationId: orgA,
        payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
      },
      {
        fetchPlan: async () => {
          skewSseRefreshes++;
          return { data: makePlan("VERIFYING", 1), isLiveBackend: true };
        },
        isDemoMode: () => false,
      }
    );
    assert.strictEqual(skewSseRefreshes, 2);
    assert.strictEqual(useRemediationStore.getState().lastEventTimestampMs, watermarkBeforeMissingTs);

    // 15. Fail closed when activeOrgId is set and SSE event has missing, empty, or mismatched organizationId
    let malformedSseFetches = 0;
    for (const [evtId, orgVal] of [
      ["evt-missing-org", undefined],
      ["evt-empty-org", "   "],
      ["evt-wrong-org", orgB],
    ] as Array<[string, any]>) {
      await useRemediationStore.getState().handleStreamEvent(
        {
          eventId: evtId,
          eventType: "REMEDIATION_HEALTH_VERIFICATION_FAILED",
          timestamp: "2026-12-24T10:05:00.000Z",
          entityType: "REMEDIATION_PLAN",
          entityId: initialPlan.id,
          organizationId: orgVal,
          payload: { incident_id: "INC-200", execution_id: "EXEC-200" },
        },
        {
          fetchPlan: async () => {
            malformedSseFetches++;
            return { data: makePlan("FAILED", 1), isLiveBackend: true };
          },
          isDemoMode: () => false,
        }
      );
    }
    assert.strictEqual(malformedSseFetches, 0);
  } finally {
    Date.now = origDateNow;
  }

  // 16. Protect retry error state across org switch (Org A retry failure after switching to Org B)
  useRemediationStore.getState().setOrganizationContext(orgA);
  useRemediationStore.setState({
    plans: [makePlan("FAILED_ROLLBACK", 0)],
    activePlanId: initialPlan.id,
    activeIncidentId: "INC-200",
    activeServiceName: "payment-gateway",
    isLiveBackend: true,
  });
  let rejectOrgARetry!: (err: Error) => void;
  const orgARetryPromise = useRemediationStore.getState().retryExecution("EXEC-200", "org A failure", {
    retryExecution: () =>
      new Promise<BackendExecutionRecordDTO>((_resolve, reject) => {
        rejectOrgARetry = reject;
      }),
    isDemoMode: () => false,
  });
  useRemediationStore.getState().setOrganizationContext(orgB);
  rejectOrgARetry(new ApiError(503, "Org A queue unavailable"));
  const orgAFailedAfterSwitch = await orgARetryPromise;
  assert.strictEqual(orgAFailedAfterSwitch, false);
  assert.strictEqual(useRemediationStore.getState().activeOrgId, orgB);
  assert.strictEqual(useRemediationStore.getState().retryError, null);
  assert.strictEqual(useRemediationStore.getState().retryNotice, null);
  assert.strictEqual(useRemediationStore.getState().isRetrying, false);

  // 17. Clear stale activeServiceName when loading a different incident without serviceName
  await useRemediationStore.getState().loadPlanFromAdapter("INC-SVC-1", "payments", {
    deps: {
      fetchPlan: async () => ({
        data: { ...makePlan("FAILED", 0), incidentId: "INC-SVC-1", serviceName: "payments" },
        isLiveBackend: true,
      }),
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(useRemediationStore.getState().activeServiceName, "payments");

  let receivedServiceForInc2 = "SENTINEL";
  await useRemediationStore.getState().loadPlanFromAdapter("INC-SVC-2", "", {
    deps: {
      fetchPlan: async (_inc, svc) => {
        receivedServiceForInc2 = svc ?? "";
        return {
          data: { ...makePlan("FAILED", 0), incidentId: "INC-SVC-2", serviceName: "checkout" },
          isLiveBackend: true,
        };
      },
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(receivedServiceForInc2, "");
  assert.strictEqual(useRemediationStore.getState().activeServiceName, "checkout");

  await useRemediationStore.getState().loadPlanFromAdapter("INC-SVC-3", "", {
    deps: {
      fetchPlan: async () => ({ data: null, isLiveBackend: true }),
      isDemoMode: () => false,
    },
  });
  assert.strictEqual(useRemediationStore.getState().activeServiceName, null);

  console.log("ALL remediation-store & SSE regression assertions PASSED.");
}

runStoreTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
