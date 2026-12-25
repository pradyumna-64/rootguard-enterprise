import assert from "node:assert";
import { filterActiveIncidents } from "./IncidentsFeedCard";

function runIncidentsFeedCardTests() {
  const sampleIncidents = [
    {
      id: "INC-RESOLVED-1",
      title: "Historical Resolved Incident",
      service: "checkout-api",
      environment: "production",
      severity: "CRITICAL",
      status: "RESOLVED",
      timestamp: "2026-11-14T15:13:19Z",
      impactedSla: "99.9%",
    },
    {
      id: "INC-OPEN-1",
      title: "Active Open Production Incident",
      service: "payment-gateway",
      environment: "production",
      severity: "CRITICAL",
      status: "OPEN",
      timestamp: "2026-11-20T17:33:33Z",
      impactedSla: "99.95%",
    },
    {
      id: "INC-OPEN-2",
      title: "Active Open Staging Incident",
      service: "auth-service",
      environment: "staging",
      severity: "HIGH",
      status: "OPEN",
      timestamp: "2026-11-20T17:37:26Z",
      impactedSla: "99.9%",
    },
    {
      id: "INC-ESCALATED-1",
      title: "Escalated Manual Intervention Incident",
      service: "orders-service",
      environment: "production",
      severity: "CRITICAL",
      status: "ESCALATED_MANUAL_INTERVENTION",
      timestamp: "2026-11-22T10:00:00Z",
      impactedSla: "99.9%",
    },
  ];

  // 1-3. RESOLVED excluded, OPEN and ESCALATED_MANUAL_INTERVENTION remain visible under "all"
  const allActive = filterActiveIncidents(sampleIncidents, "all");
  assert.strictEqual(allActive.length, 3);
  assert.deepStrictEqual(
    allActive.map((i) => i.id),
    ["INC-OPEN-1", "INC-OPEN-2", "INC-ESCALATED-1"]
  );
  assert.strictEqual(
    allActive.some((i) => i.status === "RESOLVED"),
    false
  );

  // 4. Environment filtering still works while keeping RESOLVED excluded
  const prodActive = filterActiveIncidents(sampleIncidents, "production");
  assert.strictEqual(prodActive.length, 2);
  assert.deepStrictEqual(
    prodActive.map((i) => i.id),
    ["INC-OPEN-1", "INC-ESCALATED-1"]
  );

  const stagingActive = filterActiveIncidents(sampleIncidents, "staging");
  assert.strictEqual(stagingActive.length, 1);
  assert.deepStrictEqual(
    stagingActive.map((i) => i.id),
    ["INC-OPEN-2"]
  );

  console.log("IncidentsFeedCard tests passed");
}

runIncidentsFeedCardTests();
