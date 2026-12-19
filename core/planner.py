"""
SYNTRA Objective-Driven Analysis Planner, 3-Tier Autonomy Policy, and Execution Ledger.
Converts a user's business objective + discovered schema into an inspectable multi-stage
execution plan and records every deterministic query, statistical test, and repair action.
"""

import time
from typing import Dict, List, Any, Optional


AUTONOMY_MODES = {
    "autonomous_supervised": "Autonomous + Supervised Approvals",
    "copilot": "Analyst Copilot (Stepwise)",
    "full_auto": "Full Auto (Non-Destructive)",
}


class ExecutionLedger:
    """Append-only provenance log for the SYNTRA Analyst Workbench."""

    def __init__(self, entries: Optional[List[Dict[str, Any]]] = None):
        self.entries: List[Dict[str, Any]] = list(entries or [])

    def record(
        self,
        step_id: str,
        action: str,
        engine: str,
        summary: str,
        autonomy_level: str = "AUTONOMOUS",
        sql_or_formula: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        entry = {
            "seq": len(self.entries) + 1,
            "timestamp": round(time.time(), 3),
            "step_id": step_id,
            "action": action,
            "engine": engine,
            "autonomy_level": autonomy_level,
            "summary": summary,
            "sql_or_formula": sql_or_formula,
            "details": details or {},
        }
        self.entries.append(entry)
        return entry

    def to_list(self) -> List[Dict[str, Any]]:
        return list(self.entries)


class SyntraPlanner:
    """Plans an objective-aligned analytical workflow across deterministic engines."""

    DEFAULT_OBJECTIVE = (
        "Perform comprehensive data understanding, quality auditing, exploratory analysis, "
        "KPI discovery, root-cause investigation, and executive recommendations."
    )

    @classmethod
    def classify_intent(cls, objective: Optional[str]) -> List[str]:
        text = (objective or "").lower()
        intents = ["discovery", "quality", "eda", "kpi"]
        if any(kw in text for kw in ("why", "decline", "drop", "cause", "driver", "root", "variance", "cost", "profit", "margin", "weak", "loss")):
            intents.append("investigation")
        if any(kw in text for kw in ("forecast", "predict", "future", "trend", "next", "projection", "demand")):
            intents.append("forecasting")
        if any(kw in text for kw in ("test", "significant", "p-value", "correlation", "regression", "a/b", "factor", "impact")):
            intents.append("statistics")
        if len(intents) == 4:
            # Default comprehensive mode runs investigation, statistics, and forecasting when applicable
            intents.extend(["investigation", "statistics", "forecasting"])
        return list(dict.fromkeys(intents))

    @classmethod
    def build_plan(
        cls,
        objective: Optional[str],
        autonomy_mode: str,
        has_timestamp: bool,
        has_dimensions: bool,
        unresolved_hitl_count: int,
    ) -> Dict[str, Any]:
        clean_objective = (objective or "").strip() or cls.DEFAULT_OBJECTIVE
        mode = autonomy_mode if autonomy_mode in AUTONOMY_MODES else "autonomous_supervised"
        intents = cls.classify_intent(clean_objective)

        steps: List[Dict[str, Any]] = [
            {
                "step_id": "stage_1_discovery",
                "title": "Dataset Discovery & Grain Profiling",
                "engine": "SpatialExtractor + TypeFingerprinter + EDAEngine",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed",
                "rationale": "Identify entity grain, semantic column types, metric contracts, and cross-tab join keys.",
            },
            {
                "step_id": "stage_2_quality",
                "title": "Data Quality & Algebraic Invariant Audit",
                "engine": "ConfidenceEngine + AlgebraicDiscovery",
                "autonomy_level": "SUPERVISED" if unresolved_hitl_count > 0 else "AUTONOMOUS",
                "status": "awaiting_approval" if unresolved_hitl_count > 0 else "completed",
                "rationale": (
                    f"{unresolved_hitl_count} data-quality check(s) require supervised approval with diff preview."
                    if unresolved_hitl_count > 0
                    else "All row completeness, pricing, and join invariants verified."
                ),
            },
            {
                "step_id": "stage_3_eda",
                "title": "Exploratory Data Analysis (EDA)",
                "engine": "EDAEngine",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed",
                "rationale": "Compute numeric quartiles, skewness, IQR outliers, categorical concentration, and correlations.",
            },
            {
                "step_id": "stage_4_bi_kpis",
                "title": "BI Metric Contracts & Scorecard Synthesis",
                "engine": "KPIEngine + VisualGrammarEngine",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed",
                "rationale": "Derive domain KPIs and enforce SUM / WEIGHTED AVG / RATE / LAST aggregation rules.",
            },
            {
                "step_id": "stage_5_investigation",
                "title": "Statistical Testing & Root-Cause Investigation",
                "engine": "StatisticalCore + AutonomousInvestigator",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed" if (has_dimensions or "statistics" in intents) else "skipped",
                "rationale": "Decompose variance (Kitagawa rate vs. mix), test group significance, and rank business drivers.",
            },
            {
                "step_id": "stage_6_forecast",
                "title": "Predictive Trajectory & Anomaly Scan",
                "engine": "StatisticalCore (Adaptive Forecaster + MAD)",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed" if has_timestamp else "skipped",
                "rationale": (
                    "Generate forward forecast corridor and detect Modified Z-score anomalies."
                    if has_timestamp
                    else "Skipped: dataset contains no timestamp column."
                ),
            },
            {
                "step_id": "stage_7_report",
                "title": "Grounded Executive Report & Recommendations",
                "engine": "ReportGenerator",
                "autonomy_level": "AUTONOMOUS",
                "status": "completed",
                "rationale": "Compile verified findings, statistical evidence, and prioritized recommendations.",
            },
            {
                "step_id": "stage_8_external_actions",
                "title": "External Sharing & Scheduled Writes",
                "engine": "PolicyEngine",
                "autonomy_level": "RESTRICTED",
                "status": "gated",
                "rationale": "External sharing, scheduled alerts, and production DB writes always require explicit authorization.",
            },
        ]

        return {
            "objective": clean_objective,
            "autonomy_mode": mode,
            "autonomy_label": AUTONOMY_MODES[mode],
            "intents": intents,
            "steps": steps,
        }
