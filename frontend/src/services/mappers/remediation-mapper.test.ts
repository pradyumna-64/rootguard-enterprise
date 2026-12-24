import assert from "node:assert";
import type { UserProfile } from "@/lib/api-client";
import {
  applyExecutionRecordToPlan,
  getRetryEligibility,
  mapBackendRemediationToFrontend,
  type BackendExecutionRecordDTO,
} from "./remediation-mapper";

function runMapperTests() {
  // 1. Canonical execution status mappings
  const cases: Array<[string, string | undefined, string, string]> = [
    ["SUCCESS", "EXEC-1", "COMPLETED", "SUCCESS"],
    ["FAILED", "EXEC-2", "FAILED", "FAILED"],
    ["FAILED_ROLLBACK", "EXEC-3", "ROLLBACK_REQUIRED", "FAILED_ROLLBACK"],
    ["VERIFYING", "EXEC-4", "VERIFYING", "VERIFYING"],
    ["EXECUTING", "EXEC-5", "EXECUTION_SIMULATED", "EXECUTING"],
    ["PENDING", "EXEC-6", "PENDING", "PENDING"],
    ["QUEUED", "EXEC-7", "PENDING", "QUEUED"],
    ["MYSTERY_STATUS", "EXEC-8", "DRAFT", "MYSTERY_STATUS"],
  ];

  for (const [backendStatus, execId, expectedPlanStatus, expectedCanonical] of cases) {
    const mapped = mapBackendRemediationToFrontend({}, "INC-100", "checkout", {
      execution_id: execId,
      incident_id: "INC-100",
      status: backendStatus,
      current_step: 1,
      total_steps: 3,
      governance_status: "APPROVED",
    });
    assert.strictEqual(
      mapped.status,
      expectedPlanStatus,
      `Backend '${backendStatus}' must map to '${expectedPlanStatus}', got '${mapped.status}'`
    );
    assert.strictEqual(mapped.executionStatus, expectedCanonical);
  }

  // Missing execution with FAILED must not render READY_FOR_APPROVAL as active execution
  const failedApproved = mapBackendRemediationToFrontend({}, "INC-101", "payments", {
    execution_id: "EXEC-FAIL",
    incident_id: "INC-101",
    governance_request_id: "GOV-101",
    status: "FAILED",
    current_step: 2,
    total_steps: 3,
    governance_status: "APPROVED",
    retry_count: 1,
    max_retries: 3,
    last_error: "Verification timed out",
    verification_deadline_at: "2026-12-24T12:00:00Z",
  });
  assert.strictEqual(failedApproved.status, "FAILED");
  assert.strictEqual(failedApproved.retryCount, 1);
  assert.strictEqual(failedApproved.maxRetries, 3);
  assert.strictEqual(failedApproved.lastError, "Verification timed out");
  assert.strictEqual(failedApproved.verificationDeadlineAt, "2026-12-24T12:00:00Z");

  // 2. UNVERIFIED health verification status preserved explicitly
  const unverifiedPlan = mapBackendRemediationToFrontend({}, "INC-102", "payments", {
    execution_id: "EXEC-UNVER",
    incident_id: "INC-102",
    status: "FAILED",
    current_step: 3,
    total_steps: 3,
    health_verification_status: "UNVERIFIED",
    governance_status: "APPROVED",
  });
  assert.strictEqual(unverifiedPlan.status, "FAILED");
  assert.strictEqual(unverifiedPlan.healthVerificationStatus, "UNVERIFIED");
  assert.ok(unverifiedPlan.validationCriteria.every((c) => c.currentStatus === "UNVERIFIED"));

  // 3. Zero health_score_post preserved cleanly
  const zeroScorePlan = mapBackendRemediationToFrontend({}, "INC-103", "payments", {
    execution_id: "EXEC-ZERO",
    incident_id: "INC-103",
    status: "FAILED_ROLLBACK",
    current_step: 3,
    total_steps: 3,
    health_verification_status: "FAILED",
    health_score_post: 0,
  });
  assert.strictEqual(zeroScorePlan.healthScorePost, 0);
  assert.strictEqual(zeroScorePlan.status, "ROLLBACK_REQUIRED");

  // 4. Stale PASSED/RESOLVED must NEVER override active PENDING/EXECUTING/VERIFYING retry
  for (const activeStatus of ["PENDING", "QUEUED", "EXECUTING", "VERIFYING"]) {
    const staleOverrideCheck = mapBackendRemediationToFrontend({}, "INC-104", "payments", {
      execution_id: "EXEC-ACTIVE",
      incident_id: "INC-104",
      status: activeStatus,
      current_step: 0,
      total_steps: 3,
      health_verification_status: "PASSED",
      health_score_post: 98.5,
      incident_status: "RESOLVED",
      governance_status: "APPROVED",
    });
    assert.notStrictEqual(staleOverrideCheck.status, "COMPLETED");
    assert.strictEqual(staleOverrideCheck.healthScorePost, undefined);
    assert.ok(staleOverrideCheck.validationCriteria.every((c) => c.currentStatus === "PENDING"));
  }

  // 5 & 6. Retry eligibility: active-org permissions, superuser, and demo_viewer restriction
  const orgA = "11111111-1111-1111-1111-111111111111";
  const orgB = "22222222-2222-2222-2222-222222222222";
  const retryablePlan = failedApproved;

  const execOperator: UserProfile = {
    id: "u1",
    email: "op@example.com",
    is_superuser: false,
    memberships: [
      {
        id: "m1",
        organization_id: orgA,
        user_id: "u1",
        role: {
          id: "r1",
          name: "Operator",
          code: "operator",
          organization_id: orgA,
          permissions: [{ id: "p1", name: "Execute", code: "remediation:execute" }],
        },
      },
      {
        id: "m2",
        organization_id: orgB,
        user_id: "u1",
        role: {
          id: "r2",
          name: "Viewer",
          code: "viewer",
          organization_id: orgB,
          permissions: [{ id: "p2", name: "Read", code: "remediation:read" }],
        },
      },
    ],
  };

  assert.strictEqual(
    getRetryEligibility({ user: execOperator, activeOrgId: orgA, plan: retryablePlan }).eligible,
    true
  );
  // Org B lacks remediation:execute
  const orgBRes = getRetryEligibility({ user: execOperator, activeOrgId: orgB, plan: retryablePlan });
  assert.strictEqual(orgBRes.eligible, false);
  assert.ok(orgBRes.reason?.includes("remediation:execute"));

  // Non-demo superuser allowed even without org membership
  const cleanSuperuser: UserProfile = {
    id: "u-su",
    email: "su@example.com",
    is_superuser: true,
    memberships: [],
  };
  assert.strictEqual(
    getRetryEligibility({ user: cleanSuperuser, activeOrgId: orgB, plan: retryablePlan }).eligible,
    true
  );

  // Demo viewer restricted BEFORE superuser bypass, including mixed membership
  const demoSuperuser: UserProfile = {
    id: "u-demo",
    email: "demo@example.com",
    is_superuser: true,
    memberships: [
      {
        id: "m-owner",
        organization_id: orgA,
        user_id: "u-demo",
        role: { id: "ro", name: "Owner", code: "owner", organization_id: orgA },
      },
      {
        id: "m-demo",
        organization_id: orgB,
        user_id: "u-demo",
        role: { id: "rd", name: "Demo", code: "demo_viewer", organization_id: orgB },
      },
    ],
  };
  const demoRes = getRetryEligibility({ user: demoSuperuser, activeOrgId: orgA, plan: retryablePlan });
  assert.strictEqual(demoRes.eligible, false);
  assert.ok(demoRes.reason?.toLowerCase().includes("demo viewer"));

  // Exhausted retry & DUAL_PERSON governance blocks
  const exhaustedPlan = { ...retryablePlan, retryCount: 3, maxRetries: 3 };
  assert.strictEqual(
    getRetryEligibility({ user: execOperator, activeOrgId: orgA, plan: exhaustedPlan }).eligible,
    false
  );
  assert.strictEqual(
    getRetryEligibility({
      user: execOperator,
      activeOrgId: orgA,
      plan: retryablePlan,
      governanceSignOffLevel: "DUAL_PERSON",
    }).eligible,
    false
  );

  // 6b. Tightened governance eligibility: missing ID, missing status, PENDING, and REJECTED must all block retry
  const missingGovIdRes = getRetryEligibility({
    user: execOperator,
    activeOrgId: orgA,
    plan: { ...retryablePlan, governanceRequestId: undefined },
  });
  assert.strictEqual(missingGovIdRes.eligible, false);
  assert.ok(missingGovIdRes.reason?.toLowerCase().includes("missing"));

  const missingGovStatusRes = getRetryEligibility({
    user: execOperator,
    activeOrgId: orgA,
    plan: { ...retryablePlan, governanceStatus: undefined },
  });
  assert.strictEqual(missingGovStatusRes.eligible, false);
  assert.ok(missingGovStatusRes.reason?.includes("APPROVED"));

  const rejectedGovRes = getRetryEligibility({
    user: execOperator,
    activeOrgId: orgA,
    plan: { ...retryablePlan, governanceStatus: "REJECTED" },
  });
  assert.strictEqual(rejectedGovRes.eligible, false);
  assert.ok(rejectedGovRes.reason?.includes("REJECTED"));

  const pendingGovRes = getRetryEligibility({
    user: execOperator,
    activeOrgId: orgA,
    plan: { ...retryablePlan, governanceStatus: "PENDING" },
  });
  assert.strictEqual(pendingGovRes.eligible, false);

  // 6c. defaultActions fallback status alignment (no immediate_actions provided)
  const defaultActionCases: Array<[string, string | undefined, string]> = [
    ["SUCCESS", "EXEC-D1", "COMPLETED"],
    ["FAILED_ROLLBACK", "EXEC-D2", "ROLLBACK_REQUIRED"],
    ["FAILED", "EXEC-D3", "FAILED"],
    ["EXECUTING", "EXEC-D4", "EXECUTION_SIMULATED"],
    ["VERIFYING", "EXEC-D5", "EXECUTION_SIMULATED"],
    ["PENDING", "EXEC-D6", "EXECUTION_SIMULATED"],
    ["QUEUED", "EXEC-D7", "EXECUTION_SIMULATED"],
    ["APPROVED", undefined, "APPROVED"],
    ["NONE", undefined, "PENDING_APPROVAL"],
    ["REJECTED", undefined, "PENDING_APPROVAL"],
  ];
  for (const [execStatus, execId, expectedActionStatus] of defaultActionCases) {
    const planWithDefaults = mapBackendRemediationToFrontend({}, "INC-DEF", "payments", {
      execution_id: execId ?? null,
      incident_id: "INC-DEF",
      governance_request_id: "GOV-DEF",
      status: execStatus,
      current_step: 1,
      total_steps: 2,
      governance_status: execStatus === "REJECTED" ? "REJECTED" : execStatus === "NONE" ? undefined : "APPROVED",
    });
    assert.ok(
      planWithDefaults.actions.every((a) => a.status === expectedActionStatus),
      `defaultActions for status '${execStatus}' must be '${expectedActionStatus}', got '${planWithDefaults.actions[0]?.status}'`
    );
  }

  // 7. applyExecutionRecordToPlan resets stale verification metadata cleanly
  const retryRecord: BackendExecutionRecordDTO = {
    id: "EXEC-FAIL",
    organization_id: orgA,
    incident_id: "INC-101",
    remediation_plan_id: retryablePlan.id,
    governance_request_id: "GOV-1",
    status: "PENDING",
    current_step: 0,
    total_steps: 3,
    health_verification_status: null,
    health_score_post: null,
    verification_started_at: null,
    verification_deadline_at: null,
    started_at: null,
    completed_at: null,
    last_error: null,
    retry_count: 2,
    max_retries: 3,
  };
  const retriedPlan = applyExecutionRecordToPlan(
    { ...zeroScorePlan, governanceStatus: "APPROVED" },
    retryRecord
  );
  assert.strictEqual(retriedPlan.status, "PENDING");
  assert.strictEqual(retriedPlan.executionStatus, "PENDING");
  assert.strictEqual(retriedPlan.retryCount, 2);
  assert.strictEqual(retriedPlan.healthVerificationStatus, undefined);
  assert.strictEqual(retriedPlan.healthScorePost, undefined);
  assert.strictEqual(retriedPlan.verificationDeadlineAt, undefined);
  assert.strictEqual(retriedPlan.lastError, undefined);

  // 8. applyExecutionRecordToPlan scrubs stale verification fields on active states and keeps 0 on terminal states
  const activeStaleRecord: BackendExecutionRecordDTO = {
    ...retryRecord,
    status: "EXECUTING",
    health_verification_status: "PASSED",
    health_score_post: 99.5,
  };
  const scrubbedExecuting = applyExecutionRecordToPlan(
    { ...zeroScorePlan, governanceStatus: "APPROVED" },
    activeStaleRecord
  );
  assert.strictEqual(scrubbedExecuting.healthScorePost, undefined);
  assert.strictEqual(scrubbedExecuting.healthVerificationStatus, undefined);
  assert.ok(scrubbedExecuting.validationCriteria.every((c) => c.currentStatus === "PENDING"));

  const scrubbedVerifying = applyExecutionRecordToPlan(
    { ...zeroScorePlan, governanceStatus: "APPROVED" },
    { ...activeStaleRecord, status: "VERIFYING" }
  );
  assert.strictEqual(scrubbedVerifying.healthScorePost, undefined);
  assert.strictEqual(scrubbedVerifying.healthVerificationStatus, "PENDING");
  assert.ok(scrubbedVerifying.validationCriteria.every((c) => c.currentStatus === "PENDING"));

  const appliedZeroScore = applyExecutionRecordToPlan(
    { ...zeroScorePlan, governanceStatus: "APPROVED" },
    {
      ...retryRecord,
      status: "FAILED_ROLLBACK",
      health_verification_status: "FAILED",
      health_score_post: 0,
    }
  );
  assert.strictEqual(appliedZeroScore.healthScorePost, 0);
  assert.strictEqual(appliedZeroScore.healthVerificationStatus, "FAILED");
  assert.strictEqual(appliedZeroScore.status, "ROLLBACK_REQUIRED");
  assert.ok(appliedZeroScore.actions.every((a) => a.status === "ROLLBACK_REQUIRED"));

  // 9. applyExecutionRecordToPlan action statuses match defaultActions cleanly (never temporary APPROVED on FAILED/PENDING)
  const appliedActionCases: Array<[string, string | undefined, string, string | undefined]> = [
    ["SUCCESS", "EXEC-A1", "COMPLETED", "APPROVED"],
    ["FAILED_ROLLBACK", "EXEC-A2", "ROLLBACK_REQUIRED", "APPROVED"],
    ["FAILED", "EXEC-A3", "FAILED", "APPROVED"],
    ["PENDING", "EXEC-A4", "EXECUTION_SIMULATED", "APPROVED"],
    ["QUEUED", "EXEC-A5", "EXECUTION_SIMULATED", "APPROVED"],
    ["EXECUTING", "EXEC-A6", "EXECUTION_SIMULATED", "APPROVED"],
    ["VERIFYING", "EXEC-A7", "EXECUTION_SIMULATED", "APPROVED"],
    ["APPROVED", "", "APPROVED", "APPROVED"],
    ["REJECTED", "", "PENDING_APPROVAL", "REJECTED"],
  ];
  for (const [execStatus, execId, expectedActionStatus, govStatus] of appliedActionCases) {
    const basePlan = { ...zeroScorePlan, governanceStatus: govStatus };
    const updated = applyExecutionRecordToPlan(basePlan, {
      ...retryRecord,
      id: execId ?? "",
      status: execStatus,
    });
    assert.ok(
      updated.actions.every((a) => a.status === expectedActionStatus),
      `applyExecutionRecordToPlan for '${execStatus}' must set action status '${expectedActionStatus}', got '${updated.actions[0]?.status}'`
    );
  }

  console.log("ALL remediation-mapper regression assertions PASSED.");
}

runMapperTests();
