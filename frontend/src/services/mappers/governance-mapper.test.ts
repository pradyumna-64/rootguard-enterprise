import assert from "node:assert";
import {
  normalizeSignOffLevel,
  mapBackendGovernanceToFrontend,
  type BackendApprovalRequestDTO,
  type BackendAuditEventDTO,
} from "./governance-mapper";

// Test suite for governance sign-off level normalization and mapping
function testNormalizeSignOffLevel() {
  console.log("Running normalizeSignOffLevel tests...");

  // Exact standard roles
  assert.strictEqual(normalizeSignOffLevel("TEAM_LEAD"), "TEAM_LEAD");
  assert.strictEqual(normalizeSignOffLevel("DIRECTOR"), "DIRECTOR");
  assert.strictEqual(normalizeSignOffLevel("SENIOR_SRE"), "SENIOR_SRE");
  assert.strictEqual(normalizeSignOffLevel("SRE_LEAD"), "SRE_LEAD");
  assert.strictEqual(normalizeSignOffLevel("SRE_MANAGER"), "SRE_MANAGER");
  assert.strictEqual(normalizeSignOffLevel("EXECUTIVE"), "EXECUTIVE");
  assert.strictEqual(normalizeSignOffLevel("AUTOMATED"), "AUTOMATED");
  assert.strictEqual(normalizeSignOffLevel("SECOPS_LEAD"), "SECOPS_LEAD");
  assert.strictEqual(normalizeSignOffLevel("DUAL_PERSON"), "DUAL_PERSON");
  assert.strictEqual(normalizeSignOffLevel("VP_SIGN_OFF"), "VP_SIGN_OFF");

  // Case insensitivity & trimming
  assert.strictEqual(normalizeSignOffLevel("team_lead"), "TEAM_LEAD");
  assert.strictEqual(normalizeSignOffLevel("Director"), "DIRECTOR");
  assert.strictEqual(normalizeSignOffLevel("  team_lead  "), "TEAM_LEAD");
  assert.strictEqual(normalizeSignOffLevel("\nsenior_sre\t"), "SENIOR_SRE");

  // Enum prefix stripping
  assert.strictEqual(normalizeSignOffLevel("SignOffLevel.TEAM_LEAD"), "TEAM_LEAD");
  assert.strictEqual(normalizeSignOffLevel("ApprovalLevel.DIRECTOR"), "DIRECTOR");
  assert.strictEqual(normalizeSignOffLevel("sign_off_level.team_lead"), "TEAM_LEAD");
  assert.strictEqual(normalizeSignOffLevel("RecommendedEscalationLevel.DIRECTOR"), "DIRECTOR");

  // NONE maps to AUTOMATED
  assert.strictEqual(normalizeSignOffLevel("NONE"), "AUTOMATED");
  assert.strictEqual(normalizeSignOffLevel("none"), "AUTOMATED");

  // Missing, null, empty, or invalid fallback to UNKNOWN (NEVER hardcode SRE_LEAD)
  assert.strictEqual(normalizeSignOffLevel(""), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel("   "), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel(null), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel(undefined), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel("UNKNOWN"), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel("INVALID_ROLE"), "UNKNOWN");
  assert.strictEqual(normalizeSignOffLevel("BOGUS_PERMISSION"), "UNKNOWN");

  console.log("✔ normalizeSignOffLevel passed all assertions.");
}

function testMapBackendGovernanceToFrontend() {
  console.log("Running mapBackendGovernanceToFrontend tests...");

  const rawRequests: BackendApprovalRequestDTO[] = [
    {
      id: "REQ-APP-20261122-857A7123B2234224",
      incident_id: "INC-20261122-857A7123B2234224",
      service_name: "checkout",
      action_title: "Enable Ingress Rate Limiting on checkout",
      risk_level: "LOW",
      sign_off_level: "TEAM_LEAD",
      status: "PENDING",
      created_at: "2026-11-22T14:14:48Z",
    },
    {
      id: "REQ-APP-20261120-D894479CB48E4550",
      incident_id: "INC-20261120-D894479CB48E4550",
      service_name: "inventory",
      action_title: "Scale replicas for inventory",
      risk_level: "CRITICAL",
      sign_off_level: "DIRECTOR",
      status: "PENDING",
      created_at: "2026-11-20T17:39:36Z",
    },
    {
      id: "REQ-APP-TEST-ENUM-PREFIX",
      incident_id: "INC-TEST-01",
      service_name: "payments",
      action_title: "Rollback deployment",
      risk_level: "HIGH",
      sign_off_level: "SignOffLevel.SENIOR_SRE",
      status: "PENDING",
      created_at: "2026-11-21T10:00:00Z",
    },
    {
      id: "REQ-APP-TEST-MISSING-LEVEL",
      incident_id: "INC-TEST-02",
      service_name: "orders",
      action_title: "Clear cache",
      risk_level: "LOW",
      sign_off_level: undefined,
      status: "PENDING",
      created_at: "2026-11-21T09:00:00Z",
    },
  ];

  const rawEvents: BackendAuditEventDTO[] = [
    {
      id: "AUD-01",
      event_type: "POLICY_EVALUATED",
      incident_id: "INC-20261122-857A7123B2234224",
      actor: "RootGuard Policy Engine",
      description: "Policy evaluated successfully",
      timestamp: "2026-11-22T14:14:49Z",
    },
  ];

  const { approvalRequests, auditEvents } = mapBackendGovernanceToFrontend(rawRequests, rawEvents);

  assert.strictEqual(approvalRequests.length, 4);
  assert.strictEqual(auditEvents.length, 1);

  // Check REQ-APP-20261122-857A7123B2234224
  const targetReq = approvalRequests.find((r) => r.id === "REQ-APP-20261122-857A7123B2234224");
  assert(targetReq, "Target request should be present");
  assert.strictEqual(targetReq.requiredRole, "TEAM_LEAD", "Must map to TEAM_LEAD, NOT SRE_LEAD");
  assert.strictEqual(targetReq.serviceName, "checkout");
  assert.strictEqual(targetReq.riskLevel, "LOW");

  // Check REQ-APP-20261120-D894479CB48E4550
  const directorReq = approvalRequests.find((r) => r.id === "REQ-APP-20261120-D894479CB48E4550");
  assert(directorReq, "Director request should be present");
  assert.strictEqual(directorReq.requiredRole, "DIRECTOR", "Must map to DIRECTOR, NOT SRE_LEAD");

  // Check Enum prefix request
  const prefixReq = approvalRequests.find((r) => r.id === "REQ-APP-TEST-ENUM-PREFIX");
  assert(prefixReq, "Prefix request should be present");
  assert.strictEqual(prefixReq.requiredRole, "SENIOR_SRE", "Must strip prefix and map to SENIOR_SRE");

  // Check Missing sign_off_level request
  const missingReq = approvalRequests.find((r) => r.id === "REQ-APP-TEST-MISSING-LEVEL");
  assert(missingReq, "Missing request should be present");
  assert.strictEqual(missingReq.requiredRole, "UNKNOWN", "Missing sign_off_level must fall back to UNKNOWN, NOT SRE_LEAD");

  console.log("✔ mapBackendGovernanceToFrontend passed all assertions.");
}

function runAll() {
  testNormalizeSignOffLevel();
  testMapBackendGovernanceToFrontend();
  console.log("All governance mapper tests passed successfully!");
}

runAll();
