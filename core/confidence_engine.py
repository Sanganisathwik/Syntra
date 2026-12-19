"""
Calibrated Uncertainty & Human-in-the-Loop (HITL) Engine.
Monitors risk dimensions and triggers actionable review cards when confidence < 0.85.
Attaches executable repair metadata so Orchestrator can apply fixes programmatically.
"""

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
                u_col = next((c for c in df.columns if ("unit" in c.lower() and "sold" in c.lower()) or c.lower() == "qty"), None)
                p_col = next((c for c in df.columns if "price" in c.lower()), None)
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
                                        f"Calculated expected revenue (Units * Price * [1 - Discount]) diverges from "
                                        f"recorded '{rev_col}' by >40% in {len(bad_rows)} record(s). "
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
                                            "label": "Trust Recorded Revenue",
                                            "description": "Assumes manual adjustment or unrecorded rebates.",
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
        return round(composite_confidence, 3), review_cards
