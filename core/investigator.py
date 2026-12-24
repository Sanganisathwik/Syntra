"""
SYNTRA Autonomous Investigation & Root-Cause Engine.
Investigates business objectives across dimensions, runs hypothesis tests and standardized
driver regressions, detects unit-efficiency disparities, and surfaces evidence-backed findings
and prioritized recommendations.
"""

from typing import Dict, List, Any, Optional
import numpy as np
import pandas as pd
from core.kpi_engine import KPICandidate
from core.statistical_core import StatisticalCore
from core.type_fingerprinter import ColumnProfile, ColumnRole


class AutonomousInvestigator:
    """Runs automated multi-angle analytical investigations on working tables."""

    _SENTINEL_STRINGS = {"none", "--", "n/a", "na", "null", "nan", ""}
    _FREE_TEXT_KWS = ("note", "comment", "description", "remark", "memo", "feedback", "reason", "detail")
    _STOPWORD_TOKENS = {"derived", "per", "avg", "total", "pct", "rate", "num", "cnt", "val", "sum", "count"}

    @staticmethod
    def _fmt_val(val: float, format_type: str = "NUMBER") -> str:
        if format_type == "CURRENCY":
            return f"${val:,.2f}"
        if format_type == "PERCENTAGE":
            return f"{val:,.2f}%"
        if abs(val - round(val)) < 1e-6:
            return f"{int(round(val)):,}"
        return f"{val:,.2f}"

    @classmethod
    def _is_valid_business_dim(cls, df: pd.DataFrame, col: str, prof: ColumnProfile) -> bool:
        if prof.role != ColumnRole.DIMENSION or col not in df.columns:
            return False
        if not (2 <= prof.summary_stats.get("n_unique", 0) <= 40):
            return False
        if any(fk in col.lower() for fk in cls._FREE_TEXT_KWS):
            return False
        sample_vals = df[col].dropna().astype(str).head(40)
        if len(sample_vals) > 0 and float(sample_vals.str.split().str.len().mean()) > 4.2:
            return False
        return True

    @classmethod
    def _filter_non_sentinel(cls, df: pd.DataFrame, col: str) -> pd.DataFrame:
        s = df[col].astype(str).str.strip()
        mask = df[col].notna() & (~s.str.lower().isin(cls._SENTINEL_STRINGS))
        return df[mask]

    @classmethod
    def _pick_target_kpi(
        cls,
        kpis: List[KPICandidate],
        objective: Optional[str],
    ) -> Optional[KPICandidate]:
        if not kpis:
            return None
        import re as _re
        obj_low = (objective or "").lower()
        ordered = sorted(
            kpis,
            key=lambda k: (
                k.role != "NORTH_STAR",
                k.format_type != "CURRENCY",
                k.metric_type != "ADDITIVE",
                -k.priority_score,
            ),
        )
        for kpi in ordered:
            tokens = [
                t for t in kpi.name.lower().replace("_", " ").split()
                if len(t) >= 3 and t not in cls._STOPWORD_TOKENS
            ]
            if tokens and any(_re.search(rf"\b{_re.escape(tok)}\b", obj_low) for tok in tokens):
                if kpi.metric_type == "ADDITIVE" or kpi.role in ("NORTH_STAR", "EFFICIENCY"):
                    return kpi
        return next(
            (k for k in ordered if k.role == "NORTH_STAR" and k.format_type == "CURRENCY"),
            next((k for k in ordered if k.role == "NORTH_STAR"), ordered[0]),
        )

    @classmethod
    def _compute_trend_pacing(
        cls,
        df: pd.DataFrame,
        tbl_prof: Dict[str, ColumnProfile],
        metric_col: str,
        kpi_name: str,
        format_type: str = "NUMBER",
    ) -> Optional[Dict[str, Any]]:
        """Computes verified daily run-rate, recent velocity, and target milestone timelines."""
        if metric_col not in df.columns or df.empty:
            return None
        date_col = next(
            (c for c, p in tbl_prof.items() if p.role == ColumnRole.TIMESTAMP and c in df.columns),
            None,
        )
        if not date_col:
            return None

        dts = pd.to_datetime(df[date_col], errors="coerce")
        vals = pd.to_numeric(df[metric_col], errors="coerce")
        valid = pd.DataFrame({"dt": dts, "val": vals}).dropna()
        if valid.empty:
            return None

        # Quarantine corrupt future-dated rows (> now + 1 day) from historical velocity & pacing
        cutoff_dt = pd.Timestamp.now() + pd.Timedelta(days=1)
        hist_valid = valid[valid["dt"] <= cutoff_dt]
        excluded_future_rows = int(len(valid) - len(hist_valid)) if len(hist_valid) >= 5 else 0
        if len(hist_valid) >= 5:
            valid = hist_valid

        min_dt = valid["dt"].min()
        max_dt = valid["dt"].max()
        span_days = max(1, int((max_dt - min_dt).days) + 1)
        current_total = float(valid["val"].sum())

        daily_series = valid.set_index("dt")["val"].resample("D").sum().sort_index()
        daily_counts = valid.set_index("dt")["val"].resample("D").count().sort_index()
        excluded_trailing_date: Optional[str] = None
        complete_series = daily_series
        non_zero_counts = daily_counts[daily_counts > 0]
        if len(non_zero_counts) >= 5:
            med_cnt = float(non_zero_counts.iloc[:-1].median())
            last_cnt = float(daily_counts.iloc[-1])
            if med_cnt >= 3 and last_cnt > 0 and last_cnt < 0.25 * med_cnt and len(daily_series) > 2:
                excluded_trailing_date = daily_series.index[-1].strftime("%Y-%m-%d")
                complete_series = daily_series.iloc[:-1]

        complete_span_days = max(1, len(complete_series))
        complete_total = float(complete_series.sum())
        daily_avg = complete_total / complete_span_days

        if len(complete_series) >= 60:
            recent_rate = float(complete_series.iloc[-30:].mean())
            prior_rate = float(complete_series.iloc[-60:-30].mean())
        elif len(complete_series) >= 14:
            recent_rate = float(complete_series.iloc[-7:].mean())
            prior_rate = float(complete_series.iloc[-14:-7].mean())
        elif len(complete_series) >= 4:
            half = len(complete_series) // 2
            recent_rate = float(complete_series.iloc[half:].mean())
            prior_rate = float(complete_series.iloc[:half].mean())
        else:
            recent_rate = daily_avg
            prior_rate = daily_avg

        if abs(prior_rate) > max(1e-9, 0.10 * abs(daily_avg)):
            velocity_pct = ((recent_rate - prior_rate) / abs(prior_rate)) * 100.0
        elif abs(daily_avg) > 1e-9:
            velocity_pct = ((recent_rate - daily_avg) / abs(daily_avg)) * 100.0
        else:
            velocity_pct = 0.0
        velocity_pct = max(-250.0, min(250.0, velocity_pct))
        velocity_label = (
            "Accelerating" if velocity_pct >= 5.0 else ("Slowing" if velocity_pct <= -5.0 else "Steady")
        )

        milestones = []
        if daily_avg > 0:
            for tgt in (1_000_000.0, 5_000_000.0, 10_000_000.0):
                rem = max(0.0, tgt - current_total)
                milestones.append({
                    "target": tgt,
                    "days_remaining_at_avg_flow": round(rem / daily_avg, 1),
                    "days_total_from_zero": round(tgt / daily_avg, 1),
                    "days_remaining_at_recent_flow": round(rem / recent_rate, 1) if recent_rate > 0 else None,
                })

        return {
            "kpi_name": kpi_name,
            "format_type": format_type,
            "metric_col": metric_col,
            "date_col": date_col,
            "date_min": min_dt.strftime("%Y-%m-%d"),
            "date_max": max_dt.strftime("%Y-%m-%d"),
            "excluded_future_rows": excluded_future_rows,
            "active_span_days": span_days,
            "complete_days_used": complete_span_days,
            "excluded_incomplete_trailing_date": excluded_trailing_date,
            "current_total": round(current_total, 2),
            "daily_avg_rate": round(daily_avg, 2),
            "recent_daily_rate": round(recent_rate, 2),
            "prior_daily_rate": round(prior_rate, 2),
            "velocity_pct": round(velocity_pct, 1),
            "velocity_label": velocity_label,
            "milestones": milestones,
        }

    @classmethod
    def _compute_segment_extremes(
        cls,
        df: pd.DataFrame,
        tbl_prof: Dict[str, ColumnProfile],
        metric_col: str,
        dim_cols: List[str],
    ) -> Dict[str, Any]:
        """Identifies strongest/weakest market segments and highest-sold volume items."""
        out: Dict[str, Any] = {"by_dimension": [], "highest_sold_item": None}
        if metric_col not in df.columns or df.empty:
            return out

        num_vals = pd.to_numeric(df[metric_col], errors="coerce")
        total_sum = float(num_vals.sum())

        for dim_col in dim_cols[:3]:
            clean_sub = cls._filter_non_sentinel(df, dim_col)
            grp_df = (
                pd.DataFrame({"dim": clean_sub[dim_col].astype(str).str.strip(), "val": num_vals.reindex(clean_sub.index)})
                .dropna()
            )
            grp = (
                grp_df.groupby("dim")["val"]
                .agg(["sum", "count"])
                .sort_values("sum", ascending=False)
            )
            if len(grp) < 2:
                continue
            top_name = str(grp.index[0])
            bot_name = str(grp.index[-1])
            top_val = float(grp.iloc[0]["sum"])
            bot_val = float(grp.iloc[-1]["sum"])
            out["by_dimension"].append({
                "dimension": dim_col,
                "strongest": {
                    "segment": top_name,
                    "total": round(top_val, 2),
                    "share_pct": round((top_val / total_sum) * 100, 1) if total_sum else 0.0,
                    "orders": int(grp.iloc[0]["count"]),
                },
                "weakest": {
                    "segment": bot_name,
                    "total": round(bot_val, 2),
                    "share_pct": round((bot_val / total_sum) * 100, 1) if total_sum else 0.0,
                    "orders": int(grp.iloc[-1]["count"]),
                },
            })

        # Highest sold product/item by physical units or order count
        vol_col = next(
            (
                c for c, p in tbl_prof.items()
                if c in df.columns
                and p.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC)
                and any(tok in c.lower() for tok in ("unit", "qty", "quantity", "sold", "volume", "items"))
            ),
            None,
        )
        prod_dim = next(
            (
                d for d in dim_cols
                if any(tok in d.lower() for tok in ("product", "item", "sku", "category", "model", "service"))
            ),
            dim_cols[0] if dim_cols else None,
        )
        if prod_dim:
            clean_prod = cls._filter_non_sentinel(df, prod_dim)
            if vol_col:
                vol_series = pd.to_numeric(clean_prod[vol_col], errors="coerce")
                pgrp = (
                    pd.DataFrame({"item": clean_prod[prod_dim].astype(str).str.strip(), "vol": vol_series})
                    .dropna()
                    .groupby("item")["vol"]
                    .sum()
                    .sort_values(ascending=False)
                )
                if not pgrp.empty:
                    out["highest_sold_item"] = {
                        "dimension": prod_dim,
                        "item": str(pgrp.index[0]),
                        "volume": round(float(pgrp.iloc[0]), 2),
                        "volume_col": vol_col,
                    }
            else:
                cnt_grp = clean_prod[prod_dim].astype(str).str.strip().value_counts()
                if not cnt_grp.empty:
                    out["highest_sold_item"] = {
                        "dimension": prod_dim,
                        "item": str(cnt_grp.index[0]),
                        "volume": int(cnt_grp.iloc[0]),
                        "volume_col": "record_count",
                    }
        return out

    @classmethod
    def investigate(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        kpis: List[KPICandidate],
        kitagawa_drivers: Optional[Dict[str, Any]] = None,
        anomalies: Optional[List[Dict[str, Any]]] = None,
        objective: Optional[str] = None,
        unresolved_hitl_count: int = 0,
        unresolved_hitl_titles: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        target_kpi = cls._pick_target_kpi(kpis, objective)
        findings: List[Dict[str, Any]] = []
        hypothesis_tests: List[Dict[str, Any]] = []
        recommendations: List[Dict[str, Any]] = []
        regression_result: Optional[Dict[str, Any]] = None

        if not target_kpi or target_kpi.table_name not in tables:
            return {
                "target_kpi": None,
                "findings": findings,
                "hypothesis_tests": hypothesis_tests,
                "regression": None,
                "recommendations": recommendations,
            }

        df = tables[target_kpi.table_name]
        tbl_prof = profiles.get(target_kpi.table_name, {})
        metric_col = (
            target_kpi.source_columns[0]
            if target_kpi.metric_type == "SYNTHETIC" and target_kpi.source_columns
            else target_kpi.name
        )

        # 1. Hypothesis Tests & Concentration across up to 4 Business Dimensions
        dim_cols = [
            c for c, p in tbl_prof.items()
            if cls._is_valid_business_dim(df, c, p)
        ]
        # Prefer high-signal business columns over generic flags
        dim_cols.sort(
            key=lambda c: (
                0
                if any(kw in c.lower() for kw in ("product", "category", "region", "market", "branch", "channel", "segment", "tier", "country"))
                else 1
            )
        )

        suppressed_weak_count = 0
        if metric_col in df.columns:
            raw_tests: List[Dict[str, Any]] = []
            dim_exclusion_counts: Dict[str, int] = {}
            for dim_col in dim_cols[:4]:
                clean_dim_df = cls._filter_non_sentinel(df, dim_col)
                valid_pair_df = clean_dim_df.dropna(subset=[metric_col])
                excl_n = max(0, len(df) - len(valid_pair_df))
                dim_exclusion_counts[dim_col] = excl_n
                test_res = StatisticalCore.run_group_comparison(valid_pair_df, dim_col, metric_col)
                if "error" not in test_res:
                    test_res["excluded_null_rows"] = excl_n
                    raw_tests.append(test_res)

            # Benjamini-Hochberg FDR adjustment for multiple hypothesis testing
            m_tests = len(raw_tests)
            if m_tests > 0:
                sorted_idx = sorted(range(m_tests), key=lambda idx: raw_tests[idx]["p_value"])
                prev_adj = 1.0
                for rank_rev, orig_idx in enumerate(reversed(sorted_idx)):
                    rank = m_tests - rank_rev
                    raw_p = float(raw_tests[orig_idx]["p_value"])
                    adj = min(prev_adj, (raw_p * m_tests) / rank, 1.0)
                    prev_adj = adj
                    raw_tests[orig_idx]["adjusted_p_value"] = round(adj, 4)

            for test_res in raw_tests:
                adj_p = float(test_res.get("adjusted_p_value", test_res["p_value"]))
                hi = test_res["highest_group"]
                lo = test_res["lowest_group"]
                min_group_n = min(int(hi.get("n", 0)), int(lo.get("n", 0)))
                excl_rows = int(test_res.get("excluded_null_rows", 0))
                n_total = max(0, len(df) - excl_rows)
                test_res["n_total"] = n_total
                test_res["min_group_n"] = min_group_n
                test_res["is_significant"] = bool(adj_p < 0.05 and min_group_n >= 3)
                hypothesis_tests.append(test_res)

                # Hide weak/underpowered findings unless no significant findings exist
                if min_group_n < 3 or (adj_p >= 0.15 and any(t.get("is_significant") for t in raw_tests)):
                    suppressed_weak_count += 1
                    continue

                hi_fmt = cls._fmt_val(float(hi["mean"]), target_kpi.format_type)
                lo_fmt = cls._fmt_val(float(lo["mean"]), target_kpi.format_type)
                excl_note = f"; {excl_rows:,} null/blank rows excluded" if excl_rows > 0 else ""
                sig_text = (
                    f"statistically reliable difference ({test_res['test_name']}, n={n_total:,}, p_adj={adj_p:.4f}, {test_res['effect_label']}={test_res['effect_size']:.2f}{excl_note})"
                    if test_res["is_significant"]
                    else f"moderate spread (n={n_total:,}, p_adj={adj_p:.4f}{excl_note} — sample variation not ruled out)"
                )
                findings.append({
                    "finding_id": f"seg_{test_res['group_col']}",
                    "category": "SEGMENT_VARIANCE",
                    "severity": "high" if test_res["is_significant"] else "medium",
                    "n_samples": n_total,
                    "title": (
                        f"{test_res['group_col']} is a likely driver of spread in {target_kpi.display_name}"
                        if test_res["is_significant"]
                        else f"{test_res['group_col']} shows notable differences in {target_kpi.display_name}"
                    ),
                    "plain_summary": (
                        f"'{hi['group']}' averages {hi_fmt} per record ({hi['n']:,} records) compared with "
                        f"'{lo['group']}' at {lo_fmt} ({lo['n']:,} records) across {n_total:,} valid records"
                        + (f" ({excl_rows:,} blank/sentinel rows excluded)." if excl_rows > 0 else ".")
                    ),
                    "evidence": (
                        f"Metric={target_kpi.display_name}, n={n_total:,}: Highest avg in '{hi['group']}' ({hi_fmt}, n={hi['n']:,}) vs. "
                        f"lowest in '{lo['group']}' ({lo_fmt}, n={lo['n']:,}); {sig_text}."
                    ),
                    "is_significant": test_res["is_significant"],
                    "next_action": f"Compare '{lo['group']}' against '{hi['group']}' in Visual Analytics or ask the AI Analyst what differentiates them.",
                })

        # 2. Check Synthetic Efficiency Ratios (e.g. Cost/km, AOV) across top dimension
        eff_synthetics = [
            k for k in kpis
            if k.metric_type == "SYNTHETIC"
            and k.table_name == target_kpi.table_name
            and len(k.source_columns) == 2
            and all(sc in df.columns for sc in k.source_columns)
        ]
        if dim_cols and eff_synthetics:
            top_dim = dim_cols[0]
            clean_eff_df = cls._filter_non_sentinel(df, top_dim)
            for eff in eff_synthetics[:2]:
                c1, c2 = eff.source_columns
                tmp = clean_eff_df[[top_dim, c1, c2]].copy()
                tmp[c1] = pd.to_numeric(tmp[c1], errors="coerce")
                if eff.is_count_distinct_denom or not pd.api.types.is_numeric_dtype(tmp[c2]):
                    grp = tmp.dropna(subset=[top_dim, c1]).groupby(top_dim).agg(_n=(c1, "sum"), _d=(c2, "nunique")).reset_index()
                else:
                    tmp[c2] = pd.to_numeric(tmp[c2], errors="coerce").fillna(0.0)
                    grp = tmp.dropna(subset=[top_dim, c1]).groupby(top_dim)[[c1, c2]].sum().reset_index().rename(columns={c1: "_n", c2: "_d"})
                grp = grp[grp["_d"] > 0]
                if len(grp) >= 2:
                    if eff.name == "derived_gross_margin_pct":
                        grp["_val"] = np.where(grp["_n"] != 0, ((grp["_n"] - grp["_d"]) / grp["_n"]) * 100.0, 0.0)
                    elif eff.name == "derived_shipping_pct_revenue":
                        grp["_val"] = np.where(grp["_d"] != 0, (grp["_n"] / grp["_d"]) * 100.0, 0.0)
                    else:
                        grp["_val"] = grp["_n"] / grp["_d"]
                    grp = grp.sort_values("_val", ascending=False)
                    best_row = grp.iloc[0]
                    worst_row = grp.iloc[-1]
                    ratio_gap = float(best_row["_val"]) / float(worst_row["_val"]) if float(worst_row["_val"]) > 0 else 0.0
                    if ratio_gap >= 1.5 or eff.format_type == "PERCENTAGE":
                        best_fmt = cls._fmt_val(float(best_row["_val"]), eff.format_type)
                        worst_fmt = cls._fmt_val(float(worst_row["_val"]), eff.format_type)
                        n_eff = int(len(tmp.dropna()))
                        findings.append({
                            "finding_id": f"eff_{eff.name}_{top_dim}",
                            "category": "EFFICIENCY_DISPARITY",
                            "severity": "high" if ratio_gap >= 3.0 else "medium",
                            "n_samples": n_eff,
                            "title": f"{eff.display_name} varies strongly across {top_dim}",
                            "plain_summary": (
                                f"'{best_row[top_dim]}' runs at {best_fmt} vs. '{worst_row[top_dim]}' at {worst_fmt} across {n_eff:,} records."
                            ),
                            "evidence": (
                                f"Metric={eff.display_name}, n={n_eff:,}: '{best_row[top_dim]}' averages {best_fmt} vs. "
                                f"'{worst_row[top_dim]}' at {worst_fmt}"
                                + (f" ({ratio_gap:.1f}x spread)." if ratio_gap >= 1.5 else ".")
                            ),
                            "is_significant": True,
                            "next_action": f"Review pricing, unit rates, or volume mix on '{best_row[top_dim]}' vs '{worst_row[top_dim]}'.",
                        })
                        if eff.name in ("derived_cost_per_distance", "derived_cost_per_shipment", "derived_cac"):
                            recommendations.append({
                                "priority": "P1",
                                "title": f"Audit unit cost on '{best_row[top_dim]}' ({eff.display_name})",
                                "rationale": (
                                    f"'{best_row[top_dim]}' runs at {best_fmt} per unit compared to "
                                    f"{worst_fmt} on '{worst_row[top_dim]}'."
                                ),
                                "expected_impact": "High cost-reduction leverage if volume can be rebalanced or rates renegotiated.",
                                "assumption": "Assumes comparable service levels/route complexity across segments.",
                            })

        # 3. Standardized Driver Regression
        if metric_col in df.columns:
            num_features = [
                c for c, p in tbl_prof.items()
                if p.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC)
                and c != metric_col
                and c in df.columns
            ]
            if num_features:
                reg_res = StatisticalCore.run_driver_regression(df, metric_col, num_features[:8])
                if "error" not in reg_res:
                    regression_result = reg_res
                    top_driver = reg_res["drivers"][0] if reg_res["drivers"] else None
                    if top_driver and reg_res["n_obs"] >= 8 and reg_res["r_squared"] >= 0.10:
                        findings.append({
                            "finding_id": f"reg_{metric_col}",
                            "category": "DRIVER_REGRESSION",
                            "severity": "medium",
                            "n_samples": reg_res["n_obs"],
                            "title": f"Top likely driver associated with {target_kpi.display_name}: {top_driver['feature']}",
                            "plain_summary": (
                                f"Across {reg_res['n_obs']} records, '{top_driver['feature']}' moves together with {target_kpi.display_name} "
                                f"({'same direction' if top_driver['pearson_r'] >= 0 else 'opposite direction'}, association only — not proven cause)."
                            ),
                            "evidence": (
                                f"Standardized OLS (n={reg_res['n_obs']}, R²={reg_res['r_squared']:.2f}): "
                                f"'{top_driver['feature']}' has beta={top_driver['standardized_beta']:+.2f} "
                                f"(r={top_driver['pearson_r']:+.2f}). Note: observational association does not prove causation."
                            ),
                            "is_significant": reg_res["r_squared"] >= 0.25,
                            "next_action": f"Test how changes in '{top_driver['feature']}' affect {target_kpi.display_name} across top segments.",
                        })

        # 4. Kitagawa Root-Cause Finding & Anomaly Evidence
        if kitagawa_drivers and "dimension" in kitagawa_drivers:
            kd = kitagawa_drivers
            n_kit = int((kd.get("sample_size_t0") or 0) + (kd.get("sample_size_t1") or 0))
            kd_fmt = str(kd.get("format_type") or target_kpi.format_type)
            num_name = str(kd.get("numerator") or target_kpi.display_name)
            den_name = "record" if kd.get("denominator") == "_tx_count" else str(kd.get("denominator") or "unit")
            rate_label = f"{num_name} per {den_name}"
            r_before = cls._fmt_val(float(kd["overall_rate_before"]), kd_fmt)
            r_after = cls._fmt_val(float(kd["overall_rate_after"]), kd_fmt)
            excl_kd = int(kd.get("excluded_rows") or 0)
            period_window = (
                f" ({kd['period_t0']} vs. {kd['period_t1']})"
                if kd.get("period_t0") and kd.get("period_t1")
                else ""
            )
            findings.append({
                "finding_id": "kitagawa_root_cause",
                "category": "ROOT_CAUSE_DECOMPOSITION",
                "severity": "high" if kd.get("is_statistically_significant") else "medium",
                "n_samples": n_kit,
                "title": f"Likely contributor to {rate_label} shift: {kd.get('primary_driver')} ({kd.get('dimension')})",
                "plain_summary": (
                    f"{rate_label} moved from {r_before} to {r_after}{period_window} across {n_kit:,} records"
                    + (f" ({excl_kd:,} blank/sentinel rows excluded)" if excl_kd > 0 else "")
                    + f", mostly associated with {str(kd.get('primary_driver', 'segment shifts')).lower()}."
                ),
                "evidence": (
                    f"Metric={rate_label}, n={n_kit:,} (t0={kd.get('sample_size_t0')}, t1={kd.get('sample_size_t1')})"
                    + (f", excluded={excl_kd:,}" if excl_kd > 0 else "")
                    + f": Shifted from {r_before} to {r_after} "
                    f"(Net Δ={kd['total_variance']:+,.2f}: Rate={kd['total_rate_effect']:+,.2f}, "
                    f"Mix={kd['total_mix_effect']:+,.2f}, Interaction={kd['total_interaction_effect']:+,.2f}). "
                    + (kd["power_warning"] if kd.get("power_warning") else f"p={kd.get('p_value')}")
                ),
                "is_significant": bool(kd.get("is_statistically_significant")),
                "next_action": f"Inspect Trends & Drivers across {kd['dimension']} to verify rate vs mix contributors.",
            })
            if kd.get("total_rate_effect", 0) < 0:
                recommendations.append({
                    "priority": "P1",
                    "title": f"Investigate negative within-segment {rate_label} shift across {kd['dimension']}",
                    "rationale": f"Within-segment rate effect contributed {kd['total_rate_effect']:+,.2f} to overall variance across {n_kit:,} records.",
                    "expected_impact": "Recovers unit economics by addressing discounting, pricing, or conversion decay.",
                    "assumption": "Verify unresolved data-quality flags before acting on period comparisons.",
                })

        if anomalies:
            findings.append({
                "finding_id": "time_anomalies",
                "category": "ANOMALY_DETECTION",
                "severity": "medium",
                "title": f"Detected {len(anomalies)} {target_kpi.display_name} time-series anomaly point(s)",
                "evidence": "; ".join(
                    f"{str(a['index'])[:10]} ({a['direction']}, val={cls._fmt_val(float(a['value']), target_kpi.format_type)}, Z={float(a['z_score']):+.2f})"
                    for a in anomalies[:4]
                ),
                "is_significant": True,
            })

        if unresolved_hitl_count > 0:
            short_cats: List[str] = []
            seen_cat: set = set()
            for t in (unresolved_hitl_titles or []):
                head = t.split(":")[0].split(" in [")[0].strip()
                if head and head not in seen_cat:
                    seen_cat.add(head)
                    short_cats.append(head)
            checks_desc = f" ({', '.join(short_cats[:4])})" if short_cats else ""
            recommendations.insert(0, {
                "priority": "P0",
                "title": f"Resolve {unresolved_hitl_count} open data-quality check(s){checks_desc}",
                "rationale": "Unrepaired schema/formula/duplicate discrepancies directly distort aggregate totals and rates until approved.",
                "expected_impact": "Ensures financial and operational reconciliation before executive distribution.",
                "assumption": "Use supervised preview in Integrity & Data to validate row/total impact.",
            })

        if not recommendations:
            recommendations.append({
                "priority": "P2",
                "title": f"Monitor {target_kpi.display_name} across top segments",
                "rationale": "All baseline integrity checks passed with no critical negative variance.",
                "expected_impact": "Establishes an ongoing benchmark for weekly/monthly variance tracking.",
                "assumption": "Refresh dataset periodically to detect emerging shifts.",
            })

        trend_pacing = (
            cls._compute_trend_pacing(df, tbl_prof, metric_col, target_kpi.display_name, format_type=target_kpi.format_type)
            if metric_col in df.columns
            else None
        )
        segment_extremes = (
            cls._compute_segment_extremes(df, tbl_prof, metric_col, dim_cols)
            if metric_col in df.columns
            else {"by_dimension": [], "highest_sold_item": None}
        )

        return {
            "target_kpi": target_kpi.display_name,
            "findings": findings,
            "hypothesis_tests": hypothesis_tests,
            "regression": regression_result,
            "recommendations": recommendations,
            "trend_pacing": trend_pacing,
            "segment_extremes": segment_extremes,
            "suppressed_weak_findings": suppressed_weak_count,
        }
