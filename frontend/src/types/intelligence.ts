export interface ReliabilityScoreOverview {
  organization_id: string;
  composite_score: number;
  healthy_slo_count: number;
  at_risk_slo_count: number;
  breaching_slo_count: number;
  exhausted_slo_count: number;
  active_incident_count: number;
  pending_governance_count: number;
  active_guardrail_count: number;
  evaluated_at: string;
}

export interface CrossDomainCorrelation {
  id: string;
  organization_id: string;
  slo_id?: string;
  incident_id?: string;
  guardrail_id?: string;
  correlation_type: string;
  confidence_score: number;
  created_at: string;
}

export interface BlastRadiusEvaluation {
  organization_id: string;
  affected_services: string[];
  direct_downstream_count: number;
  indirect_downstream_count: number;
  blast_radius_index: number;
  evaluated_at: string;
}
