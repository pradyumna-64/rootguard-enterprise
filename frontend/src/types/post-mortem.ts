export interface PostMortemTimelineItem {
  timestamp: string;
  event_type: string;
  description: string;
  actor: string;
  hmac_signature?: string;
}

export interface PreventiveGuardrail {
  id: string;
  organization_id: string;
  source_incident_id?: string;
  service_id?: string;
  business_flow_id?: string;
  rule_signature: string;
  guardrail_name: string;
  metric_name: string;
  comparison_operator: string;
  threshold_value: number;
  rationale: string;
  expected_prevention_benefit: string;
  confidence_score: number;
  risk_level: string;
  status: "PROPOSED" | "HUMAN_REVIEW" | "APPROVED" | "REJECTED" | "ACTIVE" | "DEACTIVATED";
  occurrence_count: number;
  reviewer?: string;
  justification?: string;
  governance_request_id?: string;
  created_at?: string;
  updated_at?: string;
}

export interface PostMortemReport {
  id: string;
  organization_id: string;
  incident_id: string;
  mttd_seconds: number;
  mttr_seconds: number;
  mttv_seconds: number;
  remediation_duration_seconds: number;
  governance_latency_seconds: number;
  executive_summary: string;
  root_cause_retrospective: string;
  timeline: PostMortemTimelineItem[];
  report_integrity_hash: string;
  recommended_guardrails: PreventiveGuardrail[];
  created_at?: string;
}

export interface GuardrailEvaluation {
  id: string;
  organization_id: string;
  guardrail_id: string;
  telemetry_source_id?: string;
  evaluation_mode: string;
  eval_result: "MATCH" | "NO_MATCH";
  metric_value_observed: number;
  evaluated_at?: string;
}
