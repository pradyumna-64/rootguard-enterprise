import type { BaseEntity } from "./common";

export interface Incident extends BaseEntity {
  title?: string;
  status?: string;
  severity?: string;
}

export type IncidentSeverity = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "WARNING";
export type IncidentStatus =
  | "OPEN"
  | "INVESTIGATING"
  | "IDENTIFIED"
  | "REMEDIATING"
  | "EXECUTING_REMEDIATION"
  | "VERIFYING"
  | "RESOLVED"
  | "ESCALATED_MANUAL_INTERVENTION";

export interface IncidentEvent {
  id: string;
  timestamp: string;
  type: "ALERT" | "AI_DIAGNOSIS" | "ACTION_TRIGGERED" | "RESOLVED";
  message: string;
  actor: string;
}

export interface DetailedIncident extends BaseEntity {
  id: string;
  title: string;
  service: string;
  environment: "production" | "staging";
  severity: IncidentSeverity;
  status: IncidentStatus;
  impactedSla: string;
  blastRadiusScore: number; // 0 - 100
  rootCauseSummary: string;
  logSnippet?: string;
  remediationStatus: string;
  timestamp: string;
  events: IncidentEvent[];
  acknowledgedBy?: string;
}
