"""
Verification, Anti-Hallucination & Evidence Provenance Layer for SYNTRA AI Analyst.
Implements:
- Sufficiency & abstention checks when schema lacks columns to answer a question
- Post-query ResultValidator (empty results, null ratios, prose-vs-data numeric consistency)
- 3-state confidence grading: Verified | Qualified | Insufficient
- Structured per-finding Evidence provenance records
"""

import math
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple


# Domain concepts that require specific telemetry columns to answer causally/quantitatively
CAUSAL_OR_MISSING_CONCEPTS: List[Tuple[Tuple[str, ...], Tuple[str, ...], str]] = [
    (
        ("churn", "cancel", "unsubscribe", "attrition", "retention reason", "leaving"),
        ("churn", "cancel", "retention", "status", "reason", "feedback", "exit", "nps", "cohort", "subscribed", "renew"),
        "customer churn, cancellation status, or exit-survey feedback columns",
    ),
    (
        ("sentiment", "nps", "satisfaction", "complaint", "review score", "support ticket"),
        ("sentiment", "nps", "csat", "satisfaction", "rating", "score", "review", "ticket", "comment", "feedback"),
        "customer feedback, NPS/CSAT ratings, or support ticket columns",
    ),
    (
        ("marketing attribution", "ad click", "impressions", "roas", "ctr", "click-through", "click through", "email campaign", "open rate", "campaign roi"),
        ("campaign", "channel", "click", "impression", "spend", "ad_", "utm", "marketing", "roas", "ctr", "open_rate"),
        "marketing campaign spend, clicks, impressions, or email engagement columns",
    ),
    (
        ("employee turnover", "headcount", "payroll", "salary", "employee attrition", "hiring rate"),
        ("employee", "staff", "department", "payroll", "salary", "hire", "turnover", "headcount", "hr_"),
        "HR, payroll, or employee headcount/turnover columns",
    ),
    (
        ("weather", "temperature", "rainfall", "humidity", "forecast climate"),
        ("weather", "temp", "temperature", "rain", "humidity", "climate"),
        "weather or ambient temperature sensor columns",
    ),
    (
        ("factory defect", "defect rate", "scrap rate", "manufacturing yield", "quality defect"),
        ("defect", "scrap", "yield", "factory", "plant", "qa_"),
        "manufacturing quality or defect-rate telemetry columns",
    ),
    (
        ("freight cost", "warehouse freight", "shipping cost", "delivery distance", "per km", "per mile"),
        ("freight", "shipping", "carrier", "distance", "warehouse", "km", "mile", "shipment", "logistics"),
        "freight, carrier, warehouse, or shipping distance columns",
    ),
]


class UncertaintyManager:
    """Evaluates whether the dataset can answer a question and assigns Verified / Qualified / Insufficient."""

    @classmethod
    def check_sufficiency(
        cls,
        question: str,
        schema_ctx: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Detects questions asking for unsupported concepts missing from all dataset columns.
        Returns an abstention payload if Insufficient, otherwise None.
        """
        q_low = (question or "").lower()
        tables = schema_ctx.get("tables") or {}
        all_col_names = [
            col["name"].lower()
            for tbl in tables.values()
            for col in tbl.get("columns", [])
        ]
        all_cols_joined = " ".join(all_col_names)
        findings_text = " ".join(
            f"{f.get('title', '')} {f.get('evidence', '')}".lower()
            for f in (schema_ctx.get("findings") or [])
        )

        for question_triggers, required_col_tokens, missing_desc in CAUSAL_OR_MISSING_CONCEPTS:
            if any(trig in q_low for trig in question_triggers):
                has_support = any(
                    tok in all_cols_joined or tok in findings_text
                    for tok in required_col_tokens
                )
                if not has_support:
                    available_cols = [
                        col["name"]
                        for tbl in tables.values()
                        for col in tbl.get("columns", [])
                    ][:10]
                    return {
                        "confidence_state": "Insufficient",
                        "limitation": f"Dataset lacks {missing_desc}.",
                        "narrative": (
                            f"I need to be transparent here: **the current dataset does not contain {missing_desc}**, "
                            f"so I cannot answer \"{question}\" without guessing.\n\n"
                            f"**What we do have available:** {', '.join(f'`{c}`' for c in available_cols)}.\n\n"
                            f"If you upload or join a table with those columns (for example via a shared ID or date tab), "
                            f"I can run that investigation immediately."
                        ),
                    }
        return None

    @classmethod
    def grade_confidence(
        cls,
        rows: List[Dict[str, Any]],
        schema_ctx: Dict[str, Any],
        validation: Dict[str, Any],
        active_filters: Optional[Dict[str, List[str]]] = None,
        date_range: Optional[Tuple[Optional[str], Optional[str]]] = None,
    ) -> Tuple[str, List[str]]:
        limitations: List[str] = []

        unresolved = schema_ctx.get("unresolved_hitl") or []
        if unresolved:
            limitations.append(
                f"{len(unresolved)} unresolved data-quality flag(s) open (confidence {round(float(schema_ctx.get('confidence_score', 0)) * 100)}%)."
            )
        if not rows:
            limitations.append("Query returned 0 matching rows under the active question/filters.")
            return "Insufficient", limitations

        total_rows = int(schema_ctx.get("total_rows", 0))
        if total_rows > 0 and total_rows < 30:
            limitations.append(f"Small sample size in active view ({total_rows} rows; statistical power is limited).")

        if active_filters:
            filter_desc = ", ".join(f"{k}={','.join(v)}" for k, v in active_filters.items() if v)
            if filter_desc:
                limitations.append(f"Scoped to active report filters: {filter_desc}.")
        if date_range and (date_range[0] or date_range[1]):
            limitations.append(f"Scoped to reporting window: {date_range[0] or '...'} to {date_range[1] or '...'}.")

        if validation.get("warnings"):
            limitations.extend(validation["warnings"])

        if unresolved or validation.get("warnings") or (total_rows > 0 and total_rows < 30):
            return "Qualified", limitations
        return "Verified", limitations


class ResultValidator:
    """Validates DuckDB query rows and checks narrative numbers against grounded outputs."""

    @classmethod
    def _extract_grounded_numbers(
        cls,
        rows: List[Dict[str, Any]],
        schema_ctx: Dict[str, Any],
    ) -> List[float]:
        nums: List[float] = []
        for row in rows:
            for val in row.values():
                if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
                    nums.append(float(val))
        for k in schema_ctx.get("kpi_highlights") or []:
            for s in (str(k.get("value", "")), str(k.get("delta", "")), str(k.get("comparison", ""))):
                for tok in re.findall(r"-?\d[\d,]*(?:\.\d+)?", s):
                    try:
                        nums.append(float(tok.replace(",", "")))
                    except ValueError:
                        pass
        kit = schema_ctx.get("kitagawa_drivers") or {}
        for key in ("total_variance", "total_rate_effect", "total_mix_effect"):
            if kit.get(key) is not None:
                nums.append(float(kit[key]))
        reg = schema_ctx.get("regression") or {}
        if reg.get("r_squared") is not None:
            nums.append(float(reg["r_squared"]))
            nums.append(round(float(reg["r_squared"]) * 100))
        if schema_ctx.get("total_rows") is not None:
            nums.append(float(schema_ctx["total_rows"]))
        if schema_ctx.get("confidence_score") is not None:
            nums.append(round(float(schema_ctx["confidence_score"]) * 100))
        pacing = schema_ctx.get("trend_pacing") or {}
        for key in ("active_span_days", "current_total", "daily_avg_rate", "recent_daily_rate", "prior_daily_rate", "velocity_pct"):
            if pacing.get(key) is not None:
                nums.append(float(pacing[key]))
        for m in pacing.get("milestones") or []:
            for key in ("target", "days_remaining_at_avg_flow", "days_total_from_zero", "days_remaining_at_recent_flow"):
                if m.get(key) is not None:
                    nums.append(float(m[key]))
        seg = schema_ctx.get("segment_extremes") or {}
        for d in seg.get("by_dimension") or []:
            for end_key in ("strongest", "weakest"):
                blk = d.get(end_key) or {}
                for key in ("total", "share_pct", "orders"):
                    if blk.get(key) is not None:
                        nums.append(float(blk[key]))
        hs = seg.get("highest_sold_item") or {}
        if hs.get("volume") is not None:
            nums.append(float(hs["volume"]))
        return nums

    @classmethod
    def validate(
        cls,
        rows: List[Dict[str, Any]],
        sql: str,
        schema_ctx: Dict[str, Any],
        narrative: str = "",
        is_llm_narrative: bool = False,
    ) -> Dict[str, Any]:
        warnings: List[str] = []
        null_cells = 0
        total_cells = 0
        for row in rows:
            for val in row.values():
                total_cells += 1
                if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
                    null_cells += 1

        if total_cells > 0 and (null_cells / total_cells) > 0.40:
            warnings.append(f"{round(100 * null_cells / total_cells)}% of returned cells are null/undefined.")

        if is_llm_narrative and narrative and rows:
            grounded = cls._extract_grounded_numbers(rows, schema_ctx)
            cited = re.findall(r"(?<![A-Za-z_])(\d[\d,]*(?:\.\d+)?)", narrative)
            ungrounded_count = 0
            for raw_tok in cited:
                try:
                    num = float(raw_tok.replace(",", ""))
                except ValueError:
                    continue
                # Ignore small ordinals/counts/years (1..31, 1900..2100)
                if num <= 31 or (1900 <= num <= 2100) or num == len(rows):
                    continue
                matched = any(
                    abs(num - g) <= max(0.05 * max(abs(g), 1.0), 1.0)
                    for g in grounded
                )
                if not matched:
                    ungrounded_count += 1
            if ungrounded_count >= 2:
                warnings.append(
                    "Some narrative figures did not match exact SQL result tolerances; verify numbers in the Evidence SQL drawer."
                )

        # Directional and causal claim verification (e.g. "up", "down", "because")
        if narrative and (rows or is_llm_narrative):
            n_low = narrative.lower()
            has_sig_driver = any(t.get("is_significant") for t in (schema_ctx.get("hypothesis_tests") or [])) or bool(
                (schema_ctx.get("kitagawa_drivers") or {}).get("is_statistically_significant")
            )
            if re.search(r"\b(because|caused by|proves that|directly caused)\b", n_low) and not has_sig_driver:
                warnings.append(
                    "Causal wording ('because'/'caused by') appears without statistically significant proof; treat patterns as likely associations."
                )
            pacing = schema_ctx.get("trend_pacing") or {}
            vel = pacing.get("velocity_pct")
            if isinstance(vel, (int, float)):
                claims_up = bool(re.search(r"\b(trend is up|accelerating upward|grew strongly|rose significantly)\b", n_low))
                claims_down = bool(re.search(r"\b(trend is down|declined sharply|dropped significantly|slowing down)\b", n_low))
                if claims_up and vel <= -8.0:
                    warnings.append(f"Directional mismatch: prose suggests upward momentum while verified 7d pace is {vel:+.1f}%.")
                elif claims_down and vel >= 8.0:
                    warnings.append(f"Directional mismatch: prose suggests downward momentum while verified 7d pace is {vel:+.1f}%.")

        return {
            "passed": len(warnings) == 0 and len(rows) > 0,
            "row_count": len(rows),
            "null_ratio": round(null_cells / max(1, total_cells), 3),
            "warnings": warnings,
        }


class EvidenceBuilder:
    """Constructs structured provenance metadata linking each answer to SQL, columns, and filters."""

    @classmethod
    def extract_source_columns(cls, sql: str, schema_ctx: Dict[str, Any]) -> List[str]:
        if not sql:
            return []
        known_cols = []
        seen = set()
        for tbl in (schema_ctx.get("tables") or {}).values():
            for col in tbl.get("columns", []):
                cname = col["name"]
                if cname not in seen and re.search(rf'(?:"{re.escape(cname)}"|\b{re.escape(cname)}\b)', sql, re.IGNORECASE):
                    seen.add(cname)
                    known_cols.append(cname)
        return known_cols

    @classmethod
    def build(
        cls,
        schema_ctx: Dict[str, Any],
        sql: str,
        rows: List[Dict[str, Any]],
        confidence_state: str,
        limitations: List[str],
        active_filters: Optional[Dict[str, List[str]]] = None,
        date_range: Optional[Tuple[Optional[str], Optional[str]]] = None,
        selected_chart: Optional[Dict[str, Any]] = None,
        selected_kpi: Optional[Dict[str, Any]] = None,
        answer_source: str = "offline_fallback",
    ) -> Dict[str, Any]:
        kpis = schema_ctx.get("kpis") or []
        metric_id = (selected_kpi or {}).get("name") or (kpis[0].get("name") if kpis else None)
        period_str = (
            f"{date_range[0] or '...'} to {date_range[1] or '...'}"
            if date_range and (date_range[0] or date_range[1])
            else "All available dates"
        )
        cited_tables = []
        if sql:
            for tbl_name in (schema_ctx.get("tables") or {}).keys():
                if re.search(rf'(?:"{re.escape(tbl_name)}"|\b{re.escape(tbl_name)}\b)', sql, re.IGNORECASE):
                    cited_tables.append(tbl_name)
        cited_rows_preview = []
        for idx, r in enumerate(rows[:3]):
            pairs = [
                f"{str(k).replace(chr(10), ' ')[:40]}={str(v).replace('<', '').replace('>', '').replace(chr(10), ' ')[:80]}"
                for k, v in list(r.items())[:3]
            ]
            cited_rows_preview.append(f"Row {idx + 1}: {', '.join(pairs)}")
        return {
            "query_id": f"qry_{uuid.uuid4().hex[:10]}",
            "metric_id": metric_id,
            "cited_tables": cited_tables,
            "cited_rows_preview": cited_rows_preview,
            "source_columns": cls.extract_source_columns(sql, schema_ctx),
            "filters": {k: v for k, v in (active_filters or {}).items() if v},
            "period": period_str,
            "selected_chart_title": (selected_chart or {}).get("title"),
            "selected_kpi_name": (selected_kpi or {}).get("display_name") or (selected_kpi or {}).get("name"),
            "row_count": len(rows),
            "validation_status": "passed" if confidence_state == "Verified" else confidence_state.lower(),
            "answer_source": answer_source,
            "limitations": limitations,
        }
