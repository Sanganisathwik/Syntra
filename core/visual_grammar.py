"""
Visual Grammar & Deterministic Dashboard Layout Engine.
Outputs typed DashboardSpec JSON contracts (for FastAPI + Next.js ECharts)
and Plotly Figure objects (for Streamlit staging harness).
"""

import re
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from typing import Dict, List, Any, Optional, Tuple
from core.kpi_engine import KPICandidate
from core.relational_graph import RelationalGraph
from core.statistical_core import StatisticalCore
from core.type_fingerprinter import ColumnProfile, ColumnRole
from core.dashboard_spec import (
    AnomalyMarker,
    ChartSeries,
    ChartSpec,
    ColumnProfileSpec,
    DashboardSpec,
    HeroKPI,
    HITLCardSpec,
    HITLOption,
    JoinEdgeSpec,
    KitagawaSegment,
    KitagawaSummary,
)


class VisualGrammarEngine:
    # 21st.dev / Awwwards Electric Cobalt & Midnight Palette
    ELECTRIC_BLUE = "#2563EB"
    COBALT_DARK = "#1E3A8A"
    CYAN_GLOW = "#06B6D4"
    PURPLE_ACCENT = "#6366F1"
    AMBER_ACCENT = "#F59E0B"
    SLATE_900 = "#0F172A"
    SLATE_700 = "#334155"
    SLATE_400 = "#94A3B8"
    SLATE_200 = "#E2E8F0"
    BG_CARD = "#FFFFFF"

    PALETTE = ["#2563EB", "#06B6D4", "#0F172A", "#6366F1", "#F59E0B", "#94A3B8"]

    @classmethod
    def _find_date_col(
        cls,
        table_name: str,
        df: pd.DataFrame,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[str]:
        for c, prof in profiles.get(table_name, {}).items():
            if prof.role == ColumnRole.TIMESTAMP and c in df.columns:
                return c
        return None

    @classmethod
    def _aggregate_series_by_contract(
        cls,
        df: pd.DataFrame,
        col_name: str,
        metric_type: str,
        profiles: Dict[str, ColumnProfile],
        date_col: Optional[str] = None,
    ) -> float:
        if col_name not in df.columns:
            return 0.0
        series = pd.to_numeric(df[col_name], errors="coerce").dropna()
        if series.empty:
            return 0.0

        prof = profiles.get(col_name)
        pref_agg = prof.allowed_aggregations[0] if prof and prof.allowed_aggregations else None
        if pref_agg == "MEAN":
            return float(series.mean())
        if pref_agg == "MEDIAN":
            return float(series.median())

        if metric_type == "ADDITIVE":
            return float(series.sum())

        if metric_type == "STOCK":
            if date_col and date_col in df.columns:
                df_tmp = df[[date_col, col_name]].copy()
                df_tmp[date_col] = pd.to_datetime(df_tmp[date_col], errors="coerce")
                df_tmp[col_name] = pd.to_numeric(df_tmp[col_name], errors="coerce")
                df_tmp = df_tmp.dropna(subset=[date_col, col_name]).sort_values(by=date_col)
                if not df_tmp.empty:
                    return float(df_tmp[col_name].iloc[-1])
            return float(series.iloc[-1])

        col_low = col_name.lower()
        is_unit_price = "price" in col_low or "unit_cost" in col_low or "unit cost" in col_low
        weight_tokens = (
            ("units", "quantity", "qty", "sold", "volume", "revenue", "sales", "total", "gross", "amount")
            if is_unit_price
            else ("revenue", "sales", "total", "gross", "amount", "spend", "units", "quantity", "clicks", "visitors")
        )
        weight_col = None
        for tok in weight_tokens:
            weight_col = next(
                (
                    c for c, prof in profiles.items()
                    if prof.role == ColumnRole.ADDITIVE_METRIC
                    and c != col_name
                    and c in df.columns
                    and tok in c.lower()
                ),
                None,
            )
            if weight_col:
                break
        if weight_col:
            valid = df[[col_name, weight_col]].copy()
            valid[col_name] = pd.to_numeric(valid[col_name], errors="coerce")
            valid[weight_col] = pd.to_numeric(valid[weight_col], errors="coerce")
            valid = valid.dropna()
            total_w = valid[weight_col].sum()
            if total_w > 0:
                return float((valid[col_name] * valid[weight_col]).sum() / total_w)

        return float(series.mean())

    @staticmethod
    def _is_count_entity_kpi(kpi: KPICandidate) -> bool:
        return kpi.metric_type == "SYNTHETIC" and len(kpi.source_columns) == 1

    @staticmethod
    def _compute_boolean_flag_rate(series: pd.Series) -> float:
        s = series.dropna().astype(str).str.strip().str.lower()
        if s.empty:
            return 0.0
        truthy = {"true", "1", "1.0", "yes", "y", "t", "primary", "active"}
        return float(s.isin(truthy).mean())

    @classmethod
    def _compute_synthetic_value(
        cls,
        kpi: KPICandidate,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        subset_df: Optional[pd.DataFrame] = None,
    ) -> float:
        s_cols = kpi.source_columns
        if len(s_cols) == 1:
            c1 = s_cols[0]
            t1 = kpi.source_tables[0] if kpi.source_tables else kpi.table_name
            df1 = subset_df if subset_df is not None else tables.get(t1)
            if df1 is None or c1 not in df1.columns:
                return 0.0
            if (kpi.formula_expr or "").startswith("RATE("):
                return cls._compute_boolean_flag_rate(df1[c1])
            if kpi.is_count_distinct_denom or not pd.api.types.is_numeric_dtype(df1[c1]):
                return float(df1[c1].dropna().nunique())
            return float(pd.to_numeric(df1[c1], errors="coerce").fillna(0).sum())

        if len(s_cols) != 2:
            return 0.0
        c1, c2 = s_cols
        t1 = kpi.source_tables[0] if len(kpi.source_tables) >= 1 else kpi.table_name
        t2 = kpi.source_tables[1] if len(kpi.source_tables) >= 2 else t1

        df1 = subset_df if subset_df is not None else tables.get(t1)
        df2 = subset_df if subset_df is not None else tables.get(t2)
        if df1 is None or df2 is None or c1 not in df1.columns or c2 not in df2.columns:
            return 0.0

        if subset_df is None and t1 != t2:
            d1 = cls._find_date_col(t1, df1, profiles)
            d2 = cls._find_date_col(t2, df2, profiles)
            if d1 and d2:
                aligned = RelationalGraph.align_tables_by_date(
                    df_left=df1,
                    left_date_col=d1,
                    left_metric_col=c1,
                    df_right=df2,
                    right_date_col=d2,
                    right_metric_col=c2,
                    freq="D",
                    right_is_identifier=kpi.is_count_distinct_denom,
                )
                if not aligned.empty and aligned["denominator"].sum() > 0:
                    return float(aligned["numerator"].sum() / aligned["denominator"].sum())

        if t1 == t2 and kpi.is_count_distinct_denom and not kpi.name.startswith("derived_aov"):
            paired = df1[[c1, c2]].copy()
            paired[c1] = pd.to_numeric(paired[c1], errors="coerce")
            paired = paired.dropna(subset=[c1, c2])
            num_val = float(paired[c1].sum())
            denom_val = float(paired[c2].nunique())
        else:
            num_val = float(pd.to_numeric(df1[c1], errors="coerce").fillna(0).sum())
            if kpi.is_count_distinct_denom or not pd.api.types.is_numeric_dtype(df2[c2]):
                denom_val = float(df2[c2].dropna().nunique())
            else:
                denom_val = float(pd.to_numeric(df2[c2], errors="coerce").fillna(0).sum())

        if denom_val == 0 and "/" in (kpi.formula_expr or "/"):
            return 0.0

        if kpi.name == "derived_gross_margin_pct":
            return float((num_val - denom_val) / num_val) if num_val != 0 else 0.0

        expr = (kpi.formula_expr or "").strip()
        if expr and kpi.name.startswith("custom_"):
            # Strip optional SUM(...) wrappers for deterministic arithmetic on aggregated operands
            if f"{c1}" in expr and f"{c2}" in expr:
                after_c1 = expr.split(c1, 1)[1].split(c2, 1)[0]
                if "-" in after_c1 and "/" in expr and expr.count(c1) >= 2:
                    return float((num_val - denom_val) / num_val) if num_val != 0 else 0.0
                if "-" in after_c1:
                    return float(num_val - denom_val)
                if "+" in after_c1:
                    return float(num_val + denom_val)
                if "*" in after_c1:
                    return float(num_val * denom_val)

        return float(num_val / denom_val) if denom_val != 0 else 0.0

    @classmethod
    def _compute_window_comparison(
        cls,
        df: pd.DataFrame,
        date_col: str,
        kpi: KPICandidate,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Tuple[Optional[float], Optional[float], Optional[float], str]:
        df_dt = df.copy()
        df_dt[date_col] = pd.to_datetime(df_dt[date_col], errors="coerce")
        df_dt = df_dt.dropna(subset=[date_col]).sort_values(by=date_col)
        if len(df_dt) < 4:
            return None, None, None, ""

        min_d = df_dt[date_col].min()
        max_d = df_dt[date_col].max()
        span_days = (max_d - min_d).days
        if span_days < 2:
            return None, None, None, ""

        if span_days >= 60:
            window = pd.Timedelta(days=30)
            label = "30d/30d"
        elif span_days >= 14:
            window = pd.Timedelta(days=7)
            label = "7d/7d"
        else:
            window = pd.Timedelta(days=max(1, span_days // 2))
            label = "PoP"

        curr_start = max_d - window
        prev_start = max_d - (window * 2)

        curr_df = df_dt[(df_dt[date_col] > curr_start) & (df_dt[date_col] <= max_d)]
        prev_df = df_dt[(df_dt[date_col] > prev_start) & (df_dt[date_col] <= curr_start)]

        if curr_df.empty or prev_df.empty:
            return None, None, None, ""

        tbl_prof = profiles.get(kpi.table_name, {})
        if kpi.metric_type == "SYNTHETIC":
            if len(kpi.source_tables) == 2 and kpi.source_tables[0] != kpi.source_tables[1]:
                return None, None, None, ""
            p1_val = cls._compute_synthetic_value(kpi, tables, profiles, subset_df=prev_df)
            p2_val = cls._compute_synthetic_value(kpi, tables, profiles, subset_df=curr_df)
        else:
            p1_val = cls._aggregate_series_by_contract(prev_df, kpi.name, kpi.metric_type, tbl_prof, date_col)
            p2_val = cls._aggregate_series_by_contract(curr_df, kpi.name, kpi.metric_type, tbl_prof, date_col)

        if p1_val == 0:
            return p1_val, p2_val, None, ""

        pct_change = ((p2_val - p1_val) / abs(p1_val)) * 100.0
        return p1_val, p2_val, pct_change, label

    @classmethod
    def _compute_calendar_delta(
        cls,
        df: pd.DataFrame,
        date_col: str,
        kpi: KPICandidate,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Tuple[Optional[float], Optional[float], str]:
        p1_val, _, pct_change, label = cls._compute_window_comparison(df, date_col, kpi, tables, profiles)
        return p1_val, pct_change, label

    @classmethod
    def _build_sparkline(
        cls,
        df: pd.DataFrame,
        date_col: Optional[str],
        kpi: KPICandidate,
        profiles: Dict[str, ColumnProfile],
    ) -> List[float]:
        if not date_col or date_col not in df.columns:
            return []
        try:
            if cls._is_count_entity_kpi(kpi) and kpi.is_count_distinct_denom:
                src_col = kpi.source_columns[0]
                if src_col not in df.columns:
                    return []
                tmp = df[[date_col, src_col]].copy()
                tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
                tmp = tmp.dropna().sort_values(by=date_col)
                if len(tmp) < 3:
                    return []
                span_days = (tmp[date_col].max() - tmp[date_col].min()).days
                freq = "D" if span_days <= 30 else "W-MON" if span_days <= 180 else "ME"
                s = tmp.set_index(date_col)[src_col].resample(freq).nunique()
                return [round(float(v), 2) for v in s.dropna().tail(12).tolist()]

            if kpi.name not in df.columns:
                return []
            tmp = df[[date_col, kpi.name]].copy()
            tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
            tmp[kpi.name] = pd.to_numeric(tmp[kpi.name], errors="coerce")
            tmp = tmp.dropna().sort_values(by=date_col)
            if len(tmp) < 3:
                return []
            span_days = (tmp[date_col].max() - tmp[date_col].min()).days
            freq = "D" if span_days <= 30 else "W-MON" if span_days <= 180 else "ME"
            resampler = tmp.set_index(date_col)[kpi.name].resample(freq)
            if kpi.metric_type == "ADDITIVE":
                s = resampler.sum()
            elif kpi.metric_type == "STOCK":
                s = resampler.last().ffill()
            else:
                s = resampler.mean()
            return [round(float(v), 2) for v in s.dropna().tail(12).tolist()]
        except Exception:
            return []

    @classmethod
    def build_scorecards(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpis: List[KPICandidate],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> List[Dict[str, Any]]:
        scorecards = []
        top_kpis = kpis[:12]

        for kpi in top_kpis:
            df = tables.get(kpi.table_name)
            if df is None or df.empty:
                continue

            date_col = cls._find_date_col(kpi.table_name, df, profiles)
            tbl_prof = profiles.get(kpi.table_name, {})

            if kpi.metric_type == "SYNTHETIC":
                val = cls._compute_synthetic_value(kpi, tables, profiles)
            else:
                val = cls._aggregate_series_by_contract(df, kpi.name, kpi.metric_type, tbl_prof, date_col)

            prev_val, curr_val, pct_change, window_label = (None, None, None, "")
            if date_col:
                prev_val, curr_val, pct_change, window_label = cls._compute_window_comparison(
                    df, date_col, kpi, tables, profiles
                )

            trend_dir = (
                "UP" if (pct_change is not None and pct_change > 0)
                else "DOWN" if (pct_change is not None and pct_change < 0)
                else "NEUTRAL"
            )

            def _fmt_scalar(v: float) -> str:
                if kpi.format_type == "CURRENCY":
                    return f"${v:,.0f}" if abs(v) >= 1000 else f"${v:,.2f}"
                if kpi.format_type == "PERCENTAGE":
                    return f"{v * 100:.1f}%" if abs(v) <= 1.0 else f"{v:.1f}%"
                return f"{v:,.0f}" if abs(v) >= 10 else f"{v:,.2f}"

            formatted_val = _fmt_scalar(val)
            if prev_val is None:
                formatted_prev = "N/A"
            elif kpi.metric_type == "ADDITIVE" and curr_val is not None:
                formatted_prev = f"{_fmt_scalar(prev_val)} → {_fmt_scalar(curr_val)} ({window_label})"
            else:
                formatted_prev = _fmt_scalar(prev_val)

            pct_formatted = f"{pct_change:+.1f}% {window_label}".strip() if pct_change is not None else "Baseline"
            sparkline = cls._build_sparkline(df, date_col, kpi, tbl_prof)
            if kpi.metric_type == "SYNTHETIC":
                formula_txt = kpi.formula_expr or f"Derived from {', '.join(kpi.source_columns)}"
                sql_preview = f'SELECT {formula_txt} FROM "{kpi.table_name}"'
            elif kpi.metric_type == "INTENSIVE":
                formula_txt = f"Weighted / Mean of {kpi.name}"
                sql_preview = f'SELECT AVG(CAST("{kpi.name}" AS DOUBLE)) FROM "{kpi.table_name}"'
            elif kpi.metric_type == "STOCK":
                formula_txt = f"Point-in-time LAST({kpi.name})"
                sql_preview = f'SELECT "{kpi.name}" FROM "{kpi.table_name}" ORDER BY "{date_col or "rowid"}" DESC LIMIT 1'
            else:
                formula_txt = f"SUM({kpi.name})"
                sql_preview = f'SELECT ROUND(SUM(CAST("{kpi.name}" AS DOUBLE)), 2) FROM "{kpi.table_name}"'

            scorecards.append({
                "kpi_name": kpi.name,
                "display_name": kpi.display_name,
                "table_name": kpi.table_name,
                "value_raw": round(float(val), 4),
                "value_formatted": formatted_val,
                "prev_formatted": formatted_prev,
                "pct_change": round(float(pct_change), 2) if pct_change is not None else None,
                "pct_formatted": pct_formatted,
                "delta_display": pct_formatted,
                "window_label": window_label,
                "trend_dir": trend_dir,
                "role": kpi.role,
                "metric_type": kpi.metric_type,
                "contract_badge": kpi.contract_badge,
                "format_type": kpi.format_type,
                "sparkline": sparkline,
                "math_provenance": {
                    "formula": formula_txt,
                    "sql_preview": sql_preview,
                    "rows_used": int(len(df)),
                    "date_window": window_label or "All available dates",
                    "source_columns": list(kpi.source_columns),
                },
            })

        return scorecards

    # ------------------------------------------------------------------
    # Declarative ChartSpec JSON Builders (Step 7 + Multi-Dimensional BI)
    # ------------------------------------------------------------------
    CALENDAR_DIM_ORDER = {
        "q1": 1, "q2": 2, "q3": 3, "q4": 4,
        "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
        "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
        "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
        "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    }

    @classmethod
    def _is_calendar_dim(cls, col_name: str) -> bool:
        c = col_name.lower().strip()
        return any(tok in c for tok in ("quarter", "qtr", "month", "year", "week", "weekday", "time", "hour"))

    GEO_STORE_KEYWORDS = ("market", "country", "city", "branch", "region", "state", "store", "territory", "zone")

    @classmethod
    def _is_geo_store_dim(cls, col_name: str) -> bool:
        c = col_name.lower().replace("_", " ").strip()
        return any(kw in c for kw in cls.GEO_STORE_KEYWORDS)

    @classmethod
    def _rank_dimensions(
        cls,
        df: pd.DataFrame,
        table_name: str,
        profiles: Dict[str, Dict[str, ColumnProfile]],
        max_unique: int = 200,
    ) -> List[str]:
        """Ranks categorical dimensions by analytical priority (business & geo/store segments first, calendar dims after)."""
        tbl_prof = profiles.get(table_name, {})
        priority_keywords = [
            "product", "category", "line", "branch", "market", "country", "city",
            "region", "channel", "segment", "lead", "source", "department", "dept",
            "title", "status", "stage", "payment", "customer", "tier", "type", "role",
            "owner", "primary", "priority", "industry", "gender",
        ]
        scored: List[Tuple[int, str]] = []
        for col, prof in tbl_prof.items():
            if prof.role != ColumnRole.DIMENSION or col not in df.columns:
                continue
            c_low = col.lower().replace("_", " ")
            if any(ft in c_low for ft in ("note", "comment", "description", "remark", "memo", "feedback")):
                continue
            n_u = int(df[col].nunique(dropna=True))
            min_u = 1 if cls._is_geo_store_dim(col) else 2
            if not (min_u <= n_u <= max_unique):
                continue
            # Skip raw high-cardinality time-of-day, PII, or multi-word free-text columns
            if "time" in c_low and n_u > 12:
                continue
            if n_u > 25 and any(pii in c_low for pii in ("email", "phone", "mobile", "first name", "last name", "street", "address")):
                continue
            s_sample = df[col].dropna().astype(str).head(50)
            if not s_sample.empty and float(s_sample.str.split().str.len().mean()) > 4.2:
                continue
            score = 50
            for idx, kw in enumerate(priority_keywords):
                if kw in c_low:
                    score += 30 - idx
                    break
            if cls._is_calendar_dim(col):
                score -= 20
            if 2 <= n_u <= 12:
                score += 10
            scored.append((score, col))

        # Fallback: when a table (or current filter slice) has < 2 active categorical dimensions,
        # promote discrete human-readable tiers first (contract_term_months, tier, etc.), then foreign-key IDs.
        if len(scored) < 2:
            existing_cols = {c for _, c in scored}
            for col, prof in tbl_prof.items():
                if col in existing_cols or col not in df.columns or prof.role == ColumnRole.PRIMARY_KEY:
                    continue
                n_u = int(df[col].nunique(dropna=True))
                c_low = col.lower().replace("_", " ")
                if prof.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC) and 2 <= n_u <= 12 and any(tok in c_low for tok in ("term", "month", "tier", "rating", "level", "plan", "year", "qty")):
                    scored.append((35, col))
                elif prof.role == ColumnRole.FOREIGN_KEY and 2 <= n_u <= max(350, max_unique):
                    samp_vals = df[col].dropna().astype(str).head(10).tolist()
                    looks_opaque_id = bool(samp_vals) and all(len(v) >= 12 and " " not in v for v in samp_vals)
                    fk_score = 12 if looks_opaque_id else (26 if "owner" in c_low or "rep" in c_low or "account" in c_low else 18)
                    scored.append((fk_score, col))

        scored.sort(key=lambda x: -x[0])
        return [col for _, col in scored]

    @classmethod
    def _sort_dimension_frame(cls, agg_df: pd.DataFrame, dim_col: str, sort_metric: str) -> pd.DataFrame:
        if cls._is_calendar_dim(dim_col):
            def _cal_key(val: Any) -> Tuple[int, float, str]:
                s = str(val).strip().lower()
                if s in cls.CALENDAR_DIM_ORDER:
                    return (0, float(cls.CALENDAR_DIM_ORDER[s]), s)
                try:
                    return (0, float(s), s)
                except ValueError:
                    return (1, 0.0, s)

            agg_df = agg_df.copy()
            agg_df["_sort_key"] = agg_df[dim_col].map(_cal_key)
            agg_df = agg_df.sort_values(by="_sort_key").drop(columns=["_sort_key"])
            return agg_df
        return agg_df.sort_values(by=sort_metric, ascending=False)

    @classmethod
    def _find_paired_currency_metric(
        cls,
        df: pd.DataFrame,
        kpi: KPICandidate,
        tbl_prof: Dict[str, ColumnProfile],
    ) -> Optional[str]:
        """Finds a complementary additive metric on the same unit scale (e.g., Total vs COGS/Gross Income)."""
        if kpi.format_type != "CURRENCY":
            return None
        preferred_kws = ("gross_income", "gross income", "net_profit", "profit", "cogs", "cost", "expense", "tax")
        candidates = [
            c for c, prof in tbl_prof.items()
            if c != kpi.name
            and prof.role == ColumnRole.ADDITIVE_METRIC
            and c in df.columns
            and any(kw in c.lower() for kw in ("cost", "cogs", "profit", "income", "expense", "revenue", "sales", "tax", "budget"))
        ]
        primary_sum = float(pd.to_numeric(df[kpi.name], errors="coerce").fillna(0).sum()) if kpi.name in df.columns else 0.0
        for kw in preferred_kws:
            match = next((c for c in candidates if kw in c.lower().replace("_", " ")), None)
            if match:
                sec_sum = float(pd.to_numeric(df[match], errors="coerce").fillna(0).sum())
                # Avoid scale-collapsed side-by-side bars (e.g. $57K shipping vs $5.48M revenue = 1%)
                if primary_sum > 0 and abs(sec_sum) < 0.05 * abs(primary_sum):
                    continue
                return match
        for cand in candidates:
            sec_sum = float(pd.to_numeric(df[cand], errors="coerce").fillna(0).sum())
            if primary_sum <= 0 or abs(sec_sum) >= 0.05 * abs(primary_sum):
                return cand
        return None

    @classmethod
    def build_donut_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
        dim_col: Optional[str] = None,
        chart_id: str = "segment_donut",
    ) -> Optional[ChartSpec]:
        df = tables.get(kpi.table_name)
        is_count_kpi = cls._is_count_entity_kpi(kpi) and kpi.is_count_distinct_denom
        src_col = kpi.source_columns[0] if is_count_kpi else kpi.name
        if df is None or df.empty or src_col not in df.columns:
            return None

        if dim_col is None:
            ranked = cls._rank_dimensions(df, kpi.table_name, profiles, max_unique=25)
            ranked = [c for c in ranked if c != src_col]
            dim_col = next((c for c in ranked if df[c].nunique(dropna=True) <= 8), ranked[0] if ranked else None)
        if not dim_col or dim_col not in df.columns:
            return None

        if is_count_kpi:
            tmp = df[[dim_col, src_col]].dropna(subset=[dim_col]).copy()
            agg_df = (
                tmp.groupby(dim_col, dropna=True)[src_col]
                .nunique()
                .reset_index()
                .rename(columns={src_col: kpi.name})
                .sort_values(by=kpi.name, ascending=False)
            )
        else:
            tmp = df[[dim_col, kpi.name]].copy()
            tmp[kpi.name] = pd.to_numeric(tmp[kpi.name], errors="coerce").fillna(0.0)
            agg_df = tmp.groupby(dim_col, dropna=True)[kpi.name].sum().reset_index().sort_values(by=kpi.name, ascending=False)
        if agg_df.empty:
            return None
        excluded_nulls = int(df[dim_col].isna().sum())
        if len(agg_df) > 5:
            top_4 = agg_df.iloc[:4]
            others_val = agg_df.iloc[4:][kpi.name].sum()
            agg_df = pd.concat([top_4, pd.DataFrame([{dim_col: "Other", kpi.name: others_val}])], ignore_index=True)

        total_val = float(agg_df[kpi.name].sum())
        total_fmt = f"${total_val:,.0f}" if kpi.format_type == "CURRENCY" else f"{total_val:,.0f}"
        excl_note = f" · Excludes {excluded_nulls} blank row(s)" if excluded_nulls > 0 else ""

        return ChartSpec(
            chart_id=chart_id,
            chart_type="donut",
            title=f"{kpi.display_name} Share by {dim_col.replace('_', ' ').title()}",
            subtitle=f"Contribution across {dim_col.replace('_', ' ').title()}{excl_note}",
            categories=[str(v) for v in agg_df[dim_col].tolist()],
            series=[
                ChartSeries(
                    name=kpi.display_name,
                    type="pie",
                    data=[
                        {"name": str(row[dim_col]), "value": round(float(row[kpi.name]), 2)}
                        for _, row in agg_df.iterrows()
                    ],
                )
            ],
            total_badge=total_fmt,
            dimension_col=dim_col,
            metric_col=kpi.name,
            format_type=kpi.format_type,
        )

    @classmethod
    def build_comparative_bar_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
        dim_col: Optional[str] = None,
        chart_id: str = "comparative_bar",
    ) -> Optional[ChartSpec]:
        df = tables.get(kpi.table_name)
        is_count_kpi = cls._is_count_entity_kpi(kpi) and kpi.is_count_distinct_denom
        src_col = kpi.source_columns[0] if is_count_kpi else kpi.name
        if df is None or df.empty or src_col not in df.columns:
            return None

        tbl_prof = profiles.get(kpi.table_name, {})
        sec_metric = None if is_count_kpi else cls._find_paired_currency_metric(df, kpi, tbl_prof)
        if dim_col is None:
            ranked = [c for c in cls._rank_dimensions(df, kpi.table_name, profiles, max_unique=25) if c != src_col]
            dim_col = ranked[0] if ranked else None
        if not dim_col or dim_col not in df.columns:
            return None

        if is_count_kpi:
            tmp = df[[dim_col, src_col]].dropna(subset=[dim_col]).copy()
            agg = (
                tmp.groupby(dim_col, dropna=True)[src_col]
                .nunique()
                .reset_index()
                .rename(columns={src_col: kpi.name})
            )
            agg = cls._sort_dimension_frame(agg, dim_col, kpi.name).head(12)
        else:
            cols_to_sum = [kpi.name] + ([sec_metric] if sec_metric else [])
            tmp = df[[dim_col] + cols_to_sum].copy()
            for c in cols_to_sum:
                tmp[c] = pd.to_numeric(tmp[c], errors="coerce").fillna(0.0)
            agg = tmp.groupby(dim_col, dropna=True)[cols_to_sum].sum().reset_index()
            agg = cls._sort_dimension_frame(agg, dim_col, kpi.name).head(12)
        if agg.empty:
            return None
        cats = [str(v) for v in agg[dim_col].tolist()]

        series = [
            ChartSeries(
                name=kpi.display_name,
                type="bar",
                data=[round(float(v), 2) for v in agg[kpi.name].tolist()],
                color=cls.ELECTRIC_BLUE,
            )
        ]
        if sec_metric:
            series.append(
                ChartSeries(
                    name=sec_metric.replace("_", " ").title(),
                    type="bar",
                    data=[round(float(v), 2) for v in agg[sec_metric].tolist()],
                    color=cls.SLATE_900,
                )
            )

        title = (
            f"{kpi.display_name} vs. {sec_metric.replace('_', ' ').title()} by {dim_col.replace('_', ' ').title()}"
            if sec_metric
            else f"{kpi.display_name} by {dim_col.replace('_', ' ').title()}"
        )
        return ChartSpec(
            chart_id=chart_id,
            chart_type="comparative_bar",
            title=title,
            subtitle=f"Grouped performance across {dim_col.replace('_', ' ').title()}",
            x_label=dim_col.replace("_", " ").title(),
            y_label=kpi.display_name,
            categories=cats,
            series=series,
            dimension_col=dim_col,
            metric_col=kpi.name,
            format_type=kpi.format_type,
        )

    @classmethod
    def build_dimension_bar_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
        dim_col: str,
        chart_id: str,
    ) -> Optional[ChartSpec]:
        """Builds a contract-respecting pareto/bar breakdown of any KPI (SUM, WEIGHTED AVG, or SYNTHETIC) across a dimension."""
        df = tables.get(kpi.table_name)
        if df is None or df.empty or dim_col not in df.columns:
            return None

        tbl_prof = profiles.get(kpi.table_name, {})

        if cls._is_count_entity_kpi(kpi):
            c1 = kpi.source_columns[0]
            if c1 not in df.columns or dim_col == c1:
                return None
            tmp = df[[dim_col, c1]].dropna(subset=[dim_col]).copy()
            if tmp.empty:
                return None
            if (kpi.formula_expr or "").startswith("RATE("):
                truthy = {"true", "1", "1.0", "yes", "y", "t", "primary", "active"}
                tmp["_flag"] = tmp[c1].astype(str).str.strip().str.lower().isin(truthy).astype(float) * 100.0
                agg = tmp.groupby(dim_col)["_flag"].mean().reset_index().rename(columns={"_flag": kpi.name})
                agg_label = "Rate"
            else:
                agg = tmp.groupby(dim_col)[c1].nunique().reset_index().rename(columns={c1: kpi.name})
                agg_label = "Count"
        elif kpi.metric_type == "SYNTHETIC" and len(kpi.source_columns) == 2:
            c1, c2 = kpi.source_columns
            if c1 not in df.columns or c2 not in df.columns:
                return None
            tmp = df[[dim_col, c1, c2]].copy()
            tmp[c1] = pd.to_numeric(tmp[c1], errors="coerce")
            tmp = tmp.dropna(subset=[dim_col, c1])
            if tmp.empty:
                return None
            if kpi.is_count_distinct_denom or not pd.api.types.is_numeric_dtype(tmp[c2]):
                grp = tmp.groupby(dim_col).agg(_num=(c1, "sum"), _den=(c2, "nunique")).reset_index()
            else:
                tmp[c2] = pd.to_numeric(tmp[c2], errors="coerce").fillna(0.0)
                grp = tmp.groupby(dim_col)[[c1, c2]].sum().reset_index().rename(columns={c1: "_num", c2: "_den"})
            if kpi.name == "derived_gross_margin_pct":
                grp[kpi.name] = np.where(grp["_num"] != 0, ((grp["_num"] - grp["_den"]) / grp["_num"]) * 100.0, 0.0)
            else:
                grp[kpi.name] = np.where(grp["_den"] > 0, grp["_num"] / grp["_den"], 0.0)
            agg = grp[[dim_col, kpi.name]]
            agg_label = "Derived"
        else:
            if kpi.name not in df.columns or dim_col == kpi.name:
                return None
            tmp = df.copy()
            tmp[kpi.name] = pd.to_numeric(tmp[kpi.name], errors="coerce")
            tmp = tmp.dropna(subset=[dim_col, kpi.name])
            if tmp.empty:
                return None

            if kpi.metric_type == "ADDITIVE":
                agg = tmp.groupby(dim_col)[kpi.name].sum().reset_index()
                agg_label = "Total"
            elif kpi.metric_type == "STOCK":
                agg = tmp.groupby(dim_col)[kpi.name].last().reset_index()
                agg_label = "Latest"
            else:
                col_prof = tbl_prof.get(kpi.name)
                is_binary_rate = bool(col_prof and col_prof.summary_stats.get("is_binary_rate"))
                weight_col = None if is_binary_rate else next(
                    (
                        c for c, prof in tbl_prof.items()
                        if prof.role == ColumnRole.ADDITIVE_METRIC
                        and c != kpi.name
                        and c in tmp.columns
                        and any(k in c.lower() for k in ("revenue", "sales", "total", "gross", "amount", "quantity", "units", "distance"))
                    ),
                    None,
                )
                if weight_col:
                    tmp[weight_col] = pd.to_numeric(tmp[weight_col], errors="coerce").fillna(0.0)
                    tmp["_wx"] = tmp[kpi.name] * tmp[weight_col]
                    grp = tmp.groupby(dim_col)[["_wx", weight_col]].sum().reset_index()
                    grp[kpi.name] = np.where(grp[weight_col] > 0, grp["_wx"] / grp[weight_col], 0.0)
                    agg = grp[[dim_col, kpi.name]]
                    agg_label = "Weighted Avg"
                else:
                    agg = tmp.groupby(dim_col)[kpi.name].mean().reset_index()
                    agg_label = "Rate" if is_binary_rate else "Average"
                if kpi.format_type == "PERCENTAGE" and not agg.empty and agg[kpi.name].abs().max() <= 1.0:
                    agg[kpi.name] = agg[kpi.name] * 100.0

        agg = cls._sort_dimension_frame(agg, dim_col, kpi.name).head(12)
        if agg.empty:
            return None

        dim_label = re.sub(r"\b(Id|Usd|Km|Mrr|Arr|Cac|Aov)\b", lambda m: m.group(1).upper(), dim_col.replace("_", " ").title())
        disp_lower = kpi.display_name.lower()
        already_prefixed = any(
            disp_lower.startswith(prefix)
            for prefix in ("total ", "count ", "unique ", "rate ", "avg ", "average ", "weighted avg ", "latest ")
        )
        chart_title = (
            f"{kpi.display_name} by {dim_label}"
            if already_prefixed
            else f"{agg_label} {kpi.display_name} by {dim_label}"
        )

        return ChartSpec(
            chart_id=chart_id,
            chart_type="pareto_bar",
            title=chart_title,
            subtitle=f"{kpi.contract_badge} breakdown across {dim_label}",
            x_label=dim_label,
            y_label=kpi.display_name,
            categories=[str(v) for v in agg[dim_col].tolist()],
            series=[
                ChartSeries(
                    name=kpi.display_name,
                    type="bar",
                    data=[round(float(v), 2) for v in agg[kpi.name].tolist()],
                    color=cls.ELECTRIC_BLUE,
                )
            ],
            dimension_col=dim_col,
            metric_col=kpi.name,
            format_type=kpi.format_type,
        )

    @classmethod
    def build_trajectory_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[ChartSpec]:
        df = tables.get(kpi.table_name)
        if df is None or df.empty:
            return None

        date_col = cls._find_date_col(kpi.table_name, df, profiles)
        is_count_kpi = cls._is_count_entity_kpi(kpi) and kpi.is_count_distinct_denom
        src_col = kpi.source_columns[0] if is_count_kpi else kpi.name
        if not date_col or src_col not in df.columns:
            return None

        df_plot = df.copy()
        df_plot[date_col] = pd.to_datetime(df_plot[date_col], errors="coerce")
        if is_count_kpi:
            df_plot = df_plot.dropna(subset=[date_col, src_col]).sort_values(by=date_col)
        else:
            df_plot[kpi.name] = pd.to_numeric(df_plot[kpi.name], errors="coerce")
            df_plot = df_plot.dropna(subset=[date_col, kpi.name]).sort_values(by=date_col)
        # Exclude out-of-range future corrupt dates (> today + 1d) from historical curve unless all rows are future
        now_cutoff = pd.Timestamp.utcnow().tz_localize(None) + pd.Timedelta(days=1)
        hist_subset = df_plot[df_plot[date_col] <= now_cutoff]
        if not hist_subset.empty:
            df_plot = hist_subset
        if df_plot.empty:
            return None

        n_days = (df_plot[date_col].max() - df_plot[date_col].min()).days
        freq = "D" if n_days <= 60 else "W-MON" if n_days <= 365 else "ME"

        def _resample_with_freq(f: str) -> pd.DataFrame:
            if is_count_kpi:
                return (
                    df_plot.set_index(date_col)[src_col]
                    .resample(f)
                    .nunique()
                    .reset_index()
                    .rename(columns={src_col: kpi.name})
                )
            r = df_plot.set_index(date_col)[kpi.name].resample(f)
            if kpi.metric_type == "ADDITIVE":
                return r.sum().reset_index()
            if kpi.metric_type == "STOCK":
                return r.last().dropna().reset_index()
            return r.mean().dropna().reset_index()

        resampled = _resample_with_freq(freq)
        if freq == "D" and (kpi.metric_type == "ADDITIVE" or is_count_kpi) and len(resampled) >= 14:
            if float((resampled[kpi.name] == 0).mean()) > 0.30:
                weekly = _resample_with_freq("W-MON")
                if len(weekly) >= 4:
                    freq = "W-MON"
                    resampled = weekly

        # Drop incomplete trailing period (e.g., partial current month or week) so actuals & forecast don't plunge artificially
        if len(resampled) >= 4 and (kpi.metric_type == "ADDITIVE" or is_count_kpi):
            try:
                period_counts = df_plot.set_index(date_col)[kpi.name].resample(freq).count().sort_index()
                if len(period_counts) >= 4:
                    nonzero_cnts = period_counts.iloc[:-1][period_counts.iloc[:-1] > 0]
                    med_cnt = float(nonzero_cnts.median()) if len(nonzero_cnts) > 0 else 0.0
                    last_cnt = float(period_counts.iloc[-1])
                    if med_cnt >= 4 and last_cnt < 0.45 * med_cnt:
                        resampled = resampled.iloc[:-1].copy()
            except Exception:
                pass

        if resampled.empty:
            return None

        forecast_res = StatisticalCore.adaptive_forecast(resampled[kpi.name], horizon=4)
        anomalies_raw = StatisticalCore.detect_anomalies(resampled.set_index(date_col)[kpi.name], threshold_z=2.0)

        hist_dates = [d.strftime("%Y-%m-%d") for d in resampled[date_col]]
        last_date = resampled[date_col].iloc[-1]
        future_dates = [d.strftime("%Y-%m-%d") for d in pd.date_range(start=last_date, periods=5, freq=freq)[1:]]
        all_dates = hist_dates + future_dates

        hist_vals = [round(float(v), 2) for v in resampled[kpi.name].tolist()]
        n_hist = len(hist_vals)

        actual_series = hist_vals + [None] * len(future_dates)
        forecast_series = [None] * (n_hist - 1) + [hist_vals[-1]] + forecast_res["forecast"]
        upper_band = [None] * (n_hist - 1) + [hist_vals[-1]] + forecast_res["confidence_upper"]
        lower_band = [None] * (n_hist - 1) + [hist_vals[-1]] + forecast_res["confidence_lower"]

        anomaly_markers = [
            AnomalyMarker(
                x=str(a["index"])[:10],
                y=float(a["value"]),
                z_score=float(a["z_score"]),
                direction=a["direction"],
            )
            for a in anomalies_raw
        ]

        return ChartSpec(
            chart_id="trajectory_forecast",
            chart_type="trajectory_forecast",
            title=f"{kpi.display_name} Velocity & Forward Adaptive Projection",
            subtitle=f"Model: {forecast_res['model_used']} • 95% confidence corridor",
            x_label="Timeline",
            y_label=kpi.display_name,
            categories=all_dates,
            series=[
                ChartSeries(name="Actual Performance", type="line", data=actual_series, color=cls.ELECTRIC_BLUE),
                ChartSeries(
                    name=f"Forecast ({forecast_res['model_used']})",
                    type="line",
                    data=forecast_series,
                    color=cls.CYAN_GLOW,
                ),
                ChartSeries(name="Upper 95%", type="band_upper", data=upper_band, color=cls.CYAN_GLOW),
                ChartSeries(name="Lower 95%", type="band_lower", data=lower_band, color=cls.CYAN_GLOW),
            ],
            forecast_start_index=n_hist,
            forecast_model=forecast_res["model_used"],
            anomalies=anomaly_markers,
            metric_col=kpi.name,
            format_type=kpi.format_type,
        )

    @classmethod
    def build_hourly_traffic_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[ChartSpec]:
        """Builds an Hour-of-Day revenue & transaction count visual from Time/Hour columns."""
        import re as _re

        df = tables.get(kpi.table_name)
        if df is None or df.empty or kpi.name not in df.columns:
            return None

        time_col = next(
            (
                c for c in df.columns
                if _re.search(r"\b(time|hour|hr|order[\s_-]?time|tx[\s_-]?time)\b", str(c), _re.I)
                and not _re.search(r"(date|timestamp)", str(c), _re.I)
            ),
            None,
        )
        if not time_col:
            return None

        tmp = df[[time_col, kpi.name]].copy()
        tmp[kpi.name] = pd.to_numeric(tmp[kpi.name], errors="coerce")
        tmp = tmp.dropna(subset=[time_col, kpi.name])
        if tmp.empty:
            return None

        def _extract_hour(val: Any) -> Optional[int]:
            s = str(val).strip()
            m = _re.match(r"^(\d{1,2}):\d{2}(?::\d{2})?\s*(am|pm)?$", s, _re.I)
            if m:
                hr = int(m.group(1))
                ampm = (m.group(2) or "").lower()
                if ampm == "pm" and hr < 12:
                    hr += 12
                elif ampm == "am" and hr == 12:
                    hr = 0
                return hr if 0 <= hr <= 23 else None
            try:
                hr_num = int(float(s))
                return hr_num if 0 <= hr_num <= 23 else None
            except ValueError:
                return None

        tmp["_hour"] = tmp[time_col].map(_extract_hour)
        tmp = tmp.dropna(subset=["_hour"])
        if len(tmp["_hour"].unique()) < 2:
            return None

        tmp["_hour"] = tmp["_hour"].astype(int)
        grp = (
            tmp.groupby("_hour")
            .agg(revenue=(kpi.name, "sum"), transactions=(kpi.name, "count"))
            .reset_index()
            .sort_values("_hour")
        )
        cats = [f"{int(h):02d}:00" for h in grp["_hour"].tolist()]

        return ChartSpec(
            chart_id="hourly_traffic",
            chart_type="hourly_bar",
            title=f"Hourly {kpi.display_name} & Transaction Volume ({time_col})",
            subtitle="Peak shopping & revenue windows across 24-hour clock",
            x_label="Hour of Day",
            y_label=kpi.display_name,
            categories=cats,
            series=[
                ChartSeries(
                    name=kpi.display_name,
                    type="bar",
                    data=[round(float(v), 2) for v in grp["revenue"].tolist()],
                    color=cls.ELECTRIC_BLUE,
                ),
                ChartSeries(
                    name="Transactions",
                    type="line",
                    data=[int(v) for v in grp["transactions"].tolist()],
                    color=cls.AMBER_ACCENT,
                ),
            ],
            dimension_col=time_col,
            metric_col=kpi.name,
            format_type=kpi.format_type,
        )

    @classmethod
    def build_geo_hierarchy_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
    ) -> Optional[ChartSpec]:
        """Builds an interactive drill-down hierarchy across Market -> Region -> Country -> City -> Branch."""
        df = tables.get(kpi.table_name)
        if df is None or df.empty or kpi.name not in df.columns:
            return None

        geo_order = ["market", "region", "country", "state", "city", "branch", "store"]
        col_lookup = {c.lower().replace("_", " ").strip(): c for c in df.columns}
        levels_cols: List[str] = []
        for g_kw in geo_order:
            match = next((orig for norm, orig in col_lookup.items() if g_kw == norm or g_kw in norm.split()), None)
            if match and match not in levels_cols:
                levels_cols.append(match)

        if len(levels_cols) < 2:
            return None

        tmp = df[levels_cols + [kpi.name]].copy()
        tmp[kpi.name] = pd.to_numeric(tmp[kpi.name], errors="coerce").fillna(0.0)

        hierarchy_levels: List[Dict[str, Any]] = []
        for idx, col in enumerate(levels_cols):
            parent_col = levels_cols[idx - 1] if idx > 0 else None
            if parent_col:
                grp = (
                    tmp.groupby([parent_col, col], dropna=True)[kpi.name]
                    .sum()
                    .reset_index()
                    .sort_values(by=kpi.name, ascending=False)
                )
                items = [
                    {"name": str(r[col]), "parent": str(r[parent_col]), "value": round(float(r[kpi.name]), 2)}
                    for _, r in grp.iterrows()
                ]
            else:
                grp = (
                    tmp.groupby(col, dropna=True)[kpi.name]
                    .sum()
                    .reset_index()
                    .sort_values(by=kpi.name, ascending=False)
                )
                items = [
                    {"name": str(r[col]), "parent": None, "value": round(float(r[kpi.name]), 2)}
                    for _, r in grp.iterrows()
                ]
            hierarchy_levels.append({"level": col, "items": items})

        top_items = hierarchy_levels[0]["items"][:12]
        return ChartSpec(
            chart_id="geo_hierarchy_drill",
            chart_type="geo_hierarchy",
            title=f"Geo & Store Drill-Down: {' → '.join(levels_cols)}",
            subtitle="Click any bar to drill down into Country, City, or Branch",
            x_label=levels_cols[0],
            y_label=kpi.display_name,
            categories=[it["name"] for it in top_items],
            series=[
                ChartSeries(
                    name=kpi.display_name,
                    type="bar",
                    data=[it["value"] for it in top_items],
                    color=cls.ELECTRIC_BLUE,
                )
            ],
            dimension_col=levels_cols[0],
            metric_col=kpi.name,
            format_type=kpi.format_type,
            hierarchy_levels=hierarchy_levels,
        )

    @classmethod
    def build_scatter_quadrant_spec(
        cls,
        tables: Dict[str, pd.DataFrame],
        primary_kpi: KPICandidate,
        all_kpis: List[KPICandidate],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[ChartSpec]:
        """Builds a Volume vs Efficiency/Quality scatter quadrant across the top business segment."""
        df = tables.get(primary_kpi.table_name)
        if df is None or df.empty or primary_kpi.name not in df.columns:
            return None

        ranked_dims = cls._rank_dimensions(df, primary_kpi.table_name, profiles, max_unique=25)
        dim_col = next(
            (c for c in ranked_dims if not cls._is_calendar_dim(c) and 3 <= df[c].nunique(dropna=True) <= 25),
            None,
        )
        if not dim_col:
            return None

        tbl_prof = profiles.get(primary_kpi.table_name, {})
        # Find an intensive efficiency/quality metric (Rating, Unit price, Margin %) with real variance across segments
        eff_candidates = [
            k for k in all_kpis
            if k.table_name == primary_kpi.table_name
            and k.metric_type == "INTENSIVE"
            and k.name in df.columns
        ]
        # Prefer Rating or Unit price or Margin % if it varies across segments
        eff_kpi = None
        for cand in sorted(
            eff_candidates,
            key=lambda x: (0 if "rating" in x.name.lower() else 1 if "price" in x.name.lower() else 2),
        ):
            s_num = pd.to_numeric(df[cand.name], errors="coerce").dropna()
            if not s_num.empty and s_num.std() > 1e-6:
                eff_kpi = cand
                break

        if not eff_kpi:
            return None

        # Weight intensive metrics by physical volume (units/qty/clicks/distance) if present, else primary_kpi
        vol_weight_col = next(
            (
                c for c, prof in tbl_prof.items()
                if prof.role == ColumnRole.ADDITIVE_METRIC
                and c not in (primary_kpi.name, eff_kpi.name)
                and c in df.columns
                and any(k in c.lower() for k in ("units", "unit", "qty", "quantity", "clicks", "visitors", "orders", "distance"))
            ),
            None,
        )
        weight_col = vol_weight_col or primary_kpi.name

        cols_needed = list(dict.fromkeys([dim_col, primary_kpi.name, eff_kpi.name, weight_col]))
        tmp = df[cols_needed].copy()
        tmp[primary_kpi.name] = pd.to_numeric(tmp[primary_kpi.name], errors="coerce")
        tmp[eff_kpi.name] = pd.to_numeric(tmp[eff_kpi.name], errors="coerce")
        tmp[weight_col] = pd.to_numeric(tmp[weight_col], errors="coerce")
        tmp = tmp.dropna()
        if tmp.empty:
            return None

        tmp["_wx"] = tmp[eff_kpi.name] * tmp[weight_col]
        agg_cols = [primary_kpi.name, "_wx"] + ([weight_col] if weight_col != primary_kpi.name else [])
        grp = tmp.groupby(dim_col)[agg_cols].sum().reset_index()
        grp["_y"] = np.where(grp[weight_col] > 0, grp["_wx"] / grp[weight_col], 0.0)
        if len(grp) < 3:
            return None

        points = [
            {
                "name": str(row[dim_col]),
                "value": [round(float(row[primary_kpi.name]), 2), round(float(row["_y"]), 2)],
            }
            for _, row in grp.iterrows()
        ]
        return ChartSpec(
            chart_id=f"scatter_{dim_col}_{eff_kpi.name}",
            chart_type="scatter",
            title=f"{dim_col.replace('_', ' ').title()} Quadrant: {primary_kpi.display_name} vs. {eff_kpi.display_name}",
            subtitle=f"X: {primary_kpi.display_name} (SUM) · Y: {eff_kpi.display_name} (WEIGHTED AVG)",
            x_label=primary_kpi.display_name,
            y_label=eff_kpi.display_name,
            categories=[p["name"] for p in points],
            series=[
                ChartSeries(
                    name=dim_col.replace("_", " ").title(),
                    type="scatter",
                    data=points,
                    color=cls.ELECTRIC_BLUE,
                )
            ],
            dimension_col=dim_col,
            metric_col=primary_kpi.name,
            format_type=primary_kpi.format_type,
        )

    @classmethod
    def _build_additional_bi_charts(
        cls,
        tables: Dict[str, pd.DataFrame],
        primary_kpi: KPICandidate,
        all_kpis: List[KPICandidate],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        existing_charts: List[ChartSpec],
    ) -> List[ChartSpec]:
        """
        Generates a Power BI-grade multi-dimensional deck covering remaining key dimensions
        (Geography drill-down, Hourly traffic, Scatter quadrant, Channel, Payment, Quarter/Month)
        and secondary metrics without duplicating existing charts.
        """
        extra: List[ChartSpec] = []
        df = tables.get(primary_kpi.table_name)
        if df is None or df.empty:
            return extra

        # 0. Interactive Geo & Store Hierarchy + Hourly Traffic + Scatter Quadrant
        geo_spec = cls.build_geo_hierarchy_spec(tables, primary_kpi)
        if geo_spec is not None:
            extra.append(geo_spec)

        hourly_spec = cls.build_hourly_traffic_spec(tables, primary_kpi, profiles)
        if hourly_spec is not None:
            extra.append(hourly_spec)

        scatter_spec = cls.build_scatter_quadrant_spec(tables, primary_kpi, all_kpis, profiles)
        if scatter_spec is not None:
            extra.append(scatter_spec)

        ranked_dims = cls._rank_dimensions(df, primary_kpi.table_name, profiles, max_unique=200)
        used_dim_metric_pairs = {
            (c.dimension_col, c.metric_col)
            for c in existing_charts
            if c.dimension_col and c.metric_col
        }

        # 1. Cover up to 10 distinct dimensions (Geography & Store, Commercial, Customer, Calendar)
        added_primary_dims = 0
        for dim_col in ranked_dims:
            if added_primary_dims >= 10:
                break
            if (dim_col, primary_kpi.name) in used_dim_metric_pairs:
                continue
            n_u = int(df[dim_col].nunique(dropna=True))
            is_mix_dim = (
                not cls._is_calendar_dim(dim_col)
                and 2 <= n_u <= 5
                and any(kw in dim_col.lower() for kw in ("channel", "payment", "customer", "gender", "type"))
            )
            if is_mix_dim:
                spec = cls.build_donut_spec(
                    tables, primary_kpi, profiles, dim_col=dim_col, chart_id=f"donut_{dim_col}"
                )
            elif cls._is_calendar_dim(dim_col):
                spec = cls.build_comparative_bar_spec(
                    tables, primary_kpi, profiles, dim_col=dim_col, chart_id=f"cal_{dim_col}"
                )
            else:
                spec = cls.build_dimension_bar_spec(
                    tables, primary_kpi, profiles, dim_col=dim_col, chart_id=f"dim_{dim_col}"
                )
            if spec is not None:
                extra.append(spec)
                used_dim_metric_pairs.add((dim_col, primary_kpi.name))
                added_primary_dims += 1

        # 2. Add up to 2 secondary metric breakdowns (prioritizing efficiency ratios & non-currency volume)
        top_dim = ranked_dims[0] if ranked_dims else None
        if top_dim:
            secondary_candidates = [
                k for k in all_kpis
                if k.table_name == primary_kpi.table_name
                and k.name != primary_kpi.name
                and k.metric_type in ("ADDITIVE", "INTENSIVE", "SYNTHETIC")
                and (
                    k.name in df.columns
                    or (k.metric_type == "SYNTHETIC" and len(k.source_columns) == 1 and k.source_columns[0] in df.columns)
                    or (k.metric_type == "SYNTHETIC" and len(k.source_columns) == 2 and all(sc in df.columns for sc in k.source_columns))
                )
            ]
            sec_picks: List[KPICandidate] = []
            eff_kpi = next(
                (k for k in secondary_candidates if k.metric_type in ("INTENSIVE", "SYNTHETIC") and k.role == "EFFICIENCY" and "margin" not in k.name.lower()),
                None,
            ) or next((k for k in secondary_candidates if k.metric_type in ("INTENSIVE", "SYNTHETIC")), None)
            if eff_kpi:
                sec_picks.append(eff_kpi)
            qty_kpi = next((k for k in secondary_candidates if k.format_type == "NUMBER" and k.metric_type == "ADDITIVE"), None)
            if qty_kpi:
                sec_picks.append(qty_kpi)

            for sec_kpi in sec_picks[:2]:
                sec_dim = next((d for d in ranked_dims if d != sec_kpi.name), None)
                if sec_dim and (sec_dim, sec_kpi.name) not in used_dim_metric_pairs:
                    spec = cls.build_dimension_bar_spec(
                        tables, sec_kpi, profiles, dim_col=sec_dim, chart_id=f"metric_{sec_kpi.name}_{sec_dim}"
                    )
                    if spec is not None:
                        extra.append(spec)
                        used_dim_metric_pairs.add((sec_dim, sec_kpi.name))

        return extra

    @classmethod
    def build_dashboard_spec(cls, session: Any) -> DashboardSpec:
        """
        Emits the full declarative DashboardSpec JSON contract from an AnalysisSession.
        """
        scorecards_raw = cls.build_scorecards(session.tables, session.kpis, session.profiles)
        resolved_repairs = [
            f"{cid}: {choice}"
            for cid, choice in (getattr(session, "resolved_reviews", {}) or {}).items()
        ]
        applied_filters = getattr(session, "applied_filters", {}) or {}
        applied_date_range = getattr(session, "applied_date_range", {}) or {}
        import hashlib
        from datetime import datetime, timezone

        sess_id = getattr(session, "session_id", "default")
        conf_state = "Verified" if session.is_autonomous() else "Qualified"
        gen_ts = datetime.now(timezone.utc).isoformat()

        def _make_receipt_id(kind: str, label: str) -> str:
            raw = f"{sess_id}|{kind}|{label}|{len(resolved_repairs)}|{applied_filters}|{applied_date_range}"
            return "rcpt_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]

        for card in scorecards_raw:
            mp = dict(card.get("math_provenance") or {})
            mp["receipt_id"] = _make_receipt_id("kpi", str(card.get("kpi_name", "")))
            mp["metric_label"] = card.get("display_name") or card.get("kpi_name")
            mp["source_tables"] = [card.get("table_name")] if card.get("table_name") else []
            mp["confidence_state"] = conf_state
            mp["generated_at"] = gen_ts
            mp["applied_repairs"] = resolved_repairs
            mp["active_filters"] = applied_filters
            if applied_date_range.get("start_date") or applied_date_range.get("end_date"):
                mp["date_window"] = f"{applied_date_range.get('start_date') or '...'} to {applied_date_range.get('end_date') or '...'}"
            card["math_provenance"] = mp
        hero_kpis = [HeroKPI(**sc) for sc in scorecards_raw]

        charts: List[ChartSpec] = []
        primary_kpi = next((k for k in session.kpis if k.role == "NORTH_STAR"), session.kpis[0] if session.kpis else None)
        if primary_kpi:
            donut_spec = cls.build_donut_spec(session.tables, primary_kpi, session.profiles)
            if donut_spec is not None:
                charts.append(donut_spec)
            comp_spec = cls.build_comparative_bar_spec(session.tables, primary_kpi, session.profiles)
            if comp_spec is not None:
                is_redundant_single_bar = (
                    len(comp_spec.series) == 1
                    and donut_spec is not None
                    and donut_spec.dimension_col == comp_spec.dimension_col
                    and donut_spec.metric_col == comp_spec.metric_col
                )
                if not is_redundant_single_bar:
                    charts.append(comp_spec)
            traj_spec = cls.build_trajectory_spec(session.tables, primary_kpi, session.profiles)
            if traj_spec is not None:
                charts.append(traj_spec)
            charts.extend(
                cls._build_additional_bi_charts(
                    session.tables, primary_kpi, session.kpis, session.profiles, charts
                )
            )

        kitagawa_summary = None
        if getattr(session, "kitagawa_drivers", None):
            kd = session.kitagawa_drivers
            if "dimension" in kd:
                kitagawa_summary = KitagawaSummary(
                    dimension=kd["dimension"],
                    numerator=kd["numerator"],
                    denominator=kd["denominator"],
                    overall_rate_before=kd["overall_rate_before"],
                    overall_rate_after=kd["overall_rate_after"],
                    total_variance=kd["total_variance"],
                    total_rate_effect=kd["total_rate_effect"],
                    total_mix_effect=kd["total_mix_effect"],
                    total_interaction_effect=kd["total_interaction_effect"],
                    primary_driver=kd["primary_driver"],
                    top_drivers=[KitagawaSegment(**seg) for seg in kd.get("top_drivers", [])],
                    sample_size_t0=kd.get("sample_size_t0"),
                    sample_size_t1=kd.get("sample_size_t1"),
                    p_value=kd.get("p_value"),
                    is_statistically_significant=kd.get("is_statistically_significant"),
                    power_warning=kd.get("power_warning"),
                    receipt={
                        "receipt_id": _make_receipt_id("kitagawa", str(kd.get("dimension", ""))),
                        "metric_label": f"Kitagawa Rate/Mix ({kd['numerator']} / {kd['denominator']})",
                        "formula": f"SUM({kd['numerator']}) / SUM({kd['denominator']}) grouped by {kd['dimension']}",
                        "sql_preview": (
                            f"SELECT \"{kd['dimension']}\", SUM(\"{kd['numerator']}\") AS num, "
                            f"SUM(\"{kd['denominator']}\") AS den FROM \"{primary_kpi.table_name if primary_kpi else 'table'}\" GROUP BY 1"
                        ),
                        "rows_used": int((kd.get("sample_size_t0") or 0) + (kd.get("sample_size_t1") or 0)) or sum(
                            len(df) for df in session.tables.values()
                        ),
                        "source_tables": [primary_kpi.table_name] if primary_kpi else list(session.tables.keys())[:1],
                        "source_columns": [kd["numerator"], kd["denominator"], kd["dimension"]],
                        "date_window": f"{applied_date_range.get('start_date') or '...'} to {applied_date_range.get('end_date') or '...'}"
                        if (applied_date_range.get("start_date") or applied_date_range.get("end_date"))
                        else "Midpoint t0 vs t1 split",
                        "applied_repairs": resolved_repairs,
                        "active_filters": applied_filters,
                        "confidence_state": conf_state,
                        "generated_at": gen_ts,
                    },
                )

        hitl_cards = [
            HITLCardSpec(
                card_id=c.card_id,
                category=c.category,
                title=c.title,
                description=c.description,
                confidence=round(float(c.confidence), 3),
                default_choice=c.default_choice,
                options=[HITLOption(**opt) for opt in c.options],
                target_table=c.target_table,
                flagged_row_ids=c.flagged_row_ids,
                repair_action=c.repair_action,
                resolved=c.card_id in session.resolved_reviews,
                selected_choice=session.resolved_reviews.get(c.card_id),
            )
            for c in session.review_cards
        ]

        join_topology = [JoinEdgeSpec(**j.to_dict()) for j in session.joins]

        table_schemas = {
            tbl: [
                ColumnProfileSpec(
                    name=prof.name,
                    role=prof.role.value,
                    dtype=prof.dtype,
                    uniqueness_ratio=round(float(prof.uniqueness_ratio), 4),
                    null_ratio=round(float(prof.null_ratio), 4),
                    allowed_aggregations=prof.allowed_aggregations,
                    confidence=round(float(getattr(prof, "confidence", 0.92)), 2),
                    confidence_reason=str(getattr(prof, "confidence_reason", "")),
                )
                for prof in col_dict.values()
            ]
            for tbl, col_dict in session.profiles.items()
        }

        preview_rows: Dict[str, List[Dict[str, Any]]] = {}
        table_row_counts: Dict[str, int] = {}
        for tbl_name, df in session.tables.items():
            table_row_counts[tbl_name] = len(df)
            preview_df = df.head(50).copy()
            # Ensure JSON-serializable values (timestamps/NaNs)
            for col in preview_df.columns:
                if pd.api.types.is_datetime64_any_dtype(preview_df[col]):
                    preview_df[col] = preview_df[col].dt.strftime("%Y-%m-%d").where(preview_df[col].notna(), None)
            preview_df = preview_df.astype(object).where(pd.notna(preview_df), None)
            preview_rows[tbl_name] = preview_df.to_dict(orient="records")

        date_min: Optional[str] = None
        date_max: Optional[str] = None
        dimension_values: Dict[str, List[str]] = {}
        applied_filters_check = dict(getattr(session, "applied_filters", {}) or {})
        applied_range_check = dict(getattr(session, "applied_date_range", {}) or {})
        is_sliced = bool(
            any(applied_filters_check.values())
            or applied_range_check.get("start_date")
            or applied_range_check.get("end_date")
        )
        raw_tables = (getattr(session, "raw_tables", None) or session.tables) if is_sliced else session.tables
        candidate_tables: List[str] = []
        if primary_kpi and primary_kpi.table_name in raw_tables:
            candidate_tables.append(primary_kpi.table_name)
        for tbl_name in raw_tables.keys():
            if tbl_name not in candidate_tables:
                candidate_tables.append(tbl_name)

        for tbl_name in candidate_tables:
            raw_df = raw_tables[tbl_name]
            d_col = cls._find_date_col(tbl_name, raw_df, session.profiles)
            if d_col and d_col in raw_df.columns:
                parsed_dates = pd.to_datetime(raw_df[d_col], errors="coerce").dropna()
                if not parsed_dates.empty:
                    date_min = parsed_dates.min().strftime("%Y-%m-%d")
                    date_max = parsed_dates.max().strftime("%Y-%m-%d")
                    break

        slicer_tbl = (
            primary_kpi.table_name
            if (primary_kpi and primary_kpi.table_name in raw_tables)
            else (candidate_tables[0] if candidate_tables else None)
        )
        if slicer_tbl and slicer_tbl in raw_tables:
            raw_df = raw_tables[slicer_tbl]

            # Expose Power BI slicer dimension options from working/raw table (up to 12 dims)
            slicer_df = session.tables.get(slicer_tbl, raw_df)
            slicer_source = raw_df if len(raw_df) >= len(slicer_df) else slicer_df
            ranked_slicers = cls._rank_dimensions(slicer_source, slicer_tbl, session.profiles, max_unique=200)
            for dim_col in ranked_slicers[:12]:
                vals = slicer_source[dim_col].dropna().astype(str).unique().tolist()
                if cls._is_calendar_dim(dim_col):
                    vals.sort(key=lambda v: (
                        0 if str(v).strip().lower() in cls.CALENDAR_DIM_ORDER else 1,
                        cls.CALENDAR_DIM_ORDER.get(str(v).strip().lower(), 0),
                        str(v),
                    ))
                else:
                    vals.sort()
                if vals:
                    dimension_values[dim_col] = vals[:25]

        ai_proposals = dict(getattr(session, "ai_proposals", {}) or {})
        if ai_proposals.get("titles_status") == "approved":
            title_overrides = ai_proposals.get("chart_title_proposals") or {}
            for ch in charts:
                ov = title_overrides.get(ch.chart_id)
                if isinstance(ov, dict):
                    if ov.get("title"):
                        ch.title = str(ov["title"])
                    if ov.get("subtitle"):
                        ch.subtitle = str(ov["subtitle"])

        ingest_meta = getattr(session, "ingest_metadata", {}) or {}
        discovered_eqs = ingest_meta.get("discovered_equations", {})
        ingest_warnings = list(ingest_meta.get("warnings", []) or [])
        ledger_obj = getattr(session, "execution_ledger", None)
        ledger_list = ledger_obj.to_list() if hasattr(ledger_obj, "to_list") else []

        # Enrich every statistical finding with an inspectable Number Receipt
        import copy as _copy
        investigation_out = _copy.deepcopy(getattr(session, "investigation", {}) or {})
        total_tbl_rows = sum(table_row_counts.values())
        for f_item in investigation_out.get("findings") or []:
            if isinstance(f_item, dict) and not f_item.get("receipt"):
                fid = str(f_item.get("finding_id", f_item.get("title", "finding")))
                f_item["receipt"] = {
                    "receipt_id": _make_receipt_id("finding", fid),
                    "metric_label": f_item.get("title", "Finding"),
                    "formula": f_item.get("evidence") or f_item.get("category", "Deterministic Statistical Test"),
                    "sql_preview": (
                        f"Deterministic {f_item.get('category', 'STAT')} calculation on "
                        f"{f_item.get('n_samples') or total_tbl_rows} records (Benjamini-Hochberg / MAD / OLS)"
                    ),
                    "rows_used": int(f_item.get("n_samples") or total_tbl_rows),
                    "source_tables": list(session.tables.keys())[:2],
                    "source_columns": [k.name for k in session.kpis[:2]],
                    "date_window": f"{applied_date_range.get('start_date') or '...'} to {applied_date_range.get('end_date') or '...'}"
                    if (applied_date_range.get("start_date") or applied_date_range.get("end_date"))
                    else "All available dates",
                    "applied_repairs": resolved_repairs,
                    "active_filters": applied_filters,
                    "confidence_state": conf_state if f_item.get("is_significant", True) else "Qualified",
                    "generated_at": gen_ts,
                }

        from tests.evaluation.golden_eval import load_golden_baseline
        benchmark_summary = load_golden_baseline()

        return DashboardSpec(
            session_id=sess_id,
            domain=session.domain,
            domain_confidence=session.domain_confidence,
            confidence_score=session.confidence_score,
            is_autonomous=session.is_autonomous(),
            total_rows=total_tbl_rows,
            date_min=date_min,
            date_max=date_max,
            table_row_counts=table_row_counts,
            hero_kpis=hero_kpis,
            charts=charts,
            kitagawa_drivers=kitagawa_summary,
            hitl_cards=hitl_cards,
            join_topology=join_topology,
            table_schemas=table_schemas,
            dimension_values=dimension_values,
            discovered_equations=discovered_eqs,
            preview_rows=preview_rows,
            objective=getattr(session, "objective", "") or "",
            autonomy_mode=getattr(session, "autonomy_mode", "autonomous_supervised"),
            plan=getattr(session, "plan", {}) or {},
            eda_summary=getattr(session, "eda_summary", {}) or {},
            investigation=investigation_out,
            report=getattr(session, "report", {}) or {},
            ledger=ledger_list,
            version_count=len(getattr(session, "dataset_versions", []) or []),
            applied_filters=applied_filters,
            applied_date_range=applied_date_range,
            ingest_warnings=ingest_warnings,
            learned_contracts_applied=list((getattr(session, "ingest_metadata", {}) or {}).get("learned_contracts_applied") or []),
            auto_cleaned_checks=list((getattr(session, "ingest_metadata", {}) or {}).get("auto_cleaned_checks") or []),
            ai_proposals=ai_proposals,
            last_repair_diff=getattr(session, "last_repair_diff", None),
            benchmark_summary=benchmark_summary,
        )

    # ------------------------------------------------------------------
    # Legacy Plotly Wrappers (for Streamlit Staging Harness & Existing Tests)
    # ------------------------------------------------------------------
    @classmethod
    def build_donut_contribution_chart(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[go.Figure]:
        spec = cls.build_donut_spec(tables, kpi, profiles)
        if spec is None or not spec.series:
            return None
        items = spec.series[0].data
        colors = [cls.ELECTRIC_BLUE, cls.CYAN_GLOW, cls.SLATE_900, cls.PURPLE_ACCENT, cls.AMBER_ACCENT]
        fig = go.Figure(
            data=[
                go.Pie(
                    labels=[d["name"] for d in items],
                    values=[d["value"] for d in items],
                    hole=0.68,
                    marker=dict(colors=colors[:len(items)], line=dict(color="#FFFFFF", width=3)),
                    textinfo="percent",
                    hoverinfo="label+value+percent",
                )
            ]
        )
        fig.update_layout(
            title=dict(text=f"<b>{spec.title}</b>", font=dict(size=14, color=cls.SLATE_900), x=0.04),
            annotations=[
                dict(
                    text=f"<span style='font-size:11px;color:#64748B;'>TOTAL</span><br><b style='font-size:16px;'>{spec.total_badge}</b>",
                    x=0.5, y=0.5, showarrow=False,
                )
            ],
            showlegend=True,
            legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="center", x=0.5),
            margin=dict(l=20, r=20, t=50, b=40),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        return fig

    @classmethod
    def build_comparative_bar_chart(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[go.Figure]:
        spec = cls.build_comparative_bar_spec(tables, kpi, profiles)
        if spec is None:
            return None
        fig = go.Figure()
        for s in spec.series:
            fig.add_trace(go.Bar(x=spec.categories, y=s.data, name=s.name, marker_color=s.color or cls.ELECTRIC_BLUE))
        fig.update_layout(
            barmode="group" if len(spec.series) > 1 else "relative",
            title=dict(text=f"<b>{spec.title}</b>", font=dict(size=14, color=cls.SLATE_900), x=0.04),
            template="plotly_white",
            margin=dict(l=30, r=30, t=50, b=40),
            legend=dict(orientation="h", yanchor="top", y=-0.15, xanchor="center", x=0.5),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        return fig

    @classmethod
    def build_primary_trajectory_chart(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[go.Figure]:
        spec = cls.build_trajectory_spec(tables, kpi, profiles)
        if spec is None:
            return None
        fig = go.Figure()
        for s in spec.series:
            if s.type == "line":
                dash = "dash" if "Forecast" in s.name else "solid"
                fig.add_trace(
                    go.Scatter(
                        x=spec.categories,
                        y=s.data,
                        mode="lines+markers",
                        name=s.name,
                        line=dict(color=s.color or cls.ELECTRIC_BLUE, width=2.5, dash=dash, shape="spline"),
                    )
                )
        fig.update_layout(
            title=dict(text=f"<b>{spec.title}</b>", font=dict(size=14, color=cls.SLATE_900), x=0.04),
            template="plotly_white",
            margin=dict(l=30, r=30, t=50, b=40),
            legend=dict(orientation="h", yanchor="top", y=-0.15, xanchor="center", x=0.5),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        return fig

    @classmethod
    def build_pareto_breakdown(
        cls,
        tables: Dict[str, pd.DataFrame],
        kpi: KPICandidate,
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Optional[go.Figure]:
        df = tables.get(kpi.table_name)
        if df is None or df.empty or kpi.name not in df.columns:
            return None

        dim_col = next(
            (
                c for c, prof in profiles.get(kpi.table_name, {}).items()
                if prof.role == ColumnRole.DIMENSION and 2 <= prof.summary_stats.get("n_unique", 0) <= 25
            ),
            None,
        )
        if not dim_col:
            return None

        try:
            agg_df = (
                df.groupby(dim_col)[kpi.name]
                .sum()
                .reset_index()
                .sort_values(by=kpi.name, ascending=True)
            )
            top_10 = agg_df.tail(10) if len(agg_df) > 10 else agg_df
            fig = px.bar(
                top_10,
                x=kpi.name,
                y=dim_col,
                orientation="h",
                title=f"<b>{kpi.display_name} Distribution by {dim_col.replace('_', ' ').title()}</b>",
                color_discrete_sequence=[cls.SLATE_900],
                template="plotly_white",
            )
            fig.update_layout(
                margin=dict(l=30, r=30, t=50, b=40),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
            )
            return fig
        except Exception:
            return None
