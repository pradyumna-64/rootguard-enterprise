/**
 * Frontend API URL Normalization & Endpoint Builder Unit Tests (Phase 1B)
 */

import assert from "node:assert/strict";
import { buildApiUrl, normalizeApiBaseUrl } from "./api";

function runApiConfigTests(): void {
  // 1. Default behavior: same-origin in production, localhost in development
  assert.equal(normalizeApiBaseUrl(undefined, false), "http://localhost:8000/api/v1");
  assert.equal(normalizeApiBaseUrl("", false), "http://localhost:8000/api/v1");
  assert.equal(normalizeApiBaseUrl(undefined, true), "/api/v1");
  assert.equal(normalizeApiBaseUrl("   ", true), "/api/v1");

  // 2. Trailing slashes and prefix normalization
  assert.equal(normalizeApiBaseUrl("/", true), "/api/v1");
  assert.equal(normalizeApiBaseUrl("/api/v1", true), "/api/v1");
  assert.equal(normalizeApiBaseUrl("/api/v1/", true), "/api/v1");
  assert.equal(normalizeApiBaseUrl("/api/v1///", true), "/api/v1");
  assert.equal(normalizeApiBaseUrl("http://localhost:8000", false), "http://localhost:8000/api/v1");
  assert.equal(normalizeApiBaseUrl("http://localhost:8000/", false), "http://localhost:8000/api/v1");
  assert.equal(
    normalizeApiBaseUrl("https://ops.example.com/api/v1/", true),
    "https://ops.example.com/api/v1"
  );

  // 3. Prevents duplicate /api/v1/api/v1 in configured base or joined endpoints
  assert.equal(
    normalizeApiBaseUrl("https://ops.example.com/api/v1/api/v1/", true),
    "https://ops.example.com/api/v1"
  );
  assert.equal(buildApiUrl("/telemetry/ingest", "/api/v1"), "/api/v1/telemetry/ingest");
  assert.equal(buildApiUrl("/api/v1/telemetry/ingest", "/api/v1"), "/api/v1/telemetry/ingest");
  assert.equal(
    buildApiUrl("/api/v1/api/v1/telemetry/ingest", "http://localhost:8000/api/v1/"),
    "http://localhost:8000/api/v1/telemetry/ingest"
  );
  assert.equal(
    buildApiUrl("auth/login", "http://localhost:8000"),
    "http://localhost:8000/api/v1/auth/login"
  );
  assert.equal(buildApiUrl("/api/v1", "/api/v1"), "/api/v1");

  console.log("All Phase 1B API configuration tests passed.");
}

runApiConfigTests();
