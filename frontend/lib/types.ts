export interface MathProvenance {
  receipt_id?: string;
  metric_label?: string;
  formula: string;
  sql_preview: string;
  rows_used: number;
  date_window: string;
  source_tables?: string[];
  source_columns: string[];
  applied_repairs: string[];
  active_filters: Record<string, string[]>;
  confidence_state?: string;
  generated_at?: string;
}

export interface BenchmarkSummary {
  benchmark_name: string;
  version: string;
  total_cases: number;
  passed_cases: number;
  accuracy_pct: number;
  unsafe_sql_count: number;
  wrong_verified_count: number;
  abstained_cases?: number;
  evaluated_at: string;
  gates_passed?: boolean;
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  created_at?: number;
}

export interface WorkspaceSummary {
  session_id: string;
  owner_user_id?: string | null;
  title: string;
  domain: string;
  source_type?: string;
  total_rows: number;
  confidence_score: number;
  created_at: number;
  updated_at: number;
}

export interface ShareLinkRecord {
  token: string;
  session_id: string;
  title: string;
  hide_raw_rows: boolean;
  created_at: number;
  expires_at?: number | null;
  revoked_at?: number | null;
}

export interface ScheduledBriefRecord {
  schedule_id: string;
  session_id: string;
  channel: "slack" | "email";
  destination: string;
  cadence: "daily" | "weekly" | "monthly";
  source_url?: string | null;
  mute_anomalies?: boolean;
  enabled?: boolean;
  last_run_at?: number | null;
  last_status?: string | null;
  created_at?: number;
}

export interface HeroKPI {
  kpi_name: string;
  display_name: string;
  table_name: string;
  value_raw: number;
  value_formatted: string;
  prev_formatted: string;
  pct_change: number | null;
  delta_display: string;
  window_label: string;
  trend_dir: "UP" | "DOWN" | "NEUTRAL";
  role: string;
  metric_type: string;
  contract_badge: string;
  format_type: string;
  sparkline: number[];
  math_provenance?: MathProvenance | null;
}

export type PrimitiveValue = string | number | boolean | null;

export interface ChartSeries {
  name: string;
  type: "line" | "bar" | "pie" | "scatter" | "band_upper" | "band_lower";
  data: (number | null | { name: string; value: number | [number, number] })[];
  color?: string | null;
}

export interface AnomalyMarker {
  x: string;
  y: number;
  z_score: number;
  direction: "SPIKE" | "DROP";
}

export interface HierarchyItem {
  name: string;
  parent?: string | null;
  value: number;
}

export interface HierarchyLevel {
  level: string;
  items: HierarchyItem[];
}

export interface ChartSpec {
  chart_id: string;
  chart_type:
    | "donut"
    | "comparative_bar"
    | "trajectory_forecast"
    | "pareto_bar"
    | "hourly_bar"
    | "geo_hierarchy"
    | "scatter";
  title: string;
  subtitle: string;
  x_label: string;
  y_label: string;
  categories: string[];
  series: ChartSeries[];
  forecast_start_index?: number | null;
  forecast_model?: string | null;
  anomalies: AnomalyMarker[];
  total_badge?: string | null;
  dimension_col?: string | null;
  metric_col?: string | null;
  format_type?: string | null;
  hierarchy_levels?: HierarchyLevel[] | null;
}

export interface KitagawaSegment {
  segment: string;
  rate_effect: number;
  mix_effect: number;
  rate_before: number;
  rate_after: number;
  mix_before: number;
  mix_after: number;
}

export interface KitagawaSummary {
  dimension: string;
  numerator: string;
  denominator: string;
  overall_rate_before: number;
  overall_rate_after: number;
  total_variance: number;
  total_rate_effect: number;
  total_mix_effect: number;
  total_interaction_effect: number;
  primary_driver: string;
  top_drivers: KitagawaSegment[];
  sample_size_t0?: number | null;
  sample_size_t1?: number | null;
  p_value?: number | null;
  is_statistically_significant?: boolean | null;
  power_warning?: string | null;
  receipt?: MathProvenance | null;
}

export interface HITLOption {
  id: string;
  label: string;
  description: string;
}

export interface HITLCardSpec {
  card_id: string;
  category: string;
  title: string;
  description: string;
  confidence: number;
  default_choice: string;
  options: HITLOption[];
  target_table?: string | null;
  flagged_row_ids: PrimitiveValue[];
  repair_action?: string | null;
  resolved: boolean;
  selected_choice?: string | null;
}

export interface JoinEdgeSpec {
  from_table: string;
  from_col: string;
  to_table: string;
  to_col: string;
  match_rate: number;
  cardinality: string;
  is_safe: boolean;
  fan_out_risk: number;
  join_type: string;
}

export interface ColumnProfileSpec {
  name: string;
  role: string;
  dtype: string;
  uniqueness_ratio: number;
  null_ratio: number;
  allowed_aggregations: string[];
  confidence?: number;
  confidence_reason?: string | null;
}

export interface PlanStep {
  step_id: string;
  title: string;
  engine: string;
  autonomy_level: "AUTONOMOUS" | "SUPERVISED" | "RESTRICTED";
  status: string;
  rationale: string;
}

export interface AnalysisPlan {
  objective: string;
  autonomy_mode: string;
  autonomy_label: string;
  intents: string[];
  steps: PlanStep[];
}

export interface EDASummary {
  table_grains: {
    table_name: string;
    row_count: number;
    column_count: number;
    entity_key?: string | null;
    grain_description: string;
    duplicate_rows: number;
  }[];
  data_dictionary: {
    table_name: string;
    column_name: string;
    role: string;
    dtype: string;
    null_pct: number;
    uniqueness_pct: number;
    allowed_aggregations: string[];
    sample_values: string[];
  }[];
  numeric_distributions: {
    table_name: string;
    column_name: string;
    role: string;
    count: number;
    null_count: number;
    min: number;
    q25: number;
    median: number;
    mean: number;
    q75: number;
    max: number;
    std: number;
    skewness: number;
    iqr_outliers: number;
  }[];
  categorical_profiles: {
    table_name: string;
    column_name: string;
    unique_count: number;
    top_category: string;
    top_share_pct: number;
  }[];
  correlations: {
    table_name: string;
    col_x: string;
    col_y: string;
    pearson_r: number;
    strength: string;
    direction: string;
  }[];
  observations: string[];
}

export interface InvestigationSummary {
  target_kpi?: string | null;
  findings: {
    finding_id: string;
    category: string;
    severity: string;
    title: string;
    evidence: string;
    is_significant: boolean;
    n_samples?: number | null;
    plain_summary?: string | null;
    next_action?: string | null;
    receipt?: MathProvenance | null;
  }[];
  hypothesis_tests: {
    group_col: string;
    value_col: string;
    test_name: string;
    statistic: number;
    p_value: number;
    is_significant: boolean;
    effect_label: string;
    effect_size: number;
  }[];
  regression?: {
    target_col: string;
    n_obs: number;
    r_squared: number;
    adjusted_r_squared: number;
    drivers: {
      feature: string;
      standardized_beta: number;
      pearson_r: number;
      direction: string;
    }[];
  } | null;
  recommendations: {
    priority: string;
    title: string;
    rationale: string;
    expected_impact: string;
    assumption: string;
  }[];
}

export interface TrendPacingSummary {
  kpi_name: string;
  metric_col: string;
  date_col: string;
  date_min: string;
  date_max: string;
  active_span_days: number;
  current_total: number;
  daily_avg_rate: number;
  recent_daily_rate: number;
  prior_daily_rate: number;
  velocity_pct: number;
  velocity_label: string;
  milestones: {
    target: number;
    days_remaining_at_avg_flow: number;
    days_total_from_zero: number;
    days_remaining_at_recent_flow?: number | null;
  }[];
}

export interface SegmentExtremesSummary {
  by_dimension: {
    dimension: string;
    strongest: { segment: string; total: number; share_pct: number; orders: number };
    weakest: { segment: string; total: number; share_pct: number; orders: number };
  }[];
  highest_sold_item?: {
    dimension: string;
    item: string;
    volume: number;
    volume_col: string;
  } | null;
}

export interface ExecutiveReport {
  title: string;
  objective: string;
  domain: string;
  confidence_pct: number;
  is_autonomous: boolean;
  executive_summary: string;
  trend_outlook?: string;
  precision_highlights?: string[];
  synthesized_by?: string;
  trend_pacing?: TrendPacingSummary | null;
  segment_extremes?: SegmentExtremesSummary | null;
  kpi_highlights: {
    name: string;
    table: string;
    value: string;
    delta: string;
    comparison: string;
    contract: string;
  }[];
  eda_observations: string[];
  findings: InvestigationSummary["findings"];
  recommendations: InvestigationSummary["recommendations"];
  ledger_steps_executed: number;
}

export interface LedgerEntry {
  seq: number;
  timestamp: number;
  step_id: string;
  action: string;
  engine: string;
  autonomy_level: string;
  summary: string;
  sql_or_formula?: string | null;
}

export interface RepairPreview {
  card_id: string;
  choice_id: string;
  target_table: string;
  rows_before: number;
  rows_after: number;
  row_delta: number;
  nulls_before: number;
  nulls_after: number;
  kpi_name?: string | null;
  kpi_before?: string | null;
  kpi_after?: string | null;
}

export interface DashboardSpec {
  session_id: string;
  domain: string;
  domain_confidence: number;
  confidence_score: number;
  is_autonomous: boolean;
  total_rows: number;
  date_min?: string | null;
  date_max?: string | null;
  table_row_counts: Record<string, number>;
  hero_kpis: HeroKPI[];
  charts: ChartSpec[];
  kitagawa_drivers?: KitagawaSummary | null;
  hitl_cards: HITLCardSpec[];
  join_topology: JoinEdgeSpec[];
  table_schemas: Record<string, ColumnProfileSpec[]>;
  dimension_values?: Record<string, string[]>;
  discovered_equations?: Record<string, { formula: string; match_rate: number; violating_count: number }[]>;
  preview_rows: Record<string, Record<string, PrimitiveValue>[]>;
  objective?: string;
  autonomy_mode?: string;
  plan?: Partial<AnalysisPlan>;
  eda_summary?: Partial<EDASummary>;
  investigation?: Partial<InvestigationSummary>;
  report?: Partial<ExecutiveReport>;
  ledger?: LedgerEntry[];
  version_count?: number;
  applied_filters?: Record<string, string[]>;
  applied_date_range?: string | null;
  ingest_warnings?: string[];
  learned_contracts_applied?: string[];
  auto_cleaned_checks?: string[];
  ai_proposals?: AIProposalsBundle;
  last_repair_diff?: LastRepairDiff | null;
  benchmark_summary?: BenchmarkSummary | null;
}

export interface RepairKpiDiff {
  name: string;
  format_type: string;
  before: number;
  after: number;
  delta: number;
  delta_pct?: number | null;
}

export interface LastRepairDiff {
  action_type: "applied" | "reverted" | string;
  card_id?: string | null;
  card_title: string;
  action_label: string;
  timestamp: string;
  confidence_before_pct: number;
  confidence_after_pct: number;
  confidence_delta_pct: number;
  rows_before: number;
  rows_after: number;
  row_delta: number;
  nulls_before: number;
  nulls_after: number;
  kpi_diffs: RepairKpiDiff[];
}

export interface GeminiKPIProposal {
  proposal_id: string;
  name: string;
  display_name: string;
  table_name: string;
  formula_expr: string;
  source_columns: string[];
  format_type: string;
  rationale: string;
  status: "pending" | "approved" | "rejected";
}

export interface AIProposalsBundle {
  source?: string;
  model?: string;
  brand_title?: string;
  brand_tagline?: string;
  kpi_proposals?: GeminiKPIProposal[];
  chart_title_proposals?: Record<
    string,
    { title: string; subtitle: string; original_title?: string }
  >;
  titles_status?: "pending" | "approved" | "rejected" | "none";
}

export interface AIProposalDecisionPayload {
  proposal_type: "kpi" | "chart_titles";
  proposal_id?: string;
  approve: boolean;
}

export type StreamStage =
  | "idle"
  | "stage_ingestion"
  | "stage_schema"
  | "stage_kpis"
  | "stage_complete"
  | "error";

export type AnalystRoleId = "executive_advisor" | "loader_one" | "loader_two";

export type ConfidenceState = "Verified" | "Qualified" | "Insufficient";

export interface EvidenceRecord {
  query_id: string;
  metric_id?: string | null;
  source_columns: string[];
  cited_tables?: string[];
  cited_rows_preview?: string[];
  filters: Record<string, string[]>;
  period: string;
  selected_chart_title?: string | null;
  selected_kpi_name?: string | null;
  row_count: number;
  validation_status: string;
  limitations: string[];
}

export interface AskContextPayload {
  active_filters?: Record<string, string[]>;
  start_date?: string;
  end_date?: string;
  selected_chart?: { chart_id?: string; title?: string; chart_type?: string; x_axis?: string; y_axis?: string } | null;
  selected_kpi?: { name?: string; display_name?: string; table_name?: string; value_formatted?: string } | null;
}

export interface AnalystAskResponse {
  turn_id?: string;
  question: string;
  role?: string;
  duckdb_sql: string;
  narrative: string;
  chart?: ChartSpec | null;
  rows: Record<string, PrimitiveValue>[];
  retries_used: number;
  confidence_state?: ConfidenceState;
  answer_source?: string;
  evidence?: EvidenceRecord;
  feedback?: { rating: "up" | "down"; note?: string | null; updated_at?: number };
  suggested_followups?: string[];
}

export interface IngestPreviewTable {
  table_name: string;
  source_tab: string;
  row_count: number;
  column_count: number;
  header_row_index: number;
  columns: string[];
  sample_rows: Record<string, PrimitiveValue>[];
}

export interface IngestPreviewResponse {
  tabs: string[];
  tables: IngestPreviewTable[];
  skipped_lines: string[];
  warnings: string[];
  garbled_text_detected: boolean;
  ambiguous_dates: Record<string, { column: string; first_number_max: number; second_number_max: number; sample_values: string[] }[]>;
}

export interface SchemaOverridePayload {
  table_name: string;
  column_name: string;
  role?: string | null;
  aggregation?: string | null;
  custom_kpi?: {
    name: string;
    display_name: string;
    table_name: string;
    formula_expr: string;
    source_columns: string[];
    format_type?: string;
  } | null;
}
