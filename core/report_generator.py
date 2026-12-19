"""
SYNTRA Grounded Executive Report & Deliverable Generator.
Builds structured executive reports strictly from verified engine outputs (never hallucinated),
and exports formatted Markdown and multi-tab Excel (.xlsx) workbooks.
"""

import io
import json
import os
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
import pandas as pd


_FORMULA_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_spreadsheet_cell(val: Any) -> Any:
    """Neutralizes spreadsheet CSV/Excel formula injection (=, +, -, @, tab, CR) on string cells."""
    if not isinstance(val, str) or not val:
        return val
    if val[0] in _FORMULA_INJECTION_PREFIXES:
        return "'" + val
    return val


def _sanitize_df_for_export(df: pd.DataFrame) -> pd.DataFrame:
    """Applies formula-injection escaping to string/object columns before Excel serialization."""
    if df is None or df.empty:
        return df
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object or pd.api.types.is_string_dtype(out[col]):
            out[col] = out[col].map(_sanitize_spreadsheet_cell)
    return out


def _sanitize_md_text(val: Any) -> str:
    """Escapes pipe characters, HTML brackets, and leading spreadsheet formula prefixes in Markdown cells."""
    text = str(val if val is not None else "")
    text = text.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")
    if text and text[0] in ("=", "+", "@"):
        text = "\\" + text
    return text


class ReportGenerator:
    """Compiles verified analytical deliverables into JSON, Markdown, and Excel formats."""

    @classmethod
    def _synthesize_gemini_brief(
        cls,
        objective: str,
        domain: str,
        confidence_score: float,
        hero_kpis: List[Dict[str, Any]],
        investigation: Dict[str, Any],
        kitagawa_drivers: Optional[Dict[str, Any]],
        unresolved_count: int,
    ) -> Optional[Dict[str, Any]]:
        """
        Uses Gemini (grounded strictly in verified engine outputs) to synthesize a crisp,
        decision-grade executive brief & trend outlook. Falls back cleanly if offline/unconfigured.
        """
        try:
            from core.analyst_agent import AnalystAgent, load_env_file
        except Exception:
            return None

        load_env_file()
        api_key = os.environ.get("GEMINI_API_KEY")
        if not AnalystAgent._is_configured_key(api_key):
            return None

        payload = {
            "objective": objective,
            "domain": domain,
            "confidence_pct": round(confidence_score * 100),
            "unresolved_quality_checks": unresolved_count,
            "kpis": hero_kpis[:6],
            "trend_pacing": investigation.get("trend_pacing"),
            "segment_extremes": investigation.get("segment_extremes"),
            "kitagawa_drivers": kitagawa_drivers,
            "findings": investigation.get("findings", [])[:5],
            "recommendations": investigation.get("recommendations", [])[:4],
        }
        sys_prompt = (
            "You are SYNTRA's Principal Data Analyst writing the Executive Report Brief. "
            "Use ONLY exact numbers from the verified JSON payload (never invent or round recklessly). "
            "Make trends, daily run-rate, strongest vs weakest markets, highest sold product, and risk caveats crystal clear. "
            "Return STRICT JSON with keys: executive_summary (string, 3-4 concise sentences), "
            "trend_outlook (string, 2-3 sentences interpreting pace and direction), "
            "precision_highlights (array of 3-4 short factual bullet strings)."
        )
        try:
            from core.pii_scrubber import redact_schema_context
            safe_payload = redact_schema_context(payload)
            res = AnalystAgent._call_gemini(
                api_key=str(api_key),
                system_prompt=sys_prompt,
                user_msg=f"Verified Analytics Snapshot (JSON):\n{json.dumps(safe_payload, default=str)}",
                tier="lite",
            )
            if isinstance(res, dict) and res.get("executive_summary"):
                from core.analyst_agent import AnalystAgent as _AA
                lite_model = _AA._gemini_models_for_tier("lite")[0]
                return {
                    "executive_summary": str(res["executive_summary"]).strip(),
                    "trend_outlook": str(res.get("trend_outlook", "")).strip(),
                    "precision_highlights": [
                        str(x).strip()
                        for x in (res.get("precision_highlights") or [])
                        if str(x).strip()
                    ][:5],
                    "synthesized_by": lite_model,
                }
        except Exception:
            pass
        return None

    @classmethod
    def build_report(
        cls,
        objective: str,
        domain: str,
        confidence_score: float,
        is_autonomous: bool,
        hero_kpis: List[Dict[str, Any]],
        eda_summary: Dict[str, Any],
        investigation: Dict[str, Any],
        kitagawa_drivers: Optional[Dict[str, Any]],
        hitl_cards: List[Dict[str, Any]],
        ledger_entries: List[Dict[str, Any]],
        applied_filters: Optional[Dict[str, List[str]]] = None,
        applied_date_range: Optional[Dict[str, Optional[str]]] = None,
    ) -> Dict[str, Any]:
        primary_kpi = hero_kpis[0] if hero_kpis else None
        unresolved = [c for c in hitl_cards if not c.get("resolved")]
        trend_pacing = investigation.get("trend_pacing")
        segment_extremes = investigation.get("segment_extremes") or {}

        headline_parts: List[str] = []
        if primary_kpi:
            headline_parts.append(
                f"Primary KPI {primary_kpi['display_name']} stands at {primary_kpi['value_formatted']} ({primary_kpi['delta_display']})."
            )
        if trend_pacing:
            headline_parts.append(
                f"Current daily flow averages {trend_pacing['daily_avg_rate']:,.2f}/day across {trend_pacing['active_span_days']} days ({trend_pacing['velocity_label'].lower()} at {trend_pacing['velocity_pct']:+.1f}% vs prior period)."
            )
        if investigation.get("findings"):
            headline_parts.append(investigation["findings"][0]["title"] + ".")
        if unresolved:
            headline_parts.append(
                f"{len(unresolved)} supervised data-quality check(s) remain open (confidence {round(confidence_score * 100)}%)."
            )
        else:
            headline_parts.append(f"All integrity contracts verified ({round(confidence_score * 100)}% confidence).")

        deterministic_summary = " ".join(headline_parts)
        deterministic_outlook = (
            f"Between {trend_pacing['date_min']} and {trend_pacing['date_max']} ({trend_pacing['active_span_days']} days), "
            f"{trend_pacing['kpi_name']} averaged {trend_pacing['daily_avg_rate']:,.2f}/day (recent pace: {trend_pacing['recent_daily_rate']:,.2f}/day, {trend_pacing['velocity_label']})."
            if trend_pacing
            else "No time-indexed column was available to compute daily velocity and goal pacing."
        )
        precision_highlights: List[str] = []
        if segment_extremes.get("by_dimension"):
            dim_ex = segment_extremes["by_dimension"][0]
            precision_highlights.append(
                f"Strongest {dim_ex['dimension']}: {dim_ex['strongest']['segment']} ({dim_ex['strongest']['total']:,.2f}, {dim_ex['strongest']['share_pct']}%) vs. Weakest: {dim_ex['weakest']['segment']} ({dim_ex['weakest']['total']:,.2f}, {dim_ex['weakest']['share_pct']}%)."
            )
        if segment_extremes.get("highest_sold_item"):
            hs = segment_extremes["highest_sold_item"]
            precision_highlights.append(
                f"Highest sold {hs['dimension']}: {hs['item']} ({hs['volume']:,.0f} {hs['volume_col'].replace('_', ' ')})."
            )
        if trend_pacing and trend_pacing.get("milestones"):
            ten_m = next((m for m in trend_pacing["milestones"] if m["target"] == 10_000_000.0), None)
            if ten_m:
                precision_highlights.append(
                    f"At current average flow ({trend_pacing['daily_avg_rate']:,.2f}/day), 10M milestone requires ~{ten_m['days_remaining_at_avg_flow']:,.1f} additional days ({ten_m['days_total_from_zero']:,.1f} total days from zero)."
                )

        gemini_brief = cls._synthesize_gemini_brief(
            objective=objective,
            domain=domain,
            confidence_score=confidence_score,
            hero_kpis=hero_kpis,
            investigation=investigation,
            kitagawa_drivers=kitagawa_drivers,
            unresolved_count=len(unresolved),
        )

        return {
            "title": "SYNTRA Executive Analytical Report",
            "objective": objective,
            "domain": domain,
            "confidence_pct": round(confidence_score * 100),
            "is_autonomous": is_autonomous,
            "executive_summary": (gemini_brief or {}).get("executive_summary") or deterministic_summary,
            "trend_outlook": (gemini_brief or {}).get("trend_outlook") or deterministic_outlook,
            "precision_highlights": (gemini_brief or {}).get("precision_highlights") or precision_highlights,
            "synthesized_by": (gemini_brief or {}).get("synthesized_by") or "deterministic-engine",
            "trend_pacing": trend_pacing,
            "segment_extremes": segment_extremes,
            "kpi_highlights": [
                {
                    "name": k["display_name"],
                    "table": k["table_name"],
                    "value": k["value_formatted"],
                    "delta": k["delta_display"],
                    "comparison": k["prev_formatted"],
                    "contract": k["contract_badge"],
                }
                for k in hero_kpis[:8]
            ],
            "data_quality_summary": {
                "total_checks": len(hitl_cards),
                "unresolved_checks": len(unresolved),
                "checks": [
                    {
                        "title": c["title"],
                        "status": "Resolved" if c.get("resolved") else "Needs Approval",
                        "selected_choice": c.get("selected_choice"),
                        "description": c["description"],
                    }
                    for c in hitl_cards
                ],
            },
            "eda_observations": eda_summary.get("observations", []),
            "table_grains": eda_summary.get("table_grains", []),
            "findings": investigation.get("findings", []),
            "hypothesis_tests": investigation.get("hypothesis_tests", []),
            "regression": investigation.get("regression"),
            "kitagawa_summary": kitagawa_drivers,
            "recommendations": investigation.get("recommendations", []),
            "ledger_steps_executed": len(ledger_entries),
            "applied_filters": {k: v for k, v in (applied_filters or {}).items() if v},
            "applied_date_range": applied_date_range or {},
        }

    @staticmethod
    def _format_scope_line(report: Dict[str, Any]) -> str:
        filters = report.get("applied_filters") or {}
        dr = report.get("applied_date_range") or {}
        parts = [f"{k}: {', '.join(v)}" for k, v in filters.items() if v]
        if dr.get("start_date") or dr.get("end_date"):
            parts.append(f"Window: {dr.get('start_date') or '...'} to {dr.get('end_date') or '...'}")
        return " | ".join(parts) if parts else "All records (no active filters)"

    @classmethod
    def to_markdown(cls, report: Dict[str, Any]) -> str:
        scope_line = cls._format_scope_line(report)
        lines: List[str] = [
            f"# {report.get('title', 'SYNTRA Executive Report')}",
            "",
            f"**Objective:** {report.get('objective', '')}  ",
            f"**Domain:** {report.get('domain', '')} | **Integrity Confidence:** {report.get('confidence_pct', 0)}% | **Autonomous Verified:** {'Yes' if report.get('is_autonomous') else 'No (Review Required)'}  ",
            f"**Active Filters & Scope:** {scope_line}",
            "",
            "## Executive Summary",
            report.get("executive_summary", ""),
            "",
            "## KPI Scorecard",
            "| KPI | Table | Contract | Value | Delta | Comparison |",
            "| :--- | :--- | :--- | ---: | :--- | :--- |",
        ]
        for k in report.get("kpi_highlights", []):
            lines.append(
                f"| {_sanitize_md_text(k['name'])} | {_sanitize_md_text(k['table'])} | {_sanitize_md_text(k['contract'])} | {_sanitize_md_text(k['value'])} | {_sanitize_md_text(k['delta'])} | {_sanitize_md_text(k['comparison'])} |"
            )

        lines.extend(["", "## Dataset Grain & EDA Observations"])
        for g in report.get("table_grains", []):
            lines.append(f"- **{g['table_name']}**: {g['grain_description']} (duplicates: {g['duplicate_rows']})")
        for obs in report.get("eda_observations", []):
            lines.append(f"- {obs}")

        lines.extend(["", "## Key Analytical Findings & Statistical Evidence"])
        for f in report.get("findings", []):
            lines.append(f"- **[{f['severity'].upper()}] {f['title']}** — {f['evidence']}")

        if report.get("recommendations"):
            lines.extend(["", "## Prioritized Recommendations"])
            for r in report["recommendations"]:
                lines.append(
                    f"1. **[{r['priority']}] {r['title']}** — {r['rationale']} *(Impact: {r['expected_impact']} | Assumption: {r['assumption']})*"
                )

        dq = report.get("data_quality_summary", {})
        if dq.get("checks"):
            lines.extend(["", "## Data Quality & Preparation Log"])
            for chk in dq["checks"]:
                lines.append(f"- **{chk['status']}** — {chk['title']}: {chk['description']}")

        return "\n".join(lines)

    @classmethod
    def to_excel_bytes(
        cls,
        working_tables: Dict[str, pd.DataFrame],
        report: Dict[str, Any],
        eda_summary: Dict[str, Any],
        ledger_entries: List[Dict[str, Any]],
    ) -> bytes:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            # 1. Executive Summary & Recommendations
            exec_rows = [
                {"Section": "Objective", "Detail": report.get("objective", "")},
                {"Section": "Domain", "Detail": report.get("domain", "")},
                {"Section": "Active Filters & Scope", "Detail": cls._format_scope_line(report)},
                {"Section": "Confidence", "Detail": f"{report.get('confidence_pct', 0)}%"},
                {"Section": "Executive Summary", "Detail": report.get("executive_summary", "")},
            ]
            for f in report.get("findings", []):
                exec_rows.append({"Section": f"Finding ({f['severity']})", "Detail": f"{f['title']}: {f['evidence']}"})
            for r in report.get("recommendations", []):
                exec_rows.append({"Section": f"Recommendation ({r['priority']})", "Detail": f"{r['title']} — {r['rationale']}"})
            _sanitize_df_for_export(pd.DataFrame(exec_rows)).to_excel(writer, sheet_name="Executive_Report", index=False)

            # 2. KPI Scorecards
            kpi_df = pd.DataFrame(report.get("kpi_highlights", []))
            if not kpi_df.empty:
                _sanitize_df_for_export(kpi_df).to_excel(writer, sheet_name="KPI_Scorecards", index=False)

            # 3. Data Dictionary
            dict_df = pd.DataFrame(eda_summary.get("data_dictionary", []))
            if not dict_df.empty:
                if "allowed_aggregations" in dict_df.columns:
                    dict_df["allowed_aggregations"] = dict_df["allowed_aggregations"].apply(lambda x: ", ".join(x) if isinstance(x, list) else str(x))
                if "sample_values" in dict_df.columns:
                    dict_df["sample_values"] = dict_df["sample_values"].apply(lambda x: ", ".join(x) if isinstance(x, list) else str(x))
                _sanitize_df_for_export(dict_df).to_excel(writer, sheet_name="Data_Dictionary", index=False)

            # 4. Execution Ledger
            if ledger_entries:
                ledger_df = pd.DataFrame([
                    {
                        "seq": e.get("seq"),
                        "step_id": e.get("step_id"),
                        "action": e.get("action"),
                        "engine": e.get("engine"),
                        "autonomy_level": e.get("autonomy_level"),
                        "summary": e.get("summary"),
                        "sql_or_formula": e.get("sql_or_formula") or "",
                    }
                    for e in ledger_entries
                ])
                _sanitize_df_for_export(ledger_df).to_excel(writer, sheet_name="Execution_Ledger", index=False)

            # 5. _SYNTRA_Audit_Log (Repairs, Scope, Timestamp & Export Integrity)
            exported_at = datetime.now(timezone.utc).isoformat()
            dq = report.get("data_quality_summary") or {}
            audit_rows = [
                {"Category": "Export Metadata", "Item": "Exported At (UTC)", "Status": "INFO", "Detail": exported_at},
                {"Category": "Export Metadata", "Item": "Active Filters & Scope", "Status": "APPLIED", "Detail": cls._format_scope_line(report)},
                {"Category": "Confidence Gate", "Item": "Data Integrity Score", "Status": "VERIFIED" if report.get("is_autonomous") else "REVIEW_REQUIRED", "Detail": f"{report.get('confidence_pct', 0)}% ({dq.get('unresolved_checks', 0)} open checks)"},
            ]
            for chk in dq.get("checks", []):
                audit_rows.append({
                    "Category": "Data Quality & HITL",
                    "Item": chk.get("title", ""),
                    "Status": chk.get("status", ""),
                    "Detail": f"Choice={chk.get('selected_choice') or 'Pending'} | {chk.get('description', '')}",
                })
            for tbl_name, df in working_tables.items():
                audit_rows.append({
                    "Category": "Exported Table",
                    "Item": tbl_name,
                    "Status": "CLEANED",
                    "Detail": f"{len(df):,} rows x {len(df.columns)} columns (formula-injection escaped)",
                })
            _sanitize_df_for_export(pd.DataFrame(audit_rows)).to_excel(writer, sheet_name="_SYNTRA_Audit_Log", index=False)

            # 6. Cleaned Working Tables (safe Excel 31-char tab names + formula-injection escaped)
            for tbl_name, df in working_tables.items():
                safe_name = f"Data_{tbl_name}"[:31].replace("/", "_").replace("\\", "_").replace(":", "_")
                _sanitize_df_for_export(df).to_excel(writer, sheet_name=safe_name, index=False)

        buf.seek(0)
        return buf.read()
