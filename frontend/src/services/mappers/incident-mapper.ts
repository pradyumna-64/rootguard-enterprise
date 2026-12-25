import type { DetailedIncident, IncidentSeverity, IncidentStatus } from "../../types/incident";

export interface BackendIncidentResponse {
  id?: string;
  incident_id?: string;
  title?: string;
  incident_title?: string;
  service_name?: string;
  service?: string;
  severity?: string;
  incident_severity?: string;
  status?: string;
  incident_status?: string;
  p99_latency_ms?: number;
  latency_ms?: number;
  error_rate?: number;
  blast_radius_services?: string[];
  impacted_services?: string[];
  acknowledged_by?: string;
  acknowledged_at?: string;
  created_at?: string;
  generated_at?: string;
}

export function mapBackendIncidentToFrontend(
  raw: BackendIncidentResponse
): DetailedIncident {
  const incId = raw.id || raw.incident_id || "INC-UNKNOWN";
  const title =
    raw.title ||
    raw.incident_title ||
    `System Incident on ${raw.service_name || raw.service || "unknown"}`;
  const service = raw.service_name || raw.service || "payment-gateway";

  let rawSev = (raw.severity || raw.incident_severity || "MEDIUM").trim().toUpperCase();
  if (rawSev.startsWith("INCIDENTSEVERITY.")) {
    rawSev = rawSev.replace("INCIDENTSEVERITY.", "");
  }
  let severity: IncidentSeverity = "MEDIUM";
  if (
    rawSev === "CRITICAL" ||
    rawSev === "HIGH" ||
    rawSev === "MEDIUM" ||
    rawSev === "LOW" ||
    rawSev === "WARNING"
  ) {
    severity = rawSev as IncidentSeverity;
  } else {
    severity = "MEDIUM";
  }

  const rawStat = (raw.status || raw.incident_status || "OPEN").toUpperCase();
  let status: IncidentStatus = "OPEN";
  if (rawStat === "OPEN") {
    status = "OPEN";
  } else if (rawStat === "REMEDIATING" || rawStat === "EXECUTING_REMEDIATION") {
    status = "REMEDIATING";
  } else if (rawStat === "IDENTIFIED") {
    status = "IDENTIFIED";
  } else if (rawStat === "INVESTIGATING") {
    status = "INVESTIGATING";
  } else if (rawStat === "VERIFYING") {
    status = "VERIFYING";
  } else if (rawStat === "RESOLVED") {
    status = "RESOLVED";
  } else if (rawStat === "ESCALATED_MANUAL_INTERVENTION") {
    status = "ESCALATED_MANUAL_INTERVENTION";
  } else {
    status = (rawStat as IncidentStatus) || "OPEN";
  }

  let remediationStatus = "Autonomous Playbook Validation Pending";
  if (status === "RESOLVED" || rawStat === "RESOLVED") {
    remediationStatus = "Remediation Successful — Health Validation Passed";
  } else if (status === "REMEDIATING" || rawStat === "EXECUTING_REMEDIATION") {
    remediationStatus = "Autonomous Remediation Execution in Progress";
  } else if (status === "VERIFYING" || rawStat === "VERIFYING") {
    remediationStatus = "Post-Remediation Health Verification in Progress";
  } else if (status === "ESCALATED_MANUAL_INTERVENTION" || rawStat === "ESCALATED_MANUAL_INTERVENTION") {
    remediationStatus = "Escalated for Manual SRE Intervention";
  } else if (status === "OPEN" || rawStat === "OPEN") {
    remediationStatus = "Incident Open — Triage & Grounded RCA Pending";
  }

  return {
    id: incId,
    title,
    service,
    environment: "production",
    severity,
    status,
    impactedSla: "P99 Latency SLA Target Breach (>300ms)",
    blastRadiusScore: raw.blast_radius_services?.length ? Math.min(100, raw.blast_radius_services.length * 25) : 65,
    rootCauseSummary: `Telemetry anomaly on ${service}. P99 Latency: ${raw.p99_latency_ms || 450}ms, Error Rate: ${raw.error_rate || 2.5}%.`,
    remediationStatus,
    timestamp: raw.created_at || raw.generated_at || "Just now",
    acknowledgedBy: raw.acknowledged_by,

    events: [
      {
        id: `evt-${incId}-01`,
        timestamp: "Just now",
        type: "ALERT",
        message: `Incident created for ${service}. P99 Latency elevated.`,
        actor: "RootGuard Alerting Engine",
      },
    ],
  };
}
