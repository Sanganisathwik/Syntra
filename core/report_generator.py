"""
SYNTRA Grounded Executive Report & Deliverable Generator.
Builds structured executive reports strictly from verified engine outputs (never hallucinated),
and exports formatted Markdown and multi-tab Excel (.xlsx) workbooks.
"""

import io
import json
import os
import re
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from xml.sax.saxutils import escape as _xml_escape
import pandas as pd

from core.semantic_domain import DomainClassifier


_FORMULA_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _strip_latex_tokens(text: Any) -> str:
    """Strips stray $...$ or \\(...\\) LaTeX math delimiters while preserving real $currency values."""
    s = str(text if text is not None else "")
    # Remove inline math spans that begin with a letter/underscore (e.g. $val=272,496$, $z=+2.15$)
    s = re.sub(r"\$([A-Za-z_\\][^$\n]{0,60})\$", r"\1", s)
    s = re.sub(r"\\\(\s*([^)]*?)\s*\\\)", r"\1", s)
    return s


def _sanitize_pdf_text(text: Any) -> str:
    return _xml_escape(_strip_latex_tokens(text))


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


def _summarize_open_checks(titles: List[str], limit: int = 4) -> str:
    """Groups repetitive per-column check titles into a readable, concise list without table-name noise."""
    grouped: Dict[str, List[str]] = {}
    order: List[str] = []
    for raw in titles:
        clean = str(raw or "").strip()
        if not clean:
            continue
        col_match = re.search(r"in\s+\[[^\].]+\.([^\]]+)\]", clean)
        cat = re.sub(r"\s+in\s+\[.*$", "", clean).split(":")[0].strip()
        if cat not in grouped:
            grouped[cat] = []
            order.append(cat)
        if col_match:
            col_name = col_match.group(1)
            if col_name not in grouped[cat]:
                grouped[cat].append(col_name)
    parts: List[str] = []
    for cat in order[:limit]:
        cols = grouped[cat]
        if cols:
            col_txt = ", ".join(cols[:3]) + (f" +{len(cols) - 3}" if len(cols) > 3 else "")
            parts.append(f"{cat} ({col_txt})")
        else:
            parts.append(cat)
    extra = len(order) - limit
    if extra > 0:
        parts.append(f"+{extra} more check type(s)")
    return "; ".join(parts)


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
            "You are a Principal Data Analyst writing an Executive Analytical Report Brief. "
            "Use ONLY exact numbers and units from the verified JSON payload (never invent milestones or numbers). "
            "Match currency ($) and percentage (%) signs accurately. Do NOT use LaTeX $...$ math delimiters, "
            "internal test scores, or generic filler phrases like 'anchored by baseline metrics'. "
            "Make trends, daily run-rate, strongest vs weakest segments, highest sold product, and data-quality risks crystal clear. "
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
        domain_display = DomainClassifier.display_label(domain)
        is_currency_kpi = (
            trend_pacing.get("format_type") == "CURRENCY"
            if trend_pacing
            else bool(primary_kpi and primary_kpi.get("format_type") == "CURRENCY")
        )
        rate_prefix = "$" if is_currency_kpi else ""

        headline_parts: List[str] = []
        if primary_kpi:
            delta_str = primary_kpi.get("delta_display") or ""
            delta_clause = f" ({delta_str})" if delta_str and delta_str not in ("Baseline", "N/A") else ""
            headline_parts.append(
                f"Primary KPI {primary_kpi['display_name']} totals {primary_kpi['value_formatted']}{delta_clause}."
            )
        if trend_pacing:
            pace_window_lbl = "recent 30-day pace" if trend_pacing["complete_days_used"] >= 60 else "recent 7-day pace"
            headline_parts.append(
                f"Daily flow averages {rate_prefix}{trend_pacing['daily_avg_rate']:,.2f}/day across {trend_pacing['active_span_days']:,} historical days "
                f"({trend_pacing['velocity_label'].lower()} at {trend_pacing['velocity_pct']:+.1f}%, {pace_window_lbl}: {rate_prefix}{trend_pacing['recent_daily_rate']:,.2f}/day)."
            )
        if investigation.get("findings"):
            headline_parts.append(investigation["findings"][0]["title"] + ".")
        if unresolved:
            headline_parts.append(
                f"Reconciliation required: {len(unresolved)} open data-quality check(s) hold integrity confidence at {round(confidence_score * 100)}%."
            )
        else:
            headline_parts.append(f"All integrity contracts verified ({round(confidence_score * 100)}% confidence).")

        deterministic_summary = " ".join(headline_parts)
        deterministic_outlook = (
            f"Over {trend_pacing['date_min']} to {trend_pacing['date_max']} ({trend_pacing['complete_days_used']:,} complete days), "
            f"{trend_pacing['kpi_name']} averaged {rate_prefix}{trend_pacing['daily_avg_rate']:,.2f}/day "
            f"(recent pace: {rate_prefix}{trend_pacing['recent_daily_rate']:,.2f}/day, {trend_pacing['velocity_label']})."
            if trend_pacing
            else "No time-indexed column was available to compute daily velocity and goal pacing."
        )
        precision_highlights: List[str] = []
        if segment_extremes.get("by_dimension"):
            dim_ex = segment_extremes["by_dimension"][0]
            precision_highlights.append(
                f"Strongest {dim_ex['dimension']}: {dim_ex['strongest']['segment']} ({rate_prefix}{dim_ex['strongest']['total']:,.2f}, {dim_ex['strongest']['share_pct']}%) "
                f"vs. Weakest: {dim_ex['weakest']['segment']} ({rate_prefix}{dim_ex['weakest']['total']:,.2f}, {dim_ex['weakest']['share_pct']}%)."
            )
        if segment_extremes.get("highest_sold_item"):
            hs = segment_extremes["highest_sold_item"]
            precision_highlights.append(
                f"Highest sold {hs['dimension']}: {hs['item']} ({hs['volume']:,.0f} {hs['volume_col'].replace('_', ' ')})."
            )
        if trend_pacing and is_currency_kpi and trend_pacing.get("milestones"):
            next_m = next(
                (m for m in trend_pacing["milestones"] if float(m.get("days_remaining_at_avg_flow") or 0) > 0),
                None,
            )
            if next_m:
                tgt_label = f"${int(next_m['target'] / 1_000_000)}M" if next_m["target"] >= 1_000_000 else f"${next_m['target']:,.0f}"
                precision_highlights.append(
                    f"At current pace ({rate_prefix}{trend_pacing['daily_avg_rate']:,.2f}/day), reaching {tgt_label} requires ~{next_m['days_remaining_at_avg_flow']:,.1f} additional days."
                )

        gemini_brief = cls._synthesize_gemini_brief(
            objective=objective,
            domain=domain_display,
            confidence_score=confidence_score,
            hero_kpis=hero_kpis,
            investigation=investigation,
            kitagawa_drivers=kitagawa_drivers,
            unresolved_count=len(unresolved),
        )

        strict_autonomous = bool(is_autonomous) and len(unresolved) == 0 and round(confidence_score * 100) >= 85
        report_title = (
            "Verified Executive Analytical Report"
            if strict_autonomous
            else "Executive Analytical Report (Draft — Unreconciled)"
        )

        return {
            "title": report_title,
            "objective": objective,
            "domain": domain,
            "domain_display": domain_display,
            "confidence_pct": round(confidence_score * 100),
            "is_autonomous": strict_autonomous,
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
        domain_label = report.get("domain_display") or DomainClassifier.display_label(str(report.get("domain", "")))
        unresolved_cnt = int((report.get("data_quality_summary") or {}).get("unresolved_checks") or 0)
        is_verified_clean = bool(report.get("is_autonomous")) and unresolved_cnt == 0 and int(report.get("confidence_pct") or 0) >= 85
        lines: List[str] = [
            f"# {report.get('title', 'Verified Executive Analytical Report')}",
            "",
            f"**Objective:** {report.get('objective', '')}  ",
            f"**Domain:** {domain_label} | **Integrity Confidence:** {report.get('confidence_pct', 0)}% | **Verification Status:** {'Verified Autonomous' if is_verified_clean else 'Draft — Review Required'}  ",
            f"**Active Filters & Scope:** {scope_line}",
            "",
            "## Executive Summary",
            _strip_latex_tokens(report.get("executive_summary", "")),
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

    @classmethod
    def to_pdf_bytes(
        cls,
        report: Dict[str, Any],
        chart_images: Optional[List[Dict[str, Any]]] = None,
        custom_title: Optional[str] = None,
        custom_note: Optional[str] = None,
    ) -> bytes:
        """
        Generates a formatted Verified Executive Brief PDF document strictly from
        grounded report data (scorecards, embedded chart visuals, findings, and warnings).
        """
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        buf = io.BytesIO()
        doc_title = str(custom_title or report.get("title") or "Verified Executive Report")
        doc = SimpleDocTemplate(
            buf,
            pagesize=LETTER,
            leftMargin=0.6 * inch,
            rightMargin=0.6 * inch,
            topMargin=0.6 * inch,
            bottomMargin=0.6 * inch,
            title=doc_title,
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "VerifiedTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=colors.HexColor("#0F172A"),
            alignment=0,
            spaceAfter=4,
        )
        meta_style = ParagraphStyle(
            "VerifiedMeta",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#475569"),
            spaceAfter=10,
        )
        heading_style = ParagraphStyle(
            "VerifiedHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=colors.HexColor("#0F766E"),
            spaceBefore=12,
            spaceAfter=6,
            keepWithNext=True,
        )
        body_style = ParagraphStyle(
            "VerifiedBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=6,
        )
        small_style = ParagraphStyle(
            "VerifiedSmall",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#334155"),
        )

        story: List[Any] = []
        dq = report.get("data_quality_summary") or {}
        unresolved_cnt = int(dq.get("unresolved_checks") or 0)
        conf_pct = int(report.get("confidence_pct") or 0)
        is_verified_clean = bool(report.get("is_autonomous")) and unresolved_cnt == 0 and conf_pct >= 85

        raw_title = str(custom_title or report.get("title") or "Executive Analytical Report")
        badge_prefix = "Verified Brief" if is_verified_clean else "DRAFT — UNRECONCILED"
        story.append(Paragraph(f"{badge_prefix} · {_sanitize_pdf_text(raw_title)}", title_style))

        scope_line = cls._format_scope_line(report)
        domain_label = report.get("domain_display") or DomainClassifier.display_label(str(report.get("domain", "GENERAL")))
        kpis = report.get("kpi_highlights") or []
        source_tables = list(dict.fromkeys(str(k.get("table", "")).strip() for k in kpis if k.get("table")))
        source_line = ", ".join(source_tables) if source_tables else "Primary Dataset"
        status_txt = "Autonomous Verified" if is_verified_clean else "Review Required"
        meta_html = (
            f"<b>Domain:</b> {_sanitize_pdf_text(domain_label)} &nbsp;|&nbsp; "
            f"<b>Integrity:</b> {conf_pct}% ({status_txt}) &nbsp;|&nbsp; "
            f"<b>Generated:</b> {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}<br/>"
            f"<b>Source Table(s):</b> {_sanitize_pdf_text(source_line)} &nbsp;|&nbsp; "
            f"<b>Scope &amp; Filters:</b> {_sanitize_pdf_text(scope_line)}"
        )
        story.append(Paragraph(meta_html, meta_style))

        if not is_verified_clean:
            open_titles = [
                str(chk.get("title", "Open check"))
                for chk in (dq.get("checks") or [])
                if chk.get("status") != "Resolved"
            ]
            grouped_summary = _summarize_open_checks(open_titles, limit=4)
            named_clause = f" ({_sanitize_pdf_text(grouped_summary)})" if grouped_summary else ""
            story.append(
                Paragraph(
                    f"<b>Data Quality Warning:</b> {unresolved_cnt} open verification check(s){named_clause}. "
                    "Approve HITL repairs before external distribution.",
                    ParagraphStyle(
                        "VerifiedWarn",
                        parent=body_style,
                        backColor=colors.HexColor("#FEF3C7"),
                        borderPadding=6,
                        textColor=colors.HexColor("#92400E"),
                    ),
                )
            )

        story.append(Paragraph("Executive Summary", heading_style))
        story.append(Paragraph(_sanitize_pdf_text(report.get("executive_summary", "")), body_style))
        if report.get("trend_outlook"):
            story.append(Paragraph(_sanitize_pdf_text(report["trend_outlook"]), meta_style))
        note_text = str(custom_note or report.get("custom_note") or "").strip()
        if note_text:
            story.append(
                Paragraph(
                    f"<b>Analyst Note:</b> {_sanitize_pdf_text(note_text)}",
                    ParagraphStyle(
                        "VerifiedNote",
                        parent=body_style,
                        backColor=colors.HexColor("#F0FDFA"),
                        borderPadding=6,
                        textColor=colors.HexColor("#115E59"),
                    ),
                )
            )

        if kpis:
            story.append(Paragraph("KPI Scorecard", heading_style))
            has_deltas = any(
                (str(k.get("delta", "")) not in ("", "Baseline", "N/A", "—"))
                or (str(k.get("comparison", "")) not in ("", "N/A", "—"))
                for k in kpis[:10]
            )
            def _fmt_contract(raw_c: Any) -> str:
                c = str(raw_c or "").upper().strip()
                c = c.replace("WEIGHTED AVG", "WTD AVG").replace("COUNT DISTINCT", "DISTINCT CNT")
                return c

            if has_deltas:
                tbl_data = [["Metric", "Contract", "Current", "Delta", "Baseline"]]
                for k in kpis[:10]:
                    tbl_data.append([
                        Paragraph(_sanitize_pdf_text(k.get("name", "")), small_style),
                        Paragraph(_sanitize_pdf_text(_fmt_contract(k.get("contract", ""))), small_style),
                        Paragraph(_sanitize_pdf_text(k.get("value", "")), small_style),
                        Paragraph(_sanitize_pdf_text(k.get("delta", "")), small_style),
                        Paragraph(_sanitize_pdf_text(k.get("comparison", "")), small_style),
                    ])
                col_widths = [2.2 * inch, 1.05 * inch, 1.25 * inch, 1.25 * inch, 1.5 * inch]
            else:
                tbl_data = [["Metric", "Contract", "Current Value"]]
                for k in kpis[:10]:
                    tbl_data.append([
                        Paragraph(_sanitize_pdf_text(k.get("name", "")), small_style),
                        Paragraph(_sanitize_pdf_text(_fmt_contract(k.get("contract", ""))), small_style),
                        Paragraph(_sanitize_pdf_text(k.get("value", "")), small_style),
                    ])
                col_widths = [3.8 * inch, 1.45 * inch, 2.0 * inch]

            t = Table(tbl_data, colWidths=col_widths, repeatRows=1)
            t.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            story.append(t)

        valid_charts = [c for c in (chart_images or []) if isinstance(c, dict) and c.get("png_bytes")]
        if valid_charts:
            chart_cells: List[Any] = []
            for ch in valid_charts[:6]:
                ch_title = _sanitize_pdf_text(ch.get("title") or "Chart")
                ch_sub = _sanitize_pdf_text(ch.get("subtitle") or "")
                try:
                    img_flow = Image(io.BytesIO(ch["png_bytes"]), width=3.45 * inch, height=1.95 * inch, kind="proportional")
                    cell_stack = [
                        Paragraph(f"<b>{ch_title}</b>", small_style),
                        Paragraph(ch_sub, ParagraphStyle("ChSub", parent=small_style, fontSize=7.5, textColor=colors.HexColor("#64748B"))),
                        Spacer(1, 0.04 * inch),
                        img_flow,
                    ]
                    chart_cells.append(cell_stack)
                except Exception:
                    continue

            if chart_cells:
                rows: List[List[Any]] = []
                for idx in range(0, len(chart_cells), 2):
                    left_cell = chart_cells[idx]
                    right_cell = chart_cells[idx + 1] if (idx + 1) < len(chart_cells) else ""
                    rows.append([left_cell, right_cell])
                chart_grid = Table(rows, colWidths=[3.62 * inch, 3.62 * inch])
                chart_grid.setStyle(
                    TableStyle([
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ])
                )
                story.append(
                    KeepTogether([
                        Paragraph("Visual Drivers & Dashboard Charts", heading_style),
                        chart_grid,
                    ])
                )

        findings = report.get("findings") or []
        if findings:
            story.append(Paragraph("Likely Drivers & Analytical Evidence", heading_style))
            for f in findings[:8]:
                rcp = (f.get("receipt") or {}).get("receipt_id") or ""
                rcp_tag = f" [{_sanitize_pdf_text(rcp)}]" if rcp else ""
                sev = _sanitize_pdf_text(str(f.get("severity", "info")).upper())
                ftitle = _sanitize_pdf_text(f.get("title", ""))
                ev = _sanitize_pdf_text(f.get("plain_summary") or f.get("evidence") or "")
                story.append(Paragraph(f"<b>[{sev}] {ftitle}</b>{rcp_tag} — {ev}", body_style))

        recs = report.get("recommendations") or []
        if recs:
            story.append(Paragraph("Recommended Decisions", heading_style))
            prio_map = {"P0": "CRITICAL · P0", "P1": "HIGH · P1", "P2": "MEDIUM · P2"}
            for idx, r in enumerate(recs[:6], start=1):
                raw_pr = str(r.get("priority", "P1")).upper()
                pr = _sanitize_pdf_text(prio_map.get(raw_pr, raw_pr))
                rt = _sanitize_pdf_text(r.get("title", ""))
                rat = _sanitize_pdf_text(r.get("rationale", ""))
                imp = _sanitize_pdf_text(r.get("expected_impact", ""))
                story.append(Paragraph(f"{idx}. <b>[{pr}] {rt}</b> — {rat} <i>(Impact: {imp})</i>", body_style))

        story.append(Spacer(1, 0.15 * inch))
        footer_text = (
            "Verified Autonomous AI Data Analyst · Grounded by deterministic DuckDB execution"
            if is_verified_clean
            else "Unreconciled Draft · Grounded by deterministic DuckDB execution · Resolve open data checks before distribution"
        )
        story.append(
            Paragraph(
                footer_text,
                ParagraphStyle("Footer", parent=small_style, textColor=colors.HexColor("#64748B")),
            )
        )
        doc.build(story)
        buf.seek(0)
        return buf.read()
