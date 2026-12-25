/**
 * Multi-Tenant Organization Context Adapter Utilities Unit Tests (DEF-UI-001)
 */

import {
  ACTIVE_ORG_STORAGE_KEY,
  getActiveOrganizationId,
  withOrganizationContext,
} from "./adapter-utils";

class MockLocalStorage {
  private store: Record<string, string> = {};

  getItem(key: string): string | null {
    return this.store[key] ?? null;
  }

  setItem(key: string, value: string): void {
    this.store[key] = String(value);
  }

  removeItem(key: string): void {
    delete this.store[key];
  }

  clear(): void {
    this.store = {};
  }
}

function runTests() {
  console.log("Running Multi-Tenant Organization Context tests (DEF-UI-001)...");

  // Setup mock localStorage on global window
  const mockStorage = new MockLocalStorage();
  (globalThis as any).window = { localStorage: mockStorage };
  (globalThis as any).localStorage = mockStorage;

  try {
    // -------------------------------------------------------------
    // Test 1: Missing organization context does not guess or append arbitrary ID
    // -------------------------------------------------------------
    mockStorage.clear();
    const urlWithoutOrg = withOrganizationContext("/api/v1/telemetry/live-health");
    if (urlWithoutOrg !== "/api/v1/telemetry/live-health") {
      throw new Error(`Expected unmutated URL when context missing, got: ${urlWithoutOrg}`);
    }
    if (getActiveOrganizationId() !== null) {
      throw new Error("Expected null active org when storage empty");
    }
    console.log("✓ Test 1: Missing organization context safely handled without guessing");

    // -------------------------------------------------------------
    // Test 2: Active organization from storage is correctly appended
    // -------------------------------------------------------------
    const targetOrg = "a5116d0d-cde3-4916-bb52-edab12a91a38";
    mockStorage.setItem(ACTIVE_ORG_STORAGE_KEY, targetOrg);

    const healthUrl = withOrganizationContext("/telemetry/live-health");
    if (healthUrl !== `/telemetry/live-health?organization_id=${targetOrg}`) {
      throw new Error(`Unexpected healthUrl: ${healthUrl}`);
    }
    console.log("✓ Test 2: Active organization ID from storage appended to parameter-less endpoints");

    // -------------------------------------------------------------
    // Test 3: Existing query parameters are strictly preserved
    // -------------------------------------------------------------
    const eventsUrl = withOrganizationContext("/telemetry/events?limit=150");
    if (eventsUrl !== `/telemetry/events?limit=150&organization_id=${targetOrg}`) {
      throw new Error(`Unexpected eventsUrl: ${eventsUrl}`);
    }

    const guardrailsUrl = withOrganizationContext("/guardrails?status=ACTIVE");
    if (guardrailsUrl !== `/guardrails?status=ACTIVE&organization_id=${targetOrg}`) {
      throw new Error(`Unexpected guardrailsUrl: ${guardrailsUrl}`);
    }
    console.log("✓ Test 3: Existing query parameters preserved without corruption");

    // -------------------------------------------------------------
    // Test 4: Switching organizations changes the ID used by subsequent requests
    // -------------------------------------------------------------
    const switchedOrg = "b7227e1e-dfe4-4027-a608-feb023b02b49";
    mockStorage.setItem(ACTIVE_ORG_STORAGE_KEY, switchedOrg);

    const switchedHealthUrl = withOrganizationContext("/telemetry/live-health");
    if (switchedHealthUrl !== `/telemetry/live-health?organization_id=${switchedOrg}`) {
      throw new Error(`Expected switched org ${switchedOrg}, got: ${switchedHealthUrl}`);
    }
    console.log("✓ Test 4: Organization switching updates subsequent requests dynamically");

    // -------------------------------------------------------------
    // Test 5: Explicit organization parameter overrides stored context
    // -------------------------------------------------------------
    const explicitOrg = "explicit-org-9999";
    const explicitUrl = withOrganizationContext("/slos", explicitOrg);
    if (explicitUrl !== `/slos?organization_id=${explicitOrg}`) {
      throw new Error(`Expected explicit org override, got: ${explicitUrl}`);
    }
    console.log("✓ Test 5: Explicit organization parameter overrides storage context");

    // -------------------------------------------------------------
    // Test 6: Idempotent URL construction avoids duplicate organization_id
    // -------------------------------------------------------------
    const preExistingOrgUrl = "/guardrails?organization_id=pre-existing-tenant&status=ACTIVE";
    const idempotencyResult = withOrganizationContext(preExistingOrgUrl);
    if (idempotencyResult !== preExistingOrgUrl) {
      throw new Error(`Expected pre-existing organization_id to be preserved without duplication, got: ${idempotencyResult}`);
    }
    console.log("✓ Test 6: Idempotency check prevents duplicate or conflicting organization_id");

    // -------------------------------------------------------------
    // Test 7: URL Hash fragments are cleanly preserved
    // -------------------------------------------------------------
    const hashUrl = withOrganizationContext("/telemetry/live-health#latency-section");
    if (hashUrl !== `/telemetry/live-health?organization_id=${switchedOrg}#latency-section`) {
      throw new Error(`Expected hash preservation, got: ${hashUrl}`);
    }
    console.log("✓ Test 7: Hash fragments preserved");

    console.log("\nAll Multi-Tenant Organization Context tests passed successfully!");
  } finally {
    delete (globalThis as any).window;
    delete (globalThis as any).localStorage;
  }
}

runTests();
