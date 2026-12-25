import assert from "node:assert";
import type { RcaDiagnosticSession } from "@/types/ai";
import type { DetailedIncident } from "@/types/incident";
import { selectPrimaryActiveIncident, useDashboardStore } from "./dashboard-store";

function makeIncident(overrides: Partial<DetailedIncident> & { id: string; status: DetailedIncident["status"] }): DetailedIncident {
  return {
    title: `Incident ${overrides.id}`,
    service: "orders-service",
    environment: "production",
    severity: "CRITICAL",
    timestamp: "2026-11-20T17:33:33Z",
    impactedSla: "99.9%",
    blastRadiusScore: 80,
    rootCauseSummary: "Simulated incident",
    remediationStatus: "NONE",
    events: [],
    ...overrides,
  };
}

function makeRcaSession(id: string, incidentId: string): RcaDiagnosticSession {
  return {
    id,
    incidentId,
    serviceName: "orders-service",
    overallConfidenceScore: 92,
    primaryRootCauseTitle: "Downstream database saturation",
    hypotheses: [],
    evidenceLogs: [],
    traceEvidence: [],
    metricAnomalies: [],
    reasoningSteps: [],
    recommendedRemediation: "Scale DB connections",
    status: "ANALYSIS_COMPLETE",
  };
}

async function runDashboardStoreTests() {
  const resolvedInc = makeIncident({
    id: "INC-RESOLVED-FIRST",
    status: "RESOLVED",
    service: "checkout-api",
  });
  const openInc = makeIncident({
    id: "INC-OPEN-ACTIVE",
    status: "OPEN",
    service: "payment-gateway",
  });
  const escalatedInc = makeIncident({
    id: "INC-ESCALATED-ACTIVE",
    status: "ESCALATED_MANUAL_INTERVENTION",
    service: "orders-service",
  });

  // 5. RCA selects an active incident when the first input incident is RESOLVED
  assert.strictEqual(
    selectPrimaryActiveIncident([resolvedInc, openInc, escalatedInc])?.id,
    "INC-OPEN-ACTIVE"
  );
  assert.strictEqual(
    selectPrimaryActiveIncident([resolvedInc, escalatedInc])?.id,
    "INC-ESCALATED-ACTIVE"
  );

  useDashboardStore.setState({
    isRefreshing: false,
    liveServices: [],
    liveIncidents: [],
    liveAiSession: null,
  });

  const rcaCalls: Array<{ incidentId: string; serviceName: string }> = [];
  await useDashboardStore.getState().triggerRefresh({
    fetchHealth: async () => ({ healthSummaries: [], isLiveBackend: true }),
    fetchIncidents: async () => ({
      data: [resolvedInc, openInc, escalatedInc],
      isLiveBackend: true,
    }),
    fetchRootCauseAnalysis: async (incidentId = "", serviceName = "") => {
      rcaCalls.push({ incidentId, serviceName });
      return {
        data: makeRcaSession("rca-active-1", incidentId),
        isLiveBackend: true,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      };
    },
  });

  assert.deepStrictEqual(rcaCalls, [
    { incidentId: "INC-OPEN-ACTIVE", serviceName: "payment-gateway" },
  ]);
  assert.strictEqual(useDashboardStore.getState().liveAiSession?.id, "rca-active-1");
  assert.strictEqual(useDashboardStore.getState().liveAiSession?.incidentId, "INC-OPEN-ACTIVE");
  assert.strictEqual(useDashboardStore.getState().isRefreshing, false);

  // 6. RCA is not requested when all incidents are RESOLVED, and stale liveAiSession is cleared
  rcaCalls.length = 0;
  await useDashboardStore.getState().triggerRefresh({
    fetchHealth: async () => ({ healthSummaries: [], isLiveBackend: true }),
    fetchIncidents: async () => ({
      data: [resolvedInc],
      isLiveBackend: true,
    }),
    fetchRootCauseAnalysis: async (incidentId = "", serviceName = "") => {
      rcaCalls.push({ incidentId, serviceName });
      return {
        data: makeRcaSession("rca-should-not-run", incidentId),
        isLiveBackend: true,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      };
    },
  });

  assert.strictEqual(rcaCalls.length, 0);
  assert.strictEqual(useDashboardStore.getState().liveAiSession, null);
  assert.strictEqual(useDashboardStore.getState().isRefreshing, false);

  // 6b. RCA is not requested when no incidents exist
  useDashboardStore.setState({
    liveAiSession: makeRcaSession("rca-stale", "INC-STALE"),
  });
  await useDashboardStore.getState().triggerRefresh({
    fetchHealth: async () => ({ healthSummaries: [], isLiveBackend: true }),
    fetchIncidents: async () => ({ data: [], isLiveBackend: true }),
    fetchRootCauseAnalysis: async (incidentId = "", serviceName = "") => {
      rcaCalls.push({ incidentId, serviceName });
      return {
        data: makeRcaSession("rca-should-not-run", incidentId),
        isLiveBackend: true,
        aiProviderStatus: "LIVE_API_DETERMINISTIC",
      };
    },
  });

  assert.strictEqual(rcaCalls.length, 0);
  assert.strictEqual(useDashboardStore.getState().liveAiSession, null);

  // 7. Existing error handling and state cleanup remain correct when RCA/incidents reject
  useDashboardStore.setState({
    liveAiSession: makeRcaSession("rca-stale-2", "INC-STALE-2"),
  });
  await useDashboardStore.getState().triggerRefresh({
    fetchHealth: async () => {
      throw new Error("health unavailable");
    },
    fetchIncidents: async () => ({
      data: [openInc],
      isLiveBackend: true,
    }),
    fetchRootCauseAnalysis: async () => {
      throw new Error("AI unavailable");
    },
  });

  assert.strictEqual(useDashboardStore.getState().liveAiSession, null);
  assert.strictEqual(useDashboardStore.getState().isLiveBackend, true);
  assert.strictEqual(useDashboardStore.getState().isRefreshing, false);

  console.log("dashboard-store tests passed");
}

runDashboardStoreTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
