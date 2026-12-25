export interface SLODefinition {
  id: string;
  organization_id: string;
  service_id?: string;
  business_flow_id?: string;
  slo_name: string;
  slo_type: "AVAILABILITY" | "LATENCY" | "ERROR_RATE" | "CUSTOM";
  target_percentage: number;
  threshold_value?: number;
  comparison_operator: string;
  evaluation_window_minutes: number;
  minimum_sample_count: number;
  status: "ACTIVE" | "DISABLED";
  version: number;
  created_at?: string;
  updated_at?: string;
}

export interface ErrorBudgetEvaluation {
  id: string;
  organization_id: string;
  slo_id: string;
  total_events_measured: number;
  bad_events_measured: number;
  allowed_failure_rate: number;
  observed_failure_rate: number;
  remaining_budget_percentage: number;
  burn_rate_short_window: number;
  burn_rate_long_window: number;
  effective_burn_rate: number;
  previous_budget_status?: string;
  budget_status: "INSUFFICIENT_DATA" | "HEALTHY" | "AT_RISK" | "BREACHING" | "EXHAUSTED";
  evaluated_at?: string;
}

export interface ReliabilityPolicy {
  id: string;
  organization_id: string;
  slo_id: string;
  policy_name: string;
  trigger_budget_status: string;
  action_type: string;
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "ACTIVE" | "DEACTIVATED";
  reviewer?: string;
  justification?: string;
  created_at?: string;
  updated_at?: string;
}
