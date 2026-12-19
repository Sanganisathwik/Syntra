"""
Automated Exploratory Data Analysis (EDA) & Data Dictionary Engine for SYNTRA.
Infers dataset grain, generates structured column dictionaries, computes univariate
distributions, IQR outliers, categorical concentration, and significant correlations.
"""

from typing import Dict, List, Any, Optional
import numpy as np
import pandas as pd
from core.type_fingerprinter import ColumnProfile, ColumnRole


class EDAEngine:
    """Produces deterministic EDA summaries, grain diagnostics, and data dictionaries."""

    @classmethod
    def infer_table_grain(
        cls,
        table_name: str,
        df: pd.DataFrame,
        profiles: Dict[str, ColumnProfile],
    ) -> Dict[str, Any]:
        row_count = len(df)
        pk_cols = [
            col for col, prof in profiles.items()
            if prof.role == ColumnRole.PRIMARY_KEY and col in df.columns
        ]
        date_cols = [
            col for col, prof in profiles.items()
            if prof.role == ColumnRole.TIMESTAMP and col in df.columns
        ]

        if pk_cols:
            pk = pk_cols[0]
            unique_pks = int(df[pk].dropna().nunique())
            if unique_pks == row_count and row_count > 0:
                description = f"1 row per unique {pk} ({row_count:,} records)"
            else:
                description = f"Transactional records keyed by {pk} ({unique_pks:,} unique across {row_count:,} rows)"
            entity_key = pk
        elif date_cols:
            dc = date_cols[0]
            unique_dates = int(df[dc].dropna().nunique())
            entity_key = dc
            description = f"{row_count:,} time-indexed observations across {unique_dates:,} distinct {dc} values"
        else:
            entity_key = None
            description = f"{row_count:,} unkeyed observational rows across {len(df.columns)} columns"

        return {
            "table_name": table_name,
            "row_count": row_count,
            "column_count": len(df.columns),
            "entity_key": entity_key,
            "grain_description": description,
            "duplicate_rows": int(df.duplicated().sum()) if row_count > 0 else 0,
        }

    @classmethod
    def build_data_dictionary(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> List[Dict[str, Any]]:
        dictionary: List[Dict[str, Any]] = []
        for tbl_name, df in tables.items():
            tbl_prof = profiles.get(tbl_name, {})
            for col in df.columns:
                prof = tbl_prof.get(col)
                if not prof:
                    continue
                clean_s = df[col].dropna()
                sample_values = [str(v) for v in clean_s.head(3).tolist()]
                dictionary.append({
                    "table_name": tbl_name,
                    "column_name": str(col),
                    "role": prof.role.value,
                    "dtype": prof.dtype,
                    "null_pct": round(float(prof.null_ratio) * 100.0, 2),
                    "uniqueness_pct": round(float(prof.uniqueness_ratio) * 100.0, 2),
                    "allowed_aggregations": prof.allowed_aggregations,
                    "sample_values": sample_values,
                })
        return dictionary

    @classmethod
    def analyze(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> Dict[str, Any]:
        """Runs automated EDA across all working tables."""
        table_grains: List[Dict[str, Any]] = []
        numeric_distributions: List[Dict[str, Any]] = []
        categorical_profiles: List[Dict[str, Any]] = []
        correlations: List[Dict[str, Any]] = []
        observations: List[str] = []

        for tbl_name, df in tables.items():
            if df.empty:
                continue
            tbl_prof = profiles.get(tbl_name, {})
            grain = cls.infer_table_grain(tbl_name, df, tbl_prof)
            table_grains.append(grain)
            if grain["duplicate_rows"] > 0:
                observations.append(
                    f"[{tbl_name}] contains {grain['duplicate_rows']} exact duplicate row(s)."
                )

            # 1. Numeric Distributions & IQR Outliers
            num_cols_for_corr: List[str] = []
            for col, prof in tbl_prof.items():
                if prof.role not in (
                    ColumnRole.ADDITIVE_METRIC,
                    ColumnRole.INTENSIVE_METRIC,
                    ColumnRole.STOCK_METRIC,
                ) or col not in df.columns:
                    continue
                s = pd.to_numeric(df[col], errors="coerce").dropna()
                if s.empty:
                    continue
                q25 = float(s.quantile(0.25))
                median = float(s.median())
                q75 = float(s.quantile(0.75))
                iqr = q75 - q25
                lower_fence = q25 - 1.5 * iqr
                upper_fence = q75 + 1.5 * iqr
                outlier_count = int(((s < lower_fence) | (s > upper_fence)).sum()) if iqr > 0 else 0
                skew = float(s.skew()) if len(s) >= 3 and s.std() > 0 else 0.0

                numeric_distributions.append({
                    "table_name": tbl_name,
                    "column_name": col,
                    "role": prof.role.value,
                    "count": int(len(s)),
                    "null_count": int(df[col].isna().sum()),
                    "min": round(float(s.min()), 4),
                    "q25": round(q25, 4),
                    "median": round(median, 4),
                    "mean": round(float(s.mean()), 4),
                    "q75": round(q75, 4),
                    "max": round(float(s.max()), 4),
                    "std": round(float(s.std()), 4) if len(s) > 1 else 0.0,
                    "skewness": round(skew, 3),
                    "iqr_outliers": outlier_count,
                })
                if not prof.summary_stats.get("is_binary_rate") and s.std() > 1e-9:
                    num_cols_for_corr.append(col)

                if outlier_count > 0 and outlier_count / len(s) >= 0.02:
                    observations.append(
                        f"[{tbl_name}.{col}] has {outlier_count} IQR outlier(s) ({outlier_count / len(s) * 100:.1f}% of rows) with skewness {skew:+.2f}."
                    )

            # 2. Categorical Concentration
            for col, prof in tbl_prof.items():
                if prof.role != ColumnRole.DIMENSION or col not in df.columns:
                    continue
                vc = df[col].dropna().astype(str).value_counts()
                if vc.empty:
                    continue
                total_non_null = int(vc.sum())
                top_val = str(vc.index[0])
                top_share = float(vc.iloc[0]) / max(1, total_non_null)
                categorical_profiles.append({
                    "table_name": tbl_name,
                    "column_name": col,
                    "unique_count": int(len(vc)),
                    "top_category": top_val,
                    "top_share_pct": round(top_share * 100.0, 1),
                    "top_values": [
                        {"value": str(idx), "count": int(cnt), "share_pct": round(cnt / total_non_null * 100.0, 1)}
                        for idx, cnt in vc.head(5).items()
                    ],
                })
                if len(vc) >= 2 and top_share >= 0.60:
                    observations.append(
                        f"[{tbl_name}.{col}] is heavily concentrated in '{top_val}' ({top_share * 100:.1f}% of rows)."
                    )

            # 3. Pairwise Correlations (|r| >= 0.35)
            if len(num_cols_for_corr) >= 2 and len(df) >= 5:
                corr_df = df[num_cols_for_corr].apply(pd.to_numeric, errors="coerce").corr()
                seen_pairs = set()
                for i, c1 in enumerate(num_cols_for_corr):
                    for c2 in num_cols_for_corr[i + 1:]:
                        pair_key = tuple(sorted((c1, c2)))
                        if pair_key in seen_pairs:
                            continue
                        seen_pairs.add(pair_key)
                        r_val = corr_df.loc[c1, c2]
                        if pd.notna(r_val) and abs(float(r_val)) >= 0.35:
                            r_float = round(float(r_val), 3)
                            strength = "strong" if abs(r_float) >= 0.70 else "moderate"
                            direction = "positive" if r_float > 0 else "negative"
                            correlations.append({
                                "table_name": tbl_name,
                                "col_x": c1,
                                "col_y": c2,
                                "pearson_r": r_float,
                                "strength": strength,
                                "direction": direction,
                            })
                            if abs(r_float) >= 0.70:
                                observations.append(
                                    f"[{tbl_name}] exhibits a {strength} {direction} linear association between {c1} and {c2} (r={r_float:+.2f})."
                                )

        correlations.sort(key=lambda x: abs(x["pearson_r"]), reverse=True)
        data_dictionary = cls.build_data_dictionary(tables, profiles)

        return {
            "table_grains": table_grains,
            "data_dictionary": data_dictionary,
            "numeric_distributions": numeric_distributions[:24],
            "categorical_profiles": categorical_profiles[:16],
            "correlations": correlations[:12],
            "observations": observations[:12],
        }
