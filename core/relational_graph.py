"""
Relational Graph Engine & Cardinality Invariant Verifier.
Discovers cross-tab relational join keys and prevents Cartesian fan-out bugs:
- Match rate scoring
- Invariant / Mass Conservation verification (ensures join does not duplicate financial metrics)
- Generates safe, deduplicated merge execution plans
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Any, Tuple, Optional
from core.type_fingerprinter import ColumnProfile, ColumnRole


class JoinEdge:
    def __init__(
        self,
        from_table: str,
        from_col: str,
        to_table: str,
        to_col: str,
        match_rate: float,
        cardinality: str,  # "ONE_TO_ONE", "ONE_TO_MANY", "MANY_TO_MANY"
        is_safe: bool,
        fan_out_risk: float,  # Ratio of row explosion
        join_type: str = "left",
    ):
        self.from_table = from_table
        self.from_col = from_col
        self.to_table = to_table
        self.to_col = to_col
        self.match_rate = match_rate
        self.cardinality = cardinality
        self.is_safe = is_safe
        self.fan_out_risk = fan_out_risk
        self.join_type = join_type

    def to_dict(self) -> Dict[str, Any]:
        return {
            "from_table": self.from_table,
            "from_col": self.from_col,
            "to_table": self.to_table,
            "to_col": self.to_col,
            "match_rate": round(self.match_rate, 4),
            "cardinality": self.cardinality,
            "is_safe": self.is_safe,
            "fan_out_risk": round(self.fan_out_risk, 2),
            "join_type": self.join_type,
        }


class RelationalGraph:
    @staticmethod
    def is_deprecated_or_doc_table(tbl_name: str, df: Optional[pd.DataFrame]) -> bool:
        """
        Identifies documentation sheets (README_Dump, notes) or purely deprecated side tables
        so they are not joined onto active fact tables. Keeps hybrid FX tables that still carry
        active reference columns (e.g. Units_Per_USD_Dec2026 alongside Status=DEPRECATED).
        """
        low_name = str(tbl_name or "").lower()
        if any(k in low_name for k in ("readme", "data_dictionary", "notes_dump")):
            return True
        if df is None or df.empty:
            return True
        has_deprecated_status = False
        for col in df.columns:
            if str(col).strip().lower() in ("status", "record_status", "fx_status"):
                vals = {str(v).strip().upper() for v in df[col].dropna().tolist() if str(v).strip()}
                if vals and vals.issubset({"DEPRECATED", "ARCHIVED", "OBSOLETE", "INACTIVE"}):
                    has_deprecated_status = True
        if has_deprecated_status and len(df.columns) <= 4:
            return True
        return False

    @classmethod
    def discover_joins(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]]
    ) -> List[JoinEdge]:
        edges = []
        table_names = [
            t for t in tables.keys()
            if not cls.is_deprecated_or_doc_table(t, tables.get(t))
        ]

        for i in range(len(table_names)):
            for j in range(i + 1, len(table_names)):
                t1 = table_names[i]
                t2 = table_names[j]
                df1 = tables[t1]
                df2 = tables[t2]
                prof1 = profiles.get(t1, {})
                prof2 = profiles.get(t2, {})

                best_edge = cls._evaluate_table_pair(t1, df1, prof1, t2, df2, prof2)
                if best_edge:
                    edges.append(best_edge)

        return edges

    @classmethod
    def _evaluate_table_pair(
        cls,
        t1: str,
        df1: pd.DataFrame,
        prof1: Dict[str, ColumnProfile],
        t2: str,
        df2: pd.DataFrame,
        prof2: Dict[str, ColumnProfile],
    ) -> Optional[JoinEdge]:
        best_edge = None
        highest_score = 0.0

        for c1 in df1.columns:
            p1 = prof1.get(c1)
            # Only consider identifiers or date/category keys
            if p1 and p1.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC, ColumnRole.TEXT_NOTE):
                continue

            s1 = df1[c1].dropna().astype(str).str.strip().str.lower()
            if s1.empty or s1.nunique() < 2:
                continue
            set1 = set(s1.unique())

            for c2 in df2.columns:
                p2 = prof2.get(c2)
                if p2 and p2.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC, ColumnRole.TEXT_NOTE):
                    continue

                # Check name similarity heuristic
                name_bonus = 0.0
                clean_c1 = c1.lower().replace("_", "")
                clean_c2 = c2.lower().replace("_", "")
                if clean_c1 == clean_c2:
                    name_bonus = 0.30
                elif clean_c1 in clean_c2 or clean_c2 in clean_c1:
                    name_bonus = 0.15

                s2 = df2[c2].dropna().astype(str).str.strip().str.lower()
                if s2.empty or s2.nunique() < 2:
                    continue
                set2 = set(s2.unique())

                # Calculate Jaccard / Overlap match rate
                intersection = len(set1.intersection(set2))
                if intersection == 0:
                    continue

                u1 = len(set1) / len(s1) if len(s1) > 0 else 0.0
                u2 = len(set2) / len(s2) if len(s2) > 0 else 0.0

                # Two large fact tables sharing only low-cardinality dimensions (e.g. Market, Currency)
                # are shared slice attributes, NOT relational join keys — avoid 100x+ bogus fan-out alerts.
                both_low_card_fact_attrs = (
                    len(s1) >= 25
                    and len(s2) >= 25
                    and u1 < 0.15
                    and u2 < 0.15
                    and max(len(set1), len(set2)) <= 15
                )
                if both_low_card_fact_attrs:
                    continue

                overlap_1 = intersection / len(set1)
                overlap_2 = intersection / len(set2)
                match_rate = max(overlap_1, overlap_2)

                key_bonus = 0.0
                if (p1 and p1.role in (ColumnRole.PRIMARY_KEY, ColumnRole.FOREIGN_KEY)) or (
                    p2 and p2.role in (ColumnRole.PRIMARY_KEY, ColumnRole.FOREIGN_KEY)
                ) or u1 >= 0.90 or u2 >= 0.90:
                    key_bonus = 0.25

                composite_score = match_rate + name_bonus + key_bonus
                if composite_score > highest_score and match_rate >= 0.30:
                    highest_score = composite_score

                    # Assess Cardinality & Fan-out Risk
                    # Orient N:1 joins with the many/fact table on left and unique/dim table on right
                    from_t, from_c, to_t, to_c = t1, c1, t2, c2
                    if u1 > 0.95 and u2 > 0.95:
                        cardinality = "ONE_TO_ONE"
                        fan_out = 1.0
                        is_safe = True
                    elif u2 > 0.95:
                        # Many t1 -> Unique t2 (safe N:1 left join)
                        cardinality = "MANY_TO_ONE"
                        fan_out = 1.0
                        is_safe = True
                    elif u1 > 0.95:
                        # Many t2 -> Unique t1 (orient t2 as left, t1 as right for safe N:1 left join)
                        from_t, from_c, to_t, to_c = t2, c2, t1, c1
                        cardinality = "MANY_TO_ONE"
                        fan_out = 1.0
                        is_safe = True
                    else:
                        cardinality = "MANY_TO_MANY"
                        fan_out = (len(s1) / len(set1)) * (len(s2) / len(set2))
                        is_safe = False

                    best_edge = JoinEdge(
                        from_table=from_t,
                        from_col=from_c,
                        to_table=to_t,
                        to_col=to_c,
                        match_rate=match_rate,
                        cardinality=cardinality,
                        is_safe=is_safe,
                        fan_out_risk=fan_out,
                    )

        return best_edge

    @classmethod
    def execute_safe_join(
        cls,
        df_left: pd.DataFrame,
        df_right: pd.DataFrame,
        left_on: str,
        right_on: str,
        invariant_metrics: Optional[List[str]] = None,
    ) -> Tuple[pd.DataFrame, bool, str]:
        """
        Executes merge with pre-flight and post-flight conservation invariant verification.
        Returns: (merged_df, passed_invariant, report_message)
        """
        invariant_metrics = invariant_metrics or []
        pre_totals = {}
        for metric in invariant_metrics:
            if metric in df_left.columns and pd.api.types.is_numeric_dtype(df_left[metric]):
                pre_totals[metric] = df_left[metric].sum()

        # Merge
        merged = pd.merge(df_left, df_right, left_on=left_on, right_on=right_on, how="left", suffixes=("", "_joined"))

        # Verify Mass Conservation
        passed = True
        warnings = []
        for metric, pre_sum in pre_totals.items():
            post_sum = merged[metric].sum()
            if not np.isclose(pre_sum, post_sum, rtol=1e-4):
                passed = False
                fan_ratio = post_sum / pre_sum if pre_sum != 0 else float("inf")
                warnings.append(
                    f"Invariant Violated: Metric '{metric}' inflated by factor {fan_ratio:.2f}x "
                    f"(Pre-join: {pre_sum:,.2f}, Post-join: {post_sum:,.2f})."
                )

        if not passed:
            msg = " ; ".join(warnings)
            return merged, False, msg

        return merged, True, "Join completed safely: All financial mass conservation invariants preserved."

    @classmethod
    def align_tables_by_date(
        cls,
        df_left: pd.DataFrame,
        left_date_col: str,
        left_metric_col: str,
        df_right: pd.DataFrame,
        right_date_col: str,
        right_metric_col: str,
        freq: str = "D",
        right_is_identifier: bool = False,
    ) -> pd.DataFrame:
        """
        Aligns two metrics from potentially separate tables onto shared calendar buckets
        before computing cross-table ratios such as Blended CAC.
        """
        l_df = df_left[[left_date_col, left_metric_col]].copy()
        l_df[left_date_col] = pd.to_datetime(l_df[left_date_col], errors="coerce")
        l_df = l_df.dropna(subset=[left_date_col])
        l_agg = l_df.set_index(left_date_col)[left_metric_col].resample(freq).sum()

        r_df = df_right[[right_date_col, right_metric_col]].copy()
        r_df[right_date_col] = pd.to_datetime(r_df[right_date_col], errors="coerce")
        r_df = r_df.dropna(subset=[right_date_col])
        if right_is_identifier or not pd.api.types.is_numeric_dtype(r_df[right_metric_col]):
            r_agg = r_df.set_index(right_date_col)[right_metric_col].resample(freq).nunique()
        else:
            r_agg = r_df.set_index(right_date_col)[right_metric_col].resample(freq).sum()

        aligned = pd.concat(
            [l_agg.rename("numerator"), r_agg.rename("denominator")],
            axis=1,
            join="inner",
        ).dropna()
        return aligned
