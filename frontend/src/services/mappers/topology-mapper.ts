import type { DetailedTopologyNode, NodeType, NodeTier, TopologyEdge } from "@/types/topology";
import type { HealthStatusLevel } from "@/types/dashboard";

export interface BackendTopologyNodeDTO {
  id: string;
  name: string;
  type?: string;
  tier?: number;
  environment?: string;
  status?: string;
  latency_ms?: number;
  p99_latency_ms?: number;
  sla_latency_target_ms?: number;
  error_rate?: number;
  rps?: number;
  upstream_ids?: string[];
  downstream_ids?: string[];
}

export interface BackendTopologyEdgeDTO {
  id: string;
  source: string;
  target: string;
  rps?: number;
  errorRate?: number;
  error_rate?: number;
  latencyMs?: number;
  latency_ms?: number;
  status?: string;
}

export interface BackendTopologyMapResponse {
  nodes: BackendTopologyNodeDTO[];
  edges: BackendTopologyEdgeDTO[];
  environment?: string;
}

export function mapBackendTopologyToFrontend(raw: BackendTopologyMapResponse): {
  nodes: DetailedTopologyNode[];
  edges: TopologyEdge[];
} {
  const nodes: DetailedTopologyNode[] = (raw.nodes || []).map((node, idx) => {
    const rawStatus = (node.status || "HEALTHY").toUpperCase();
    const status: HealthStatusLevel =
      rawStatus === "CRITICAL" || rawStatus === "DEGRADED" || rawStatus === "HEALTHY"
        ? rawStatus
        : "HEALTHY";

    const rawType = (node.type || "SERVICE").toLowerCase();
    let type: NodeType = "microservice";
    if (rawType === "gateway" || rawType === "api_gateway") type = "api_gateway";
    else if (rawType === "database") type = "database";
    else if (rawType === "cache") type = "cache";
    else if (rawType === "worker") type = "worker";

    let tier: NodeTier = "backend";
    if (node.tier === 1 || rawType === "gateway") tier = "frontend";
    else if (rawType === "database" || rawType === "cache") tier = "data";

    return {
      id: node.id,
      name: node.name || node.id,
      type,
      tier,
      environment: (node.environment as "production" | "staging") || "production",
      status,
      rps: node.rps != null ? node.rps : null,
      latencyMs: node.latency_ms != null ? node.latency_ms : null,
      p99LatencyMs: node.p99_latency_ms != null ? node.p99_latency_ms : null,
      slaLatencyTargetMs: node.sla_latency_target_ms != null ? node.sla_latency_target_ms : null,
      errorRate: node.error_rate != null ? node.error_rate : null,
      upstreamIds: node.upstream_ids || [],
      downstreamIds: node.downstream_ids || [],
      x: 100 + (idx % 4) * 220,
      y: 100 + Math.floor(idx / 4) * 180,
    };
  });

  const edges: TopologyEdge[] = (raw.edges || []).map((edge) => {
    const rawStatus = (edge.status || "NORMAL").toUpperCase();
    const status: "NORMAL" | "DEGRADED" | "LATENCY_SPIKE" =
      rawStatus === "DEGRADED" || rawStatus === "LATENCY_SPIKE"
        ? rawStatus
        : "NORMAL";

    return {
      id: edge.id || `edge-${edge.source}-${edge.target}`,
      source: edge.source,
      target: edge.target,
      protocol: "HTTP",
      callRateRps: edge.rps != null ? edge.rps : null,
      status,
    };
  });

  return { nodes, edges };
}
