"""
Calibrated Uncertainty & Human-in-the-Loop (HITL) Engine.
Monitors risk dimensions and triggers actionable review cards when confidence < 0.85.
Attaches executable repair metadata so Orchestrator can apply fixes programmatically.
"""

import re
from typing import Dict, List, Any, Optional, Tuple
import numpy as np
import pandas as pd
from core.type_fingerprinter import ColumnProfile, ColumnRole
from core.relational_graph import JoinEdge
from core.kpi_engine import KPICandidate
from core.algebraic_discovery import AlgebraicDiscovery


class ReviewCard:
    def __init__(
        self,
        card_id: str,
        category: str,  # "JOIN_AMBIGUITY", "METRIC_SELECTION", "TEMPORAL_GRAIN", "DATA_QUALITY"
        title: str,
        description: str,
        confidence: float,
        default_choice: str,
        options: List[Dict[str, str]],
        target_table: Optional[str] = None,
        flagged_row_ids: Optional[List[Any]] = None,
        repair_action: Optional[str] = None,  # "drop_rows", "recompute_formula", "pre_aggregate_join", etc.
        repair_params: Optional[Dict[str, Any]] = None,
    ):
        self.card_id = card_id
        self.category = category
        self.title = title
        self.description = description
        self.confidence = confidence
        self.default_choice = default_choice
        self.options = options
        self.target_table = target_table
        self.flagged_row_ids = flagged_row_ids or []
        self.repair_action = repair_action
        self.repair_params = repair_params or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "card_id": self.card_id,
            "category": self.category,
            "title": self.title,
            "description": self.description,
            "confidence": round(self.confidence, 3),
            "default_choice": self.default_choice,
            "options": self.options,
            "target_table": self.target_table,
            "flagged_row_ids": self.flagged_row_ids,
            "repair_action": self.repair_action,
            "repair_params": self.repair_params,
        }


class ConfidenceEngine:
    AUTONOMOUS_THRESHOLD = 0.85

    @classmethod
    def evaluate(
        cls,
        tables_count: int,
        profiles: Dict[str, Dict[str, ColumnProfile]],
        joins: List[JoinEdge],
        kpis: List[KPICandidate],
        domain_confidence: float,
        tables: Optional[Dict[str, Any]] = None,
        ingest_metadata: Optional[Dict[str, Any]] = None,
    ) -> Tuple[float, List[ReviewCard]]:
        review_cards: List[ReviewCard] = []
        penalties = 0.0

        # Check skipped CSV lines recorded during ingestion
        if ingest_metadata and ingest_metadata.get("skipped_lines"):
            for tbl, lines in ingest_metadata["skipped_lines"].items():
                if lines:
                    penalties += 0.08
                    review_cards.append(
                        ReviewCard(
                            card_id=f"csv_skipped_lines_{tbl}",
                            category="DATA_QUALITY",
                            title=f"Malformed CSV Rows Skipped in [{tbl}]",
                            description=f"Skipped {len(lines)} malformed CSV line(s) at line number(s): {', '.join(map(str, lines[:10]))}.",
                            confidence=0.80,
                            default_choice="acknowledge_skipped",
                            options=[
                                {
                                    "id": "acknowledge_skipped",
                                    "label": "Proceed Without Skipped Lines (Recommended)",
                                    "description": "Continues analysis on clean parsed rows.",
                                }
                            ],
                            target_table=tbl,
                            flagged_row_ids=[f"line_{ln}" for ln in lines],
                            repair_action="acknowledge_skipped",
                        )
                    )

        # Check encoding fallback / garbled characters detected during ingestion
        if ingest_metadata and ingest_metadata.get("garbled_text_detected"):
            penalties += 0.08
            first_tbl = next(iter(tables.keys()), "Upload") if tables else "Upload"
            review_cards.append(
                ReviewCard(
                    card_id=f"encoding_garbled_{first_tbl}",
                    category="DATA_QUALITY",
                    title=f"Possible Garbled Text After Encoding Fallback [{first_tbl}]",
                    description=(
                        f"File was decoded using fallback '{ingest_metadata.get('encoding', 'latin1')}' and shows mojibake/replacement characters. "
                        "Verify dimension names or re-upload as UTF-8."
                    ),
                    confidence=0.72,
                    default_choice="keep_raw",
                    options=[
                        {
                            "id": "keep_raw",
                            "label": "Acknowledge Encoding Warning",
                            "description": "Proceeds while flagging category text as potentially garbled.",
                        }
                    ],
                    target_table=first_tbl,
                    flagged_row_ids=[],
                    repair_action="keep_raw",
                )
            )

        # Check ambiguous DD/MM vs MM/DD dates detected during SpatialExtractor parsing
        if tables:
            for tbl_name, df in tables.items():
                ambig_dates = (getattr(df, "attrs", {}) or {}).get("ambiguous_dates") or {}
                for dcol, samples in ambig_dates.items():
                    penalties += 0.06
                    sample_txt = ", ".join(str(s) for s in samples[:3])
                    review_cards.append(
                        ReviewCard(
                            card_id=f"ambiguous_date_{tbl_name}_{dcol}",
                            category="TEMPORAL_GRAIN",
                            title=f"Ambiguous Date Format (MM/DD vs DD/MM) in [{tbl_name}.{dcol}]",
                            description=(
                                f"Sample values ({sample_txt}) have day and month values <= 12, so DD/MM vs MM/DD cannot be determined automatically."
                            ),
                            confidence=0.65,
                            default_choice="month_first",
                            options=[
                                {
                                    "id": "month_first",
                                    "label": "Month First (MM/DD/YYYY — US Format)",
                                    "description": "Keep standard MM/DD parsing.",
                                },
                                {
                                    "id": "day_first",
                                    "label": "Day First (DD/MM/YYYY — International Format)",
                                    "description": "Swap day & month for ambiguous numeric dates.",
                                },
                            ],
                            target_table=tbl_name,
                            flagged_row_ids=[],
                            repair_action="reparse_dates",
                            repair_params={"column": dcol},
                        )
                    )

        # Dimension 0: Row-Level Integrity & Mathematical Discrepancy Audit
        if tables:
            for tbl_name, df in tables.items():
                if df.empty:
                    continue

                tbl_profiles = profiles.get(tbl_name, {})

                # Check 0.1: Full-table row-wise completeness scan across required ADDITIVE_METRIC columns
                # Required = ADDITIVE_METRIC column populated in >=65% of rows (avoids false positives on optional columns)
                required_additive_cols = [
                    c for c, prof in tbl_profiles.items()
                    if prof.role == ColumnRole.ADDITIVE_METRIC
                    and prof.null_ratio <= 0.35
                    and c in df.columns
                ]

                if len(df) >= 3 and required_additive_cols:
                    missing_mask = df[required_additive_cols].isna().any(axis=1)
                    incomplete_rows = df[missing_mask]
                    if not incomplete_rows.empty:
                        row_indices = [int(idx) for idx in incomplete_rows.index]
                        id_col = next(
                            (c for c, p in tbl_profiles.items() if p.role in (ColumnRole.PRIMARY_KEY, ColumnRole.FOREIGN_KEY)),
                            df.columns[0],
                        )
                        flagged_ids = [str(val) for val in incomplete_rows[id_col].head(10)]
                        missing_cols_found = [
                            c for c in required_additive_cols if incomplete_rows[c].isna().any()
                        ]
                        penalties += 0.15
                        review_cards.append(
                            ReviewCard(
                                card_id=f"incomplete_rows_{tbl_name}",
                                category="DATA_QUALITY",
                                title=f"Incomplete Required Metrics: {', '.join(flagged_ids[:3])} in [{tbl_name}]",
                                description=(
                                    f"Found {len(incomplete_rows)} row(s) missing required additive metric(s) "
                                    f"({', '.join(missing_cols_found)}). Example ID(s): {', '.join(flagged_ids[:5])}."
                                ),
                                confidence=0.65,
                                default_choice="drop_rows",
                                options=[
                                    {
                                        "id": "drop_rows",
                                        "label": "Exclude Incomplete Record(s) from Totals (Recommended)",
                                        "description": "Drops incomplete row(s) so totals and averages are not skewed.",
                                    },
                                    {
                                        "id": "impute_zero",
                                        "label": "Impute Missing Required Metrics as Zero",
                                        "description": "Keeps records and fills missing numeric cells with 0.",
                                    },
                                    {
                                        "id": "keep_raw",
                                        "label": "Keep As-Is",
                                        "description": "Retains rows with nulls untouched.",
                                    },
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=flagged_ids,
                                repair_action="drop_rows",
                                repair_params={
                                    "row_indices": row_indices,
                                    "missing_cols": missing_cols_found,
                                },
                            )
                        )

                # Check 0.2: Formula Invariant Check (Units * Price * (1 - Discount) == Gross Revenue)
                u_col = next(
                    (
                        c for c in df.columns
                        if "price" not in c.lower()
                        and (
                            c.lower().strip() in ("quantity", "qty", "units", "units_sold", "units sold")
                            or ("unit" in c.lower() and "sold" in c.lower())
                        )
                    ),
                    None,
                )
                p_col = next((c for c in df.columns if "price" in c.lower() and "revenue" not in c.lower()), None)
                d_col = next((c for c in df.columns if "discount" in c.lower()), None)
                rev_col = next(
                    (
                        c for c in df.columns
                        if (
                            "revenue" in c.lower()
                            or "gross_sales" in c.lower()
                            or "gross sales" in c.lower()
                            or c.lower().strip() in ("total", "amount", "sales", "total_sales")
                        )
                        and "margin" not in c.lower()
                        and "income" not in c.lower()
                        and "pct" not in c.lower()
                        and "percent" not in c.lower()
                    ),
                    None,
                )

                if u_col and p_col and rev_col:
                    try:
                        units = pd.to_numeric(df[u_col], errors="coerce").fillna(0)
                        price = pd.to_numeric(df[p_col], errors="coerce").fillna(0)
                        disc = pd.to_numeric(df[d_col], errors="coerce").fillna(0) if d_col else 0
                        expected_rev = units * price * (1.0 - disc)
                        actual_rev = pd.to_numeric(df[rev_col], errors="coerce").fillna(0)

                        diff_mask = (expected_rev > 0) & (np.abs(expected_rev - actual_rev) / expected_rev > 0.40)
                        bad_rows = df[diff_mask]
                        sum_exp = float(expected_rev.sum())
                        sum_act = float(actual_rev.sum())
                        agg_ratio_err = abs(sum_exp - sum_act) / max(1e-9, abs(sum_act)) if sum_act > 0 else 0.0

                        if not bad_rows.empty:
                            bad_ids = [str(val) for val in bad_rows.iloc[:, 0].head(10)]
                            bad_indices = [int(idx) for idx in bad_rows.index]
                            penalties += 0.15
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"math_discrepancy_{tbl_name}",
                                    category="DATA_QUALITY",
                                    title=f"Pricing Formula Inconsistency in [{tbl_name}]: {', '.join(bad_ids[:3])}",
                                    description=(
                                        f"Calculated expected revenue ({u_col} * {p_col}) diverges from "
                                        f"recorded '{rev_col}' by >40% in {len(bad_rows)} record(s) "
                                        f"(Aggregate expected ${sum_exp:,.0f} vs recorded ${sum_act:,.0f}). "
                                        f"Example: ID {bad_ids[0]} recorded as ${actual_rev.loc[bad_rows.index[0]]:,.2f} "
                                        f"vs expected ${expected_rev.loc[bad_rows.index[0]]:,.2f}."
                                    ),
                                    confidence=0.60,
                                    default_choice="recompute_formula",
                                    options=[
                                        {
                                            "id": "recompute_formula",
                                            "label": "Auto-Correct Using Pricing Formula (Recommended)",
                                            "description": "Recomputes revenue as Units * Price * (1 - Discount) for flagged rows.",
                                        },
                                        {
                                            "id": "drop_rows",
                                            "label": "Exclude Discrepant Record(s)",
                                            "description": "Removes flagged rows from the working table.",
                                        },
                                        {
                                            "id": "keep_raw",
                                            "label": "Trust Recorded Revenue (Unit Price is Bundle/List)",
                                            "description": "Assumes Unit Price reflects catalog/bundle pricing rather than unit transaction rate.",
                                        },
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=bad_ids,
                                    repair_action="recompute_formula",
                                    repair_params={
                                        "target_col": rev_col,
                                        "units_col": u_col,
                                        "price_col": p_col,
                                        "discount_col": d_col,
                                        "row_indices": bad_indices,
                                    },
                                )
                            )
                        elif agg_ratio_err > 0.25 and sum_exp > 0:
                            penalties += 0.15
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"agg_invariant_{tbl_name}",
                                    category="DATA_QUALITY",
                                    title=f"Aggregate Price x Quantity Mismatch in [{tbl_name}]",
                                    description=(
                                        f"SUM({p_col} * {u_col}) = ${sum_exp:,.0f}, which diverges from "
                                        f"SUM({rev_col}) = ${sum_act:,.0f} ({sum_exp / max(1.0, sum_act):.1f}x)."
                                    ),
                                    confidence=0.62,
                                    default_choice="keep_raw",
                                    options=[
                                        {"id": "keep_raw", "label": "Keep Recorded Revenue & Mark Price as List/Bundle", "description": "Retains recorded revenue totals."},
                                        {"id": "recompute_formula", "label": "Recompute Revenue = Price * Quantity", "description": "Overwrites revenue column with line-level Price * Quantity."},
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="recompute_formula",
                                    repair_params={
                                        "target_col": rev_col,
                                        "units_col": u_col,
                                        "price_col": p_col,
                                        "discount_col": d_col,
                                        "row_indices": list(df.index),
                                    },
                                )
                            )
                    except Exception:
                        pass

                # Check 0.3: Language-Agnostic Algebraic Invariant Audit (A * B = C or A + B = C)
                already_flagged_rhs = {
                    c.repair_params.get("target_col")
                    for c in review_cards
                    if c.target_table == tbl_name and c.repair_params
                }
                try:
                    alg_eqs = AlgebraicDiscovery.discover_equations(df)
                    for eq in alg_eqs:
                        if eq.op not in ("ADD", "MUL") or not eq.violating_indices:
                            continue
                        if eq.rhs_col in already_flagged_rhs:
                            continue
                        bad_ids = [str(df.loc[idx, df.columns[0]]) for idx in eq.violating_indices[:10] if idx in df.index]
                        penalties += 0.12
                        review_cards.append(
                            ReviewCard(
                                card_id=f"algebraic_discrepancy_{tbl_name}_{eq.rhs_col}",
                                category="DATA_QUALITY",
                                title=f"Discovered Equation Violation ({eq.formula}) in [{tbl_name}]",
                                description=(
                                    f"Discovered mathematical invariant '{eq.formula}' holds across {eq.match_rate:.0%} of {eq.n_evaluated} rows, "
                                    f"but diverges by >25% in {len(eq.violating_indices)} record(s): {', '.join(bad_ids[:5])}."
                                ),
                                confidence=round(eq.match_rate, 3),
                                default_choice="recompute_algebraic",
                                options=[
                                    {
                                        "id": "recompute_algebraic",
                                        "label": f"Auto-Correct '{eq.rhs_col}' via Discovered Formula (Recommended)",
                                        "description": f"Recomputes '{eq.rhs_col}' using {eq.formula} on flagged rows.",
                                    },
                                    {
                                        "id": "drop_rows",
                                        "label": "Exclude Violating Record(s)",
                                        "description": "Removes flagged rows from the working table.",
                                    },
                                    {
                                        "id": "keep_raw",
                                        "label": "Keep As-Is",
                                        "description": "Retains raw values untouched.",
                                    },
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=bad_ids,
                                repair_action="recompute_algebraic",
                                repair_params={
                                    "op": eq.op,
                                    "lhs_cols": eq.lhs_cols,
                                    "target_col": eq.rhs_col,
                                    "row_indices": eq.violating_indices,
                                },
                            )
                        )
                        already_flagged_rhs.add(eq.rhs_col)
                except Exception:
                    pass

                # Check 0.4: Unnormalized Boolean Variants (No/no/NO/n/N/False vs Yes/True)
                _bool_truthy = {"yes", "y", "true", "t", "1", "1.0"}
                _bool_falsy = {"no", "n", "false", "f", "0", "0.0"}
                _bool_all = _bool_truthy | _bool_falsy
                for col_name, prof in tbl_profiles.items():
                    if col_name not in df.columns or prof.role != ColumnRole.DIMENSION:
                        continue
                    s_nonnull = df[col_name].dropna().astype(str).str.strip()
                    if s_nonnull.empty:
                        continue
                    raw_uniques = set(s_nonnull.unique())
                    lowered = {v.lower() for v in raw_uniques}
                    if len(raw_uniques) > 2 and lowered.issubset(_bool_all) and len(lowered) <= 6:
                        penalties += 0.08
                        sample_v = ", ".join(sorted(raw_uniques)[:8])
                        review_cards.append(
                            ReviewCard(
                                card_id=f"normalize_booleans_{tbl_name}_{col_name}",
                                category="DATA_QUALITY",
                                title=f"Unnormalized Boolean Variants in [{tbl_name}.{col_name}]",
                                description=f"Found {len(raw_uniques)} mixed boolean representations ({sample_v}). Standardize to Yes / No.",
                                confidence=0.68,
                                default_choice="normalize_booleans",
                                options=[
                                    {"id": "normalize_booleans", "label": "Standardize to Yes / No (Recommended)", "description": "Maps Yes/True/Y/1 -> Yes and No/False/N/0 -> No."},
                                    {"id": "keep_raw", "label": "Keep Raw Labels", "description": "Retains original string variants."},
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=[],
                                repair_action="normalize_booleans",
                                repair_params={"column": col_name},
                            )
                        )

                # Check 0.5: Mixed-Case Category Duplicates ('Machinery Parts' vs 'machinery parts')
                _text_skip = ("note", "comment", "description", "remark", "memo")
                for col_name, prof in tbl_profiles.items():
                    if col_name not in df.columns or prof.role != ColumnRole.DIMENSION:
                        continue
                    if any(tok in col_name.lower() for tok in _text_skip):
                        continue
                    s_nonnull = df[col_name].dropna().astype(str).str.strip()
                    n_raw = s_nonnull.nunique()
                    if 2 <= n_raw <= 80:
                        lower_series = s_nonnull.str.lower()
                        if lower_series.nunique() < n_raw and not lower_series.unique().tolist() == ["yes", "no"]:
                            # Exclude columns already flagged as boolean variants
                            if any(c.card_id == f"normalize_booleans_{tbl_name}_{col_name}" for c in review_cards):
                                continue
                            penalties += 0.07
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"normalize_casing_{tbl_name}_{col_name}",
                                    category="DATA_QUALITY",
                                    title=f"Mixed-Case Category Duplicates in [{tbl_name}.{col_name}]",
                                    description=(
                                        f"Found {n_raw} distinct casing/whitespace labels collapsing to "
                                        f"{lower_series.nunique()} canonical values."
                                    ),
                                    confidence=0.72,
                                    default_choice="normalize_casing",
                                    options=[
                                        {"id": "normalize_casing", "label": "Merge Mixed-Case Categories (Recommended)", "description": "Unifies case variants (e.g. 'machinery parts' -> 'Machinery Parts')."},
                                        {"id": "keep_raw", "label": "Keep Raw Labels", "description": "Keeps exact string casing."},
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="normalize_casing",
                                    repair_params={"column": col_name},
                                )
                            )

                # Check 0.6: Sentinel Null Placeholders ('None', '--', 'N/A', 'null')
                _sentinels = {"none", "--", "n/a", "na", "null", "-", "nil", "nan"}
                sentinel_cols: List[str] = []
                sentinel_rows = 0
                for col_name in df.columns:
                    if pd.api.types.is_object_dtype(df[col_name]) or pd.api.types.is_string_dtype(df[col_name]):
                        s_low = df[col_name].dropna().astype(str).str.strip().str.lower()
                        cnt = int(s_low.isin(_sentinels).sum())
                        if cnt > 0:
                            sentinel_cols.append(col_name)
                            sentinel_rows += cnt
                if sentinel_cols:
                    penalties += 0.07
                    review_cards.append(
                        ReviewCard(
                            card_id=f"clean_sentinels_{tbl_name}",
                            category="DATA_QUALITY",
                            title=f"Stringified Null Placeholders in [{tbl_name}]",
                            description=(
                                f"Found {sentinel_rows} placeholder string cell(s) ('None', '--', 'N/A') across "
                                f"{', '.join(sentinel_cols[:4])}."
                            ),
                            confidence=0.74,
                            default_choice="clean_sentinels",
                            options=[
                                {"id": "clean_sentinels", "label": "Convert Placeholders to NULL (Recommended)", "description": "Replaces 'None', '--', 'N/A' with true missing nulls."},
                                {"id": "keep_raw", "label": "Keep Literal Text", "description": "Retains placeholder strings in charts and segments."},
                            ],
                            target_table=tbl_name,
                            flagged_row_ids=[],
                            repair_action="clean_sentinels",
                            repair_params={"columns": sentinel_cols},
                        )
                    )

                # Check 0.7: Excess Duplicate Entity IDs / Portal Double-Submissions
                id_col_dup = next(
                    (
                        c for c, p in tbl_profiles.items()
                        if c in df.columns
                        and (p.role == ColumnRole.PRIMARY_KEY or (p.is_identifier and p.uniqueness_ratio >= 0.85))
                    ),
                    None,
                )
                if id_col_dup and len(df) > df[id_col_dup].dropna().nunique():
                    dup_mask = df[id_col_dup].notna() & df[id_col_dup].duplicated(keep="first")
                    dup_count = int(dup_mask.sum())
                    if dup_count > 0:
                        penalties += 0.10
                        dup_ids = [str(v) for v in df.loc[dup_mask, id_col_dup].head(8)]
                        rev_exposure = float(pd.to_numeric(df.loc[dup_mask, rev_col], errors="coerce").fillna(0).sum()) if rev_col else 0.0
                        exp_txt = f" (${rev_exposure:,.0f} revenue exposure)" if rev_exposure > 0 else ""
                        review_cards.append(
                            ReviewCard(
                                card_id=f"deduplicate_ids_{tbl_name}_{id_col_dup}",
                                category="DATA_QUALITY",
                                title=f"Duplicate Records ({dup_count} rows) in [{tbl_name}.{id_col_dup}]",
                                description=(
                                    f"{len(df):,} rows vs {df[id_col_dup].dropna().nunique():,} unique '{id_col_dup}' values"
                                    f"{exp_txt}. Sample IDs: {', '.join(dup_ids[:5])}."
                                ),
                                confidence=0.64,
                                default_choice="deduplicate_keep_first",
                                options=[
                                    {"id": "deduplicate_keep_first", "label": f"Remove {dup_count} Duplicate Row(s) (Keep First)", "description": "Eliminates repeated ID submissions before totals."},
                                    {"id": "keep_raw", "label": "Keep All Rows", "description": "Treats duplicate IDs as separate line items."},
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=dup_ids,
                                repair_action="deduplicate_keep_first",
                                repair_params={"column": id_col_dup},
                            )
                        )

                # Check 0.8: Corrupt / Future Dates Beyond Today
                now_cutoff = pd.Timestamp.utcnow().tz_localize(None) + pd.Timedelta(days=1)
                for dcol, prof in tbl_profiles.items():
                    if dcol not in df.columns or prof.role != ColumnRole.TIMESTAMP:
                        continue
                    parsed_dt = pd.to_datetime(df[dcol], errors="coerce")
                    future_mask = parsed_dt.notna() & (parsed_dt > now_cutoff)
                    fut_count = int(future_mask.sum())
                    if fut_count > 0:
                        penalties += 0.10
                        max_fut = parsed_dt[future_mask].max().strftime("%Y-%m-%d")
                        review_cards.append(
                            ReviewCard(
                                card_id=f"quarantine_future_dates_{tbl_name}_{dcol}",
                                category="TEMPORAL_GRAIN",
                                title=f"Future / Out-of-Range Dates in [{tbl_name}.{dcol}]",
                                description=(
                                    f"Found {fut_count} record(s) dated beyond today (up to {max_fut}), which corrupts historical velocity and forecasts."
                                ),
                                confidence=0.62,
                                default_choice="quarantine_future_dates",
                                options=[
                                    {"id": "quarantine_future_dates", "label": f"Quarantine {fut_count} Future-Dated Row(s) (Recommended)", "description": "Removes out-of-range future dates from historical metrics and forecasts."},
                                    {"id": "keep_raw", "label": "Keep Future Dates", "description": "Includes future records in timelines."},
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=[],
                                repair_action="quarantine_future_dates",
                                repair_params={"column": dcol, "row_indices": [int(i) for i in df[future_mask].index]},
                            )
                        )

                # Check 0.9: Temporal Order Sanity (ship_date / delivery_date / end_date < order_date / start_date)
                dt_cols = [c for c, p in tbl_profiles.items() if c in df.columns and p.role == ColumnRole.TIMESTAMP]
                start_col = next(
                    (c for c in dt_cols if any(k in c.lower() for k in ("order", "start", "created", "booked", "signup"))),
                    None,
                )
                end_col = next(
                    (c for c in dt_cols if c != start_col and any(k in c.lower() for k in ("ship", "deliver", "close", "end", "fulfill"))),
                    None,
                )
                if start_col and end_col:
                    try:
                        s_dt = pd.to_datetime(df[start_col], errors="coerce")
                        e_dt = pd.to_datetime(df[end_col], errors="coerce")
                        bad_temporal = s_dt.notna() & e_dt.notna() & (e_dt < s_dt)
                        bad_cnt = int(bad_temporal.sum())
                        if bad_cnt > 0:
                            penalties += 0.10
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"temporal_logic_{tbl_name}_{start_col}_{end_col}",
                                    category="TEMPORAL_GRAIN",
                                    title=f"Inverted Date Sequence ({end_col} < {start_col}) in [{tbl_name}]",
                                    description=(
                                        f"Found {bad_cnt} row(s) where '{end_col}' occurs before '{start_col}'."
                                    ),
                                    confidence=0.60,
                                    default_choice="quarantine_temporal_logic",
                                    options=[
                                        {
                                            "id": "quarantine_temporal_logic",
                                            "label": f"Remove {bad_cnt} Invalid Sequence Row(s) (Recommended)",
                                            "description": f"Drops records where {end_col} precedes {start_col}.",
                                        },
                                        {
                                            "id": "null_invalid_end_dates",
                                            "label": f"Clear Invalid '{end_col}' Dates Only",
                                            "description": f"Preserves rows while setting impossible '{end_col}' timestamps to NULL.",
                                        },
                                        {
                                            "id": "keep_raw",
                                            "label": "Keep Raw Dates",
                                            "description": "Retains original timestamps untouched.",
                                        },
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="quarantine_temporal_logic",
                                    repair_params={
                                        "start_col": start_col,
                                        "end_col": end_col,
                                        "row_indices": [int(i) for i in df[bad_temporal].index],
                                    },
                                )
                            )
                    except Exception:
                        pass

                # Check 0.10: Strict Non-Negative Physical Bounds & Discount/Rate Bounds
                _strict_nonneg_re = re.compile(
                    r"(?:^|_)(qty|quantity|units|units_sold|unit_price|shipping_cost|freight|distance|miles|km|weight|headcount|seats)(?:$|_)",
                    re.I,
                )
                _nonneg_exclude_re = re.compile(r"(refund|return|profit|margin|delta|diff|adj|balance|net_change|loss|pnl)", re.I)
                for col_name, prof in tbl_profiles.items():
                    if col_name not in df.columns or prof.role not in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC):
                        continue
                    c_str = str(col_name)
                    if _nonneg_exclude_re.search(c_str):
                        continue
                    nums = pd.to_numeric(df[col_name], errors="coerce")
                    if _strict_nonneg_re.search(c_str):
                        neg_mask = nums.notna() & (nums < 0)
                        neg_cnt = int(neg_mask.sum())
                        if neg_cnt > 0:
                            penalties += 0.10
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"range_violation_{tbl_name}_{col_name}",
                                    category="DATA_QUALITY",
                                    title=f"Negative Physical Values in [{tbl_name}.{col_name}]",
                                    description=f"Found {neg_cnt} strictly negative value(s) in physical metric '{col_name}'.",
                                    confidence=0.62,
                                    default_choice="reconcile_range_violations",
                                    options=[
                                        {
                                            "id": "reconcile_range_violations",
                                            "label": f"Convert {neg_cnt} Sign Error(s) to Absolute Value (Recommended)",
                                            "description": f"Fixes accidental '-' sign typos on '{col_name}'.",
                                        },
                                        {
                                            "id": "drop_rows",
                                            "label": f"Exclude {neg_cnt} Invalid Row(s)",
                                            "description": "Removes rows with negative physical values.",
                                        },
                                        {
                                            "id": "keep_raw",
                                            "label": "Keep Raw Values",
                                            "description": "Leaves negative numbers untouched.",
                                        },
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="reconcile_range_violations",
                                    repair_params={
                                        "column": col_name,
                                        "mode": "abs",
                                        "row_indices": [int(i) for i in df[neg_mask].index],
                                    },
                                )
                            )
                    elif re.search(r"(?:^|_)discount(?:_pct|_rate)?$", c_str, re.I):
                        # Only trigger if clearly impossible (>100% or <0%)
                        bad_disc = nums.notna() & ((nums < 0) | (nums > 100))
                        bd_cnt = int(bad_disc.sum())
                        if bd_cnt > 0:
                            penalties += 0.09
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"range_violation_{tbl_name}_{col_name}",
                                    category="DATA_QUALITY",
                                    title=f"Out-of-Bounds Discount Rate in [{tbl_name}.{col_name}]",
                                    description=f"Found {bd_cnt} row(s) with '{col_name}' outside [0, 100].",
                                    confidence=0.65,
                                    default_choice="reconcile_range_violations",
                                    options=[
                                        {
                                            "id": "reconcile_range_violations",
                                            "label": f"Clamp Out-of-Bounds Values to [0, 100] (Recommended)",
                                            "description": "Constrains invalid discount rates cleanly.",
                                        },
                                        {
                                            "id": "keep_raw",
                                            "label": "Keep Raw Values",
                                            "description": "Retains out-of-range discounts.",
                                        },
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="reconcile_range_violations",
                                    repair_params={
                                        "column": col_name,
                                        "mode": "clamp_0_100",
                                        "row_indices": [int(i) for i in df[bad_disc].index],
                                    },
                                )
                            )

                # Check 0.11: Extreme Scale / Decimal-Shift Outlier Typos (e.g. $125,000 on a $125 unit rate)
                for col_name, prof in tbl_profiles.items():
                    if col_name not in df.columns or prof.role != ColumnRole.INTENSIVE_METRIC:
                        continue
                    if not re.search(r"(unit_price|price|rate|freight|shipping_cost|cost_per)", str(col_name), re.I):
                        continue
                    nums = pd.to_numeric(df[col_name], errors="coerce").dropna()
                    if len(nums) < 12:
                        continue
                    med = float(nums.median())
                    if med <= 0:
                        continue
                    mad = float((nums - med).abs().median())
                    scale = max(mad * 1.4826, med * 0.25)
                    outlier_mask = (nums > med * 25.0) & (((nums - med) / scale) > 12.0)
                    out_cnt = int(outlier_mask.sum())
                    if 1 <= out_cnt <= max(3, int(len(nums) * 0.02)):
                        penalties += 0.08
                        max_v = float(nums[outlier_mask].max())
                        review_cards.append(
                            ReviewCard(
                                card_id=f"scale_shift_outlier_{tbl_name}_{col_name}",
                                category="DATA_QUALITY",
                                title=f"Decimal-Shift Outlier(s) in [{tbl_name}.{col_name}]",
                                description=(
                                    f"Found {out_cnt} extreme rate spike(s) (up to {max_v:,.2f}, >25x median {med:,.2f})."
                                ),
                                confidence=0.66,
                                default_choice="quarantine_scale_outliers",
                                options=[
                                    {
                                        "id": "quarantine_scale_outliers",
                                        "label": f"Replace {out_cnt} Typo Spike(s) with Median ({med:,.2f})",
                                        "description": f"Neutralizes extreme >25x decimal-shift errors using median {med:,.2f}.",
                                    },
                                    {
                                        "id": "keep_raw",
                                        "label": "Keep Raw Values",
                                        "description": "Includes extreme spikes in averages.",
                                    },
                                ],
                                target_table=tbl_name,
                                flagged_row_ids=[],
                                repair_action="quarantine_scale_outliers",
                                repair_params={
                                    "column": col_name,
                                    "median_val": round(med, 4),
                                    "row_indices": [int(i) for i in nums[outlier_mask].index],
                                },
                            )
                        )

                # Check 0.12: Composite Near-Duplicates (same Date + Dimension + Revenue across non-identical IDs)
                if len(df) >= 20 and rev_col and rev_col in df.columns:
                    dt_first = next((c for c, p in tbl_profiles.items() if c in df.columns and p.role == ColumnRole.TIMESTAMP), None)
                    dim_first = next(
                        (
                            c for c, p in tbl_profiles.items()
                            if c in df.columns and p.role == ColumnRole.DIMENSION
                            and 2 <= p.summary_stats.get("n_unique", 0) <= 40
                            and not any(ft in c.lower() for ft in ("note", "comment", "description"))
                        ),
                        None,
                    )
                    if dt_first and dim_first:
                        sub_cols = [dt_first, dim_first, rev_col]
                        if id_col_dup and id_col_dup in df.columns:
                            # Only flag composite near-dups NOT already covered by identical primary keys
                            dedup_pk = df.drop_duplicates(subset=[id_col_dup], keep="first")
                        else:
                            dedup_pk = df
                        near_mask = dedup_pk.dropna(subset=sub_cols).duplicated(subset=sub_cols, keep="first")
                        near_cnt = int(near_mask.sum())
                        if 2 <= near_cnt <= max(5, int(len(dedup_pk) * 0.08)) and dedup_pk[rev_col].nunique() > 10:
                            penalties += 0.07
                            review_cards.append(
                                ReviewCard(
                                    card_id=f"near_duplicate_rows_{tbl_name}",
                                    category="DATA_QUALITY",
                                    title=f"Probable Double-Submissions ({near_cnt} rows) in [{tbl_name}]",
                                    description=(
                                        f"Found {near_cnt} repeated combination(s) matching exact ({dt_first}, {dim_first}, {rev_col}) with differing IDs."
                                    ),
                                    confidence=0.68,
                                    default_choice="quarantine_near_dups",
                                    options=[
                                        {
                                            "id": "quarantine_near_dups",
                                            "label": f"Remove {near_cnt} Duplicate Submission(s) (Recommended)",
                                            "description": f"Deduplicates identical ({dt_first}, {dim_first}, {rev_col}) rows keeping first.",
                                        },
                                        {
                                            "id": "keep_raw",
                                            "label": "Keep All Records",
                                            "description": "Treats matching transactions as distinct valid entries.",
                                        },
                                    ],
                                    target_table=tbl_name,
                                    flagged_row_ids=[],
                                    repair_action="quarantine_near_dups",
                                    repair_params={"subset_cols": sub_cols},
                                )
                            )

        # Dimension 1: Join Safety & Ambiguity
        for edge in joins:
            if not edge.is_safe:
                penalties += 0.20
                review_cards.append(
                    ReviewCard(
                        card_id=f"join_fanout_{edge.from_table}_{edge.to_table}",
                        category="JOIN_AMBIGUITY",
                        title=f"Potential Row Explosion: {edge.from_table} <-> {edge.to_table}",
                        description=(
                            f"Joining '{edge.from_col}' to '{edge.to_col}' has a fan-out risk of {edge.fan_out_risk:.1f}x "
                            f"(Cardinality: {edge.cardinality}). Unchecked merges may artificially inflate sums."
                        ),
                        confidence=edge.match_rate,
                        default_choice="pre_aggregate_join",
                        options=[
                            {
                                "id": "pre_aggregate_join",
                                "label": "Aggregate Right Table Before Merge (Recommended)",
                                "description": "Deduplicates keys by aggregating numeric columns before joining.",
                            },
                            {
                                "id": "allow_raw_join",
                                "label": "Allow Raw Left Join",
                                "description": "Proceeds with standard join despite row multiplication risk.",
                            },
                            {
                                "id": "ignore_join",
                                "label": "Disconnect Tables",
                                "description": "Treat tables as completely independent analyses.",
                            },
                        ],
                        target_table=edge.to_table,
                        flagged_row_ids=[],
                        repair_action="pre_aggregate_join",
                        repair_params={
                            "from_table": edge.from_table,
                            "from_col": edge.from_col,
                            "to_table": edge.to_table,
                            "to_col": edge.to_col,
                        },
                    )
                )
            elif edge.match_rate < 0.70:
                penalties += 0.10
                review_cards.append(
                    ReviewCard(
                        card_id=f"join_low_match_{edge.from_table}_{edge.to_table}",
                        category="JOIN_AMBIGUITY",
                        title=f"Low Key Overlap ({edge.match_rate:.0%}): {edge.from_table}.{edge.from_col}",
                        description=f"Only {edge.match_rate:.0%} of keys in '{edge.from_col}' match '{edge.to_col}'.",
                        confidence=edge.match_rate,
                        default_choice="proceed_with_warning",
                        options=[
                            {"id": "proceed_with_warning", "label": "Proceed with Left Join", "description": "Keep all left rows; unmapped rows will be null."},
                            {"id": "inner_join", "label": "Inner Join (Matched Only)", "description": "Discard unmatched records."},
                        ],
                        target_table=edge.from_table,
                        flagged_row_ids=[],
                        repair_action="inner_join",
                        repair_params={
                            "from_table": edge.from_table,
                            "from_col": edge.from_col,
                            "to_table": edge.to_table,
                            "to_col": edge.to_col,
                        },
                    )
                )

        # Dimension 2: KPI & North Star Ambiguity
        north_stars = [k for k in kpis if k.role == "NORTH_STAR"]
        if not north_stars:
            penalties += 0.25
            top_kpi_names = [k.name for k in kpis[:4]]
            review_cards.append(
                ReviewCard(
                    card_id="kpi_no_north_star",
                    category="METRIC_SELECTION",
                    title="No Clear Primary North Star Metric Found",
                    description="The dataset does not contain an obvious top-line revenue or volume metric. Select the primary KPI to anchor the executive dashboard.",
                    confidence=0.60,
                    default_choice=top_kpi_names[0] if top_kpi_names else "none",
                    options=[{"id": name, "label": name.replace("_", " ").title(), "description": f"Use '{name}' as headline"} for name in top_kpi_names],
                    repair_action="select_north_star",
                )
            )

        # Dimension 3: High Null Ratios in Metrics
        for tbl, col_dict in profiles.items():
            for c_name, prof in col_dict.items():
                if prof.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC) and prof.null_ratio > 0.35:
                    penalties += 0.05
                    review_cards.append(
                        ReviewCard(
                            card_id=f"null_spike_{tbl}_{c_name}",
                            category="DATA_QUALITY",
                            title=f"High Missingness ({prof.null_ratio:.0%}) in '{c_name}'",
                            description=f"Tab '{tbl}', column '{c_name}' has {prof.null_ratio:.0%} null or empty cells.",
                            confidence=1.0 - prof.null_ratio,
                            default_choice="impute_zero",
                            options=[
                                {"id": "impute_zero", "label": "Treat Missing as Zero", "description": "Common for missing sales or ad spend."},
                                {"id": "drop_nulls", "label": "Drop Incomplete Rows", "description": "Analyze only fully populated records."},
                            ],
                            target_table=tbl,
                            flagged_row_ids=[],
                            repair_action="impute_zero",
                            repair_params={"column": c_name},
                        )
                    )

        # Dimension 4: Domain Confidence
        if domain_confidence < 0.65:
            penalties += 0.10

        composite_confidence = max(0.20, min(1.0, 1.0 - penalties))
        if review_cards:
            composite_confidence = min(composite_confidence, 0.84)
        return round(composite_confidence, 3), review_cards
