"""
Declarative Dashboard JSON Contract (Pydantic v2).
Decouples analytical computation from UI rendering so FastAPI SSE streams
and Next.js ECharts consume a strictly typed contract.
"""

from typing import Dict, List, Any, Optional, Literal
from pydantic import BaseModel, Field


class HeroKPI(BaseModel):
    kpi_name: str
    display_name: str
    table_name: str
    value_raw: float
    value_formatted: str
    prev_formatted: str
    pct_change: Optional[float] = None
    delta_display: str
    window_label: str = ""
    trend_dir: Literal["UP", "DOWN", "NEUTRAL"] = "NEUTRAL"
    role: str
    metric_type: str
    contract_badge: str
    format_type: str
    sparkline: List[float] = Field(default_factory=list)
    math_provenance: Dict[str, Any] = Field(default_factory=dict)


class ChartSeries(BaseModel):
    name: str
    type: Literal["line", "bar", "pie", "scatter", "band_upper", "band_lower"] = "bar"
    data: List[Any] = Field(default_factory=list)
    color: Optional[str] = None


class AnomalyMarker(BaseModel):
    x: str
    y: float
    z_score: float
    direction: Literal["SPIKE", "DROP"]


class ChartSpec(BaseModel):
    chart_id: str
    chart_type: Literal[
        "donut",
        "comparative_bar",
        "trajectory_forecast",
        "pareto_bar",
        "hourly_bar",
        "geo_hierarchy",
        "scatter",
    ]
    title: str
    subtitle: str = ""
    x_label: str = ""
    y_label: str = ""
    categories: List[str] = Field(default_factory=list)
    series: List[ChartSeries] = Field(default_factory=list)
    forecast_start_index: Optional[int] = None
    forecast_model: Optional[str] = None
    anomalies: List[AnomalyMarker] = Field(default_factory=list)
    total_badge: Optional[str] = None
    dimension_col: Optional[str] = None
    metric_col: Optional[str] = None
    format_type: Optional[str] = None
    hierarchy_levels: Optional[List[Dict[str, Any]]] = None


class KitagawaSegment(BaseModel):
    segment: str
    rate_effect: float
    mix_effect: float
    rate_before: float
    rate_after: float
    mix_before: float
    mix_after: float


class KitagawaSummary(BaseModel):
    dimension: str
    numerator: str
    denominator: str
    overall_rate_before: float
    overall_rate_after: float
    total_variance: float
    total_rate_effect: float
    total_mix_effect: float
    total_interaction_effect: float
    primary_driver: str
    top_drivers: List[KitagawaSegment] = Field(default_factory=list)
    sample_size_t0: Optional[int] = None
    sample_size_t1: Optional[int] = None
    p_value: Optional[float] = None
    is_statistically_significant: Optional[bool] = None
    power_warning: Optional[str] = None
    receipt: Dict[str, Any] = Field(default_factory=dict)


class HITLOption(BaseModel):
    id: str
    label: str
    description: str


class HITLCardSpec(BaseModel):
    card_id: str
    category: str
    title: str
    description: str
    confidence: float
    default_choice: str
    options: List[HITLOption]
    target_table: Optional[str] = None
    flagged_row_ids: List[Any] = Field(default_factory=list)
    repair_action: Optional[str] = None
    resolved: bool = False
    selected_choice: Optional[str] = None


class JoinEdgeSpec(BaseModel):
    from_table: str
    from_col: str
    to_table: str
    to_col: str
    match_rate: float
    cardinality: str
    is_safe: bool
    fan_out_risk: float
    join_type: str = "left"


class ColumnProfileSpec(BaseModel):
    name: str
    role: str
    dtype: str
    uniqueness_ratio: float
    null_ratio: float
    allowed_aggregations: List[str] = Field(default_factory=list)
    confidence: float = 0.92
    confidence_reason: str = ""


class DashboardSpec(BaseModel):
    session_id: str
    domain: str
    domain_confidence: float
    confidence_score: float
    is_autonomous: bool
    total_rows: int = 0
    date_min: Optional[str] = None
    date_max: Optional[str] = None
    table_row_counts: Dict[str, int] = Field(default_factory=dict)
    hero_kpis: List[HeroKPI] = Field(default_factory=list)
    charts: List[ChartSpec] = Field(default_factory=list)
    kitagawa_drivers: Optional[KitagawaSummary] = None
    hitl_cards: List[HITLCardSpec] = Field(default_factory=list)
    join_topology: List[JoinEdgeSpec] = Field(default_factory=list)
    table_schemas: Dict[str, List[ColumnProfileSpec]] = Field(default_factory=dict)
    dimension_values: Dict[str, List[str]] = Field(default_factory=dict)
    discovered_equations: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    preview_rows: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    objective: str = ""
    autonomy_mode: str = "autonomous_supervised"
    plan: Dict[str, Any] = Field(default_factory=dict)
    eda_summary: Dict[str, Any] = Field(default_factory=dict)
    investigation: Dict[str, Any] = Field(default_factory=dict)
    report: Dict[str, Any] = Field(default_factory=dict)
    ledger: List[Dict[str, Any]] = Field(default_factory=list)
    version_count: int = 0
    applied_filters: Dict[str, List[str]] = Field(default_factory=dict)
    applied_date_range: Dict[str, Optional[str]] = Field(default_factory=dict)
    ingest_warnings: List[str] = Field(default_factory=list)
    learned_contracts_applied: List[str] = Field(default_factory=list)
    auto_cleaned_checks: List[str] = Field(default_factory=list)
    ai_proposals: Dict[str, Any] = Field(default_factory=dict)
    benchmark_summary: Dict[str, Any] = Field(default_factory=dict)
    last_repair_diff: Optional[Dict[str, Any]] = None
