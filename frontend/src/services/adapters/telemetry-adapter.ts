import { apiClient } from "@/lib/api-client";
import { withOrganizationContext } from "./adapter-utils";

export interface ServiceHealthSummary {
  service_name: string;
  health_score: number;
  status: "HEALTHY" | "DEGRADED" | "CRITICAL";
  p99_latency_ms: number;
  error_rate: number;
}

export interface TelemetryAdapterResult {
  isLiveBackend: boolean;
  healthSummaries: ServiceHealthSummary[];
}

export async function fetchLiveTelemetryHealthFromAdapter(
  explicitOrgId?: string
): Promise<TelemetryAdapterResult> {
  try {
    const endpoint = withOrganizationContext("/telemetry/live-health", explicitOrgId);
    const data = await apiClient.get<ServiceHealthSummary[]>(endpoint);
    return {
      isLiveBackend: true,
      healthSummaries: data || [],
    };
  } catch (err) {
    return {
      isLiveBackend: false,
      healthSummaries: [],
    };
  }
}

export interface DemoSeedResponse {
  status: string;
  is_seeded: boolean;
  organization_id: string;
  project_id: string;
  environment_id: string;
  service_id: string;
  service_name: string;
  business_flow_id: string;
  source_id: string;
  slo_id: string;
  topology_connections_count: number;
}

export async function seedDemoEnvironment(): Promise<DemoSeedResponse> {
  return await apiClient.post<DemoSeedResponse>("/demo/seed", {}, {
    headers: { "X-Demo-Mode": "true" },
  });
}

export async function triggerOutageTelemetry(seedData: DemoSeedResponse): Promise<any> {
  return await apiClient.post("/telemetry/ingest", {
    source_id: seedData.source_id,
    service_id: seedData.service_id,
    business_flow_id: seedData.business_flow_id,
    event_type: "METRIC",
    metric_name: "latency",
    latency_ms: 2580.0,
    error_count: 24,
    status_code: 500,
  });
}

export interface TelemetryEventDTO {
  id: string;
  organization_id: string;
  source_id: string;
  service_id?: string;
  business_flow_id?: string;
  event_type: string;
  metric_name?: string;
  metric_value?: number;
  unit?: string;
  latency_ms?: number;
  error_count?: number;
  request_count?: number;
  status_code?: number;
  trace_id?: string;
  span_id?: string;
  payload_json?: Record<string, any>;
  timestamp: string;
  created_at: string;
}

export async function fetchTelemetryEvents(
  limit = 100,
  explicitOrgId?: string
): Promise<TelemetryEventDTO[]> {
  try {
    const endpoint = withOrganizationContext(`/telemetry/events?limit=${limit}`, explicitOrgId);
    const data = await apiClient.get<TelemetryEventDTO[]>(endpoint);
    return data || [];
  } catch (err) {
    console.warn("[TelemetryAdapter] Failed fetching telemetry events from backend API:", err);
    return [];
  }
}

