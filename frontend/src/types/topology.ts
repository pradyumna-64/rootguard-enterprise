import type { BaseEntity } from "./common";
import type { HealthStatusLevel } from "./dashboard";

export interface TopologyNode extends BaseEntity {
  name?: string;
  type?: string;
}

export type NodeType = "api_gateway" | "microservice" | "database" | "cache" | "worker";
export type NodeTier = "frontend" | "backend" | "data";

export interface TopologyEdge {
  id: string;
  source: string;
  target: string;
  protocol: "HTTP" | "gRPC" | "Redis" | "PostgreSQL";
  callRateRps?: number | null;
  status: "NORMAL" | "DEGRADED" | "LATENCY_SPIKE";
}

export interface DetailedTopologyNode extends BaseEntity {
  id: string;
  name: string;
  type: NodeType;
  tier: NodeTier;
  environment: "production" | "staging";
  status: HealthStatusLevel;
  rps?: number | null;
  latencyMs?: number | null;
  p99LatencyMs?: number | null;
  slaLatencyTargetMs?: number | null; // Deterministic SLA Target Latency
  errorRate?: number | null;
  upstreamIds: string[];
  downstreamIds: string[];
  x: number; // Fixed deterministic X pixel coordinate
  y: number; // Fixed deterministic Y pixel coordinate
}
