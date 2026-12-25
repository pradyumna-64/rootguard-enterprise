import { mapBackendIncidentToFrontend, type BackendIncidentResponse } from "./incident-mapper";

function runIncidentMapperTests() {
  console.log("Running Incident Lifecycle Status Consistency Tests (P1.7A)...");

  // Test 1: Target demonstration incident INC-20261112-431C45ADF539454F preserves OPEN status
  const targetIncidentPayload: BackendIncidentResponse = {
    id: "INC-20261112-431C45ADF539454F",
    title: "Critical latency degradation on real-checkout-service",
    service_name: "real-checkout-service",
    severity: "CRITICAL",
    status: "OPEN",
    p99_latency_ms: 3400.0,
    error_rate: 100.0,
    created_at: "2026-11-12T10:30:00.000Z",
  };

  const mappedTarget = mapBackendIncidentToFrontend(targetIncidentPayload);
  if (mappedTarget.status !== "OPEN") {
    throw new Error(
      `[FAIL] Test 1: Expected target incident status 'OPEN', but got '${mappedTarget.status}'. (Regression: mapped to INVESTIGATING)`
    );
  }
  if (mappedTarget.id !== "INC-20261112-431C45ADF539454F") {
    throw new Error(`[FAIL] Test 1: Expected id INC-20261112-431C45ADF539454F, got ${mappedTarget.id}`);
  }
  if (mappedTarget.service !== "real-checkout-service") {
    throw new Error(`[FAIL] Test 1: Expected service real-checkout-service, got ${mappedTarget.service}`);
  }
  console.log("✓ Test 1: Target demonstration incident INC-20261112-431C45ADF539454F correctly maps to 'OPEN'");

  // Test 2: Standard raw status "OPEN" maps to "OPEN"
  const openPayload: BackendIncidentResponse = {
    id: "INC-TEST-OPEN",
    status: "OPEN",
    service_name: "auth-service",
  };
  const mappedOpen = mapBackendIncidentToFrontend(openPayload);
  if (mappedOpen.status !== "OPEN") {
    throw new Error(`[FAIL] Test 2: Expected status 'OPEN', got '${mappedOpen.status}'`);
  }
  console.log("✓ Test 2: Standard backend 'OPEN' status maps cleanly to 'OPEN'");

  // Test 3: Default when status field is omitted defaults to "OPEN" (authoritative initial lifecycle state)
  const omittedStatusPayload: BackendIncidentResponse = {
    id: "INC-TEST-NO-STATUS",
    service_name: "payment-gateway",
  };
  const mappedOmitted = mapBackendIncidentToFrontend(omittedStatusPayload);
  if (mappedOmitted.status !== "OPEN") {
    throw new Error(`[FAIL] Test 3: Expected default status 'OPEN', got '${mappedOmitted.status}'`);
  }
  console.log("✓ Test 3: Omitted status defaults to 'OPEN'");

  // Test 4: Legitimate lifecycle status "INVESTIGATING" is preserved
  const investigatingPayload: BackendIncidentResponse = {
    id: "INC-TEST-INVESTIGATING",
    status: "INVESTIGATING",
  };
  const mappedInvestigating = mapBackendIncidentToFrontend(investigatingPayload);
  if (mappedInvestigating.status !== "INVESTIGATING") {
    throw new Error(`[FAIL] Test 4: Expected 'INVESTIGATING', got '${mappedInvestigating.status}'`);
  }
  console.log("✓ Test 4: Legitimate 'INVESTIGATING' status is preserved");

  // Test 5: Legitimate lifecycle status "IDENTIFIED" is preserved
  const identifiedPayload: BackendIncidentResponse = {
    id: "INC-TEST-IDENTIFIED",
    status: "IDENTIFIED",
  };
  const mappedIdentified = mapBackendIncidentToFrontend(identifiedPayload);
  if (mappedIdentified.status !== "IDENTIFIED") {
    throw new Error(`[FAIL] Test 5: Expected 'IDENTIFIED', got '${mappedIdentified.status}'`);
  }
  console.log("✓ Test 5: Legitimate 'IDENTIFIED' status is preserved");

  // Test 6: Backend execution statuses map to "REMEDIATING"
  const remediatingPayload: BackendIncidentResponse = {
    id: "INC-TEST-REMEDIATING",
    status: "REMEDIATING",
  };
  const execRemediatingPayload: BackendIncidentResponse = {
    id: "INC-TEST-EXEC-REMEDIATING",
    status: "EXECUTING_REMEDIATION",
  };
  if (mapBackendIncidentToFrontend(remediatingPayload).status !== "REMEDIATING") {
    throw new Error(`[FAIL] Test 6: Expected 'REMEDIATING'`);
  }
  if (mapBackendIncidentToFrontend(execRemediatingPayload).status !== "REMEDIATING") {
    throw new Error(`[FAIL] Test 6: Expected 'EXECUTING_REMEDIATION' to map to 'REMEDIATING'`);
  }
  console.log("✓ Test 6: 'REMEDIATING' and 'EXECUTING_REMEDIATION' map correctly");

  // Test 7: Legitimate lifecycle status "VERIFYING" is preserved
  const verifyingPayload: BackendIncidentResponse = {
    id: "INC-TEST-VERIFYING",
    status: "VERIFYING",
  };
  const mappedVerifying = mapBackendIncidentToFrontend(verifyingPayload);
  if (mappedVerifying.status !== "VERIFYING") {
    throw new Error(`[FAIL] Test 7: Expected 'VERIFYING', got '${mappedVerifying.status}'`);
  }
  console.log("✓ Test 7: Legitimate 'VERIFYING' status is preserved");

  // Test 8: Legitimate lifecycle status "RESOLVED" is preserved
  const resolvedPayload: BackendIncidentResponse = {
    id: "INC-TEST-RESOLVED",
    status: "RESOLVED",
  };
  const mappedResolved = mapBackendIncidentToFrontend(resolvedPayload);
  if (mappedResolved.status !== "RESOLVED") {
    throw new Error(`[FAIL] Test 8: Expected 'RESOLVED', got '${mappedResolved.status}'`);
  }
  console.log("✓ Test 8: Legitimate 'RESOLVED' status is preserved");

  // Test 9: Legitimate lifecycle status "ESCALATED_MANUAL_INTERVENTION" is preserved
  const escalatedPayload: BackendIncidentResponse = {
    id: "INC-TEST-ESCALATED",
    status: "ESCALATED_MANUAL_INTERVENTION",
  };
  const mappedEscalated = mapBackendIncidentToFrontend(escalatedPayload);
  if (mappedEscalated.status !== "ESCALATED_MANUAL_INTERVENTION") {
    throw new Error(`[FAIL] Test 9: Expected 'ESCALATED_MANUAL_INTERVENTION', got '${mappedEscalated.status}'`);
  }
  console.log("✓ Test 9: Legitimate 'ESCALATED_MANUAL_INTERVENTION' status is preserved");

  // Phase 1.11B Severity Mapping Tests
  console.log("\nRunning Incident Severity Mapping Tests (Phase 1.11B)...");

  // Test 10: WARNING severity mapping
  const warningPayload: BackendIncidentResponse = { id: "INC-TEST-WARN", severity: "WARNING" };
  if (mapBackendIncidentToFrontend(warningPayload).severity !== "WARNING") {
    throw new Error(`[FAIL] Test 10: Expected 'WARNING', got '${mapBackendIncidentToFrontend(warningPayload).severity}'`);
  }
  console.log("✓ Test 10: 'WARNING' maps directly to 'WARNING'");

  // Test 11: IncidentSeverity.WARNING prefix mapping
  const enumWarningPayload: BackendIncidentResponse = { id: "INC-TEST-ENUM-WARN", severity: "IncidentSeverity.WARNING" };
  if (mapBackendIncidentToFrontend(enumWarningPayload).severity !== "WARNING") {
    throw new Error(`[FAIL] Test 11: Expected 'WARNING', got '${mapBackendIncidentToFrontend(enumWarningPayload).severity}'`);
  }
  console.log("✓ Test 11: 'IncidentSeverity.WARNING' maps to 'WARNING'");

  // Test 12: CRITICAL severity mapping
  const criticalPayload: BackendIncidentResponse = { id: "INC-TEST-CRIT", severity: "CRITICAL" };
  if (mapBackendIncidentToFrontend(criticalPayload).severity !== "CRITICAL") {
    throw new Error(`[FAIL] Test 12: Expected 'CRITICAL', got '${mapBackendIncidentToFrontend(criticalPayload).severity}'`);
  }
  console.log("✓ Test 12: 'CRITICAL' maps to 'CRITICAL'");

  // Test 13: HIGH severity mapping
  const highPayload: BackendIncidentResponse = { id: "INC-TEST-HIGH", severity: "HIGH" };
  if (mapBackendIncidentToFrontend(highPayload).severity !== "HIGH") {
    throw new Error(`[FAIL] Test 13: Expected 'HIGH', got '${mapBackendIncidentToFrontend(highPayload).severity}'`);
  }
  console.log("✓ Test 13: 'HIGH' maps to 'HIGH'");

  // Test 14: MEDIUM severity mapping
  const mediumPayload: BackendIncidentResponse = { id: "INC-TEST-MED", severity: "MEDIUM" };
  if (mapBackendIncidentToFrontend(mediumPayload).severity !== "MEDIUM") {
    throw new Error(`[FAIL] Test 14: Expected 'MEDIUM', got '${mapBackendIncidentToFrontend(mediumPayload).severity}'`);
  }
  console.log("✓ Test 14: 'MEDIUM' maps to 'MEDIUM'");

  // Test 15: LOW severity mapping
  const lowPayload: BackendIncidentResponse = { id: "INC-TEST-LOW", severity: "LOW" };
  if (mapBackendIncidentToFrontend(lowPayload).severity !== "LOW") {
    throw new Error(`[FAIL] Test 15: Expected 'LOW', got '${mapBackendIncidentToFrontend(lowPayload).severity}'`);
  }
  console.log("✓ Test 15: 'LOW' maps to 'LOW'");

  // Test 16: Case-insensitivity ("warning", "incidentseverity.warning")
  const lowercaseWarnPayload: BackendIncidentResponse = { id: "INC-TEST-LC-WARN", severity: "warning" };
  if (mapBackendIncidentToFrontend(lowercaseWarnPayload).severity !== "WARNING") {
    throw new Error(`[FAIL] Test 16: Expected 'WARNING' for lowercase 'warning', got '${mapBackendIncidentToFrontend(lowercaseWarnPayload).severity}'`);
  }
  const mixedCaseEnumWarnPayload: BackendIncidentResponse = { id: "INC-TEST-MC-WARN", severity: "incidentseverity.warning" };
  if (mapBackendIncidentToFrontend(mixedCaseEnumWarnPayload).severity !== "WARNING") {
    throw new Error(`[FAIL] Test 16: Expected 'WARNING' for 'incidentseverity.warning', got '${mapBackendIncidentToFrontend(mixedCaseEnumWarnPayload).severity}'`);
  }
  console.log("✓ Test 16: Case-insensitive 'warning' and 'incidentseverity.warning' map to 'WARNING'");

  // Test 17: Unknown severity falls through to MEDIUM (not HIGH)
  const unknownSevPayload: BackendIncidentResponse = { id: "INC-TEST-UNKNOWN", severity: "UNKNOWN_CUSTOM" };
  if (mapBackendIncidentToFrontend(unknownSevPayload).severity !== "MEDIUM") {
    throw new Error(`[FAIL] Test 17: Expected 'MEDIUM' fallback, got '${mapBackendIncidentToFrontend(unknownSevPayload).severity}'`);
  }
  console.log("✓ Test 17: Unknown severity safely falls through to 'MEDIUM' instead of 'HIGH'");

  console.log("\nAll 17 tests (Lifecycle Status & Severity Mapping) passed successfully!");
}

runIncidentMapperTests();

