"""
Statistical & Semantic Column Fingerprinter.
Classifies column roles and enforces metric contracts:
- Extensive/Additive (SUM permitted: Revenue, Quantity, Clicks)
- Intensive/Ratio (SUM prohibited, WEIGHTED_AVG required: CAC, Margin%, Rate)
- Stock/Point-in-Time (LAST/MEDIAN required: Inventory, Balance)
- Primary Key, Foreign Key, Dimension, Timestamp
"""

import re
import numpy as np
import pandas as pd
from typing import Dict, Any, List, Optional
from enum import Enum


class ColumnRole(str, Enum):
    PRIMARY_KEY = "PRIMARY_KEY"
    FOREIGN_KEY = "FOREIGN_KEY"
    TIMESTAMP = "TIMESTAMP"
    DIMENSION = "DIMENSION"
    ADDITIVE_METRIC = "ADDITIVE_METRIC"
    INTENSIVE_METRIC = "INTENSIVE_METRIC"  # Ratio, percentage, unit price
    STOCK_METRIC = "STOCK_METRIC"          # Point in time balance
    TEXT_NOTE = "TEXT_NOTE"


class ColumnProfile:
    def __init__(
        self,
        name: str,
        role: ColumnRole,
        dtype: str,
        uniqueness_ratio: float,
        null_ratio: float,
        summary_stats: Dict[str, Any],
        is_identifier: bool = False,
        allowed_aggregations: Optional[List[str]] = None,
        confidence: float = 0.92,
        confidence_reason: str = "Matched schema & statistical distribution",
    ):
        self.name = name
        self.role = role
        self.dtype = dtype
        self.uniqueness_ratio = uniqueness_ratio
        self.null_ratio = null_ratio
        self.summary_stats = summary_stats
        self.is_identifier = is_identifier
        self.allowed_aggregations = allowed_aggregations or []
        self.confidence = round(max(0.2, min(1.0, float(confidence) * (1.0 - min(0.5, null_ratio * 0.6)))), 2)
        self.confidence_reason = confidence_reason

    @staticmethod
    def _sanitize_stats(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {
                (k if isinstance(k, (str, int, float, bool)) or k is None else str(k)): ColumnProfile._sanitize_stats(v)
                for k, v in obj.items()
            }
        if isinstance(obj, (list, tuple)):
            return [ColumnProfile._sanitize_stats(v) for v in obj]
        if hasattr(obj, "item") and callable(obj.item):
            try:
                return obj.item()
            except Exception:
                return str(obj)
        if not isinstance(obj, (str, int, float, bool)) and obj is not None:
            return str(obj)
        return obj

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role.value,
            "dtype": self.dtype,
            "uniqueness_ratio": round(self.uniqueness_ratio, 4),
            "null_ratio": round(self.null_ratio, 4),
            "summary_stats": self._sanitize_stats(self.summary_stats),
            "is_identifier": self.is_identifier,
            "allowed_aggregations": self.allowed_aggregations,
            "confidence": self.confidence,
            "confidence_reason": self.confidence_reason,
        }


class TypeFingerprinter:
    # Heuristics for metric naming
    RATIO_PATTERNS = re.compile(
        r"(rate|pct|percent|percentage|ratio|margin|ctr|conversion|%|cac|ltv|cpa|cpc|roas|share|fraction|yield|arpu|churn_rate|roi|unit[\s_-]?price|avg[\s_-]?price|selling[\s_-]?price|discount|rating|per[\s_-]?usd|fx[\s_-]?rate|exchange[\s_-]?rate|icp[\s_-]?score)",
        re.IGNORECASE,
    )

    TAX_FEE_AMOUNT_PATTERNS = re.compile(
        r"\b(tax|vat|gst|hst|fee|surcharge|commission|duty)\b",
        re.IGNORECASE,
    )

    EXPLICIT_RATE_PATTERNS = re.compile(
        r"\b(rate|pct|percent|percentage|ratio)\b",
        re.IGNORECASE,
    )

    STOCK_PATTERNS = re.compile(
        r"(balance|inventory|headcount|stock_level|active_users|mrr_balance|cash_reserve)",
        re.IGNORECASE,
    )

    ID_PATTERNS = re.compile(
        r"^(id|.*[\s_-]id|uuid|guid|code|sku|key|.*[\s_-]key|invoice[\s_-]?(no|number|num)?|receipt[\s_-]?(id|no|number)?|transaction[\s_-]?(id|no)?)$",
        re.IGNORECASE,
    )

    CALENDAR_PART_PATTERNS = re.compile(
        r"^(year|yr|quarter|qtr|month|month[\s_-]?name|week|wk|weekday|day[\s_-]?of[\s_-]?week|day|hour|hr|time|order[\s_-]?time|tx[\s_-]?time|fiscal[\s_-]?(year|quarter))$",
        re.IGNORECASE,
    )

    DATE_PATTERNS = re.compile(
        r"(date|dt|timestamp|created_at|updated_at|closed_at|period)",
        re.IGNORECASE,
    )

    @classmethod
    def profile_dataframe(cls, df: pd.DataFrame, table_name: str = "table") -> Dict[str, ColumnProfile]:
        profiles = {}
        row_count = len(df)
        if row_count == 0:
            return {}

        for col in df.columns:
            col_str = str(col).strip()
            series = df[col]
            clean_s = series.dropna()
            null_count = series.isna().sum()
            null_ratio = null_count / row_count if row_count > 0 else 1.0
            n_unique = clean_s.nunique()
            uniqueness_ratio = n_unique / row_count if row_count > 0 else 0.0

            # 0. Calendar bucket / Time-of-day dimensions (Year, Quarter, Month, Time)
            # Treat as categorical DIMENSION so Power BI slicers/charts group by them rather than summing or turning 1..4 into 1970-01-01
            if cls.CALENDAR_PART_PATTERNS.match(col_str):
                # Allow multi-year "2024-01" or "2024-Q1" only if formatted as full ISO dates; otherwise DIMENSION
                is_full_date_str = False
                if not pd.api.types.is_numeric_dtype(series) and not clean_s.empty:
                    sample_val = str(clean_s.iloc[0]).strip()
                    if re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", sample_val):
                        is_full_date_str = True
                if not is_full_date_str:
                    top_vals = (
                        {str(k): int(v) for k, v in clean_s.value_counts().head(12).items()}
                        if not clean_s.empty
                        else {}
                    )
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.DIMENSION,
                        dtype="category",
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats={"n_unique": n_unique, "top_values": top_vals},
                        allowed_aggregations=["COUNT", "COUNT_DISTINCT"],
                    )
                    continue

            # 1. Check Datetime (never coerce small numeric columns like 1..12 into 1970-01-01 nanoseconds)
            if pd.api.types.is_datetime64_any_dtype(series) or cls.DATE_PATTERNS.search(col_str):
                try:
                    can_parse_dt = pd.api.types.is_datetime64_any_dtype(series)
                    if not can_parse_dt:
                        if pd.api.types.is_numeric_dtype(series):
                            # Only treat numeric as date if YYYYMMDD (19000101..21001231) or epoch (>= 1e9)
                            if not clean_s.empty and ((clean_s.min() >= 19000101 and clean_s.max() <= 21001231) or clean_s.min() >= 1_000_000_000):
                                can_parse_dt = True
                        else:
                            can_parse_dt = True

                    if can_parse_dt:
                        parsed_s = pd.to_datetime(series, errors="coerce")
                        if parsed_s.notna().sum() / row_count > 0.5:
                            profiles[col] = ColumnProfile(
                                name=col,
                                role=ColumnRole.TIMESTAMP,
                                dtype="datetime",
                                uniqueness_ratio=uniqueness_ratio,
                                null_ratio=null_ratio,
                                summary_stats={
                                    "min": str(parsed_s.min()) if parsed_s.notna().any() else None,
                                    "max": str(parsed_s.max()) if parsed_s.notna().any() else None,
                                },
                                allowed_aggregations=["MIN", "MAX"],
                            )
                            continue
                except Exception:
                    pass

            # 2. Check Identifier / Primary / Foreign Key
            if cls.ID_PATTERNS.match(str(col).strip()):
                is_pk = (uniqueness_ratio >= 0.98 and null_ratio < 0.02)
                profiles[col] = ColumnProfile(
                    name=col,
                    role=ColumnRole.PRIMARY_KEY if is_pk else ColumnRole.FOREIGN_KEY,
                    dtype=str(series.dtype),
                    uniqueness_ratio=uniqueness_ratio,
                    null_ratio=null_ratio,
                    summary_stats={"n_unique": n_unique},
                    is_identifier=True,
                    allowed_aggregations=["COUNT_DISTINCT"],
                )
                continue

            # 3. Check Numeric
            if pd.api.types.is_numeric_dtype(series):
                # Check if it's actually an ID represented as integer with high uniqueness
                if uniqueness_ratio > 0.95 and col.lower() in ("id", "index", "code", "no", "number"):
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.PRIMARY_KEY,
                        dtype="int64",
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats={"n_unique": n_unique},
                        is_identifier=True,
                        allowed_aggregations=["COUNT_DISTINCT"],
                    )
                    continue

                min_val = float(clean_s.min()) if not clean_s.empty else 0.0
                max_val = float(clean_s.max()) if not clean_s.empty else 0.0
                mean_val = float(clean_s.mean()) if not clean_s.empty else 0.0

                stats = {
                    "min": min_val,
                    "max": max_val,
                    "mean": round(mean_val, 4),
                    "zero_ratio": round((clean_s == 0).sum() / len(clean_s), 4) if not clean_s.empty else 0.0,
                }

                # Check if intensive / ratio metric (require semantic ratio/rate keyword; tax/fee dollar amounts like "Tax 5%" stay additive)
                is_tax_or_fee_amount = bool(cls.TAX_FEE_AMOUNT_PATTERNS.search(col_str)) and not bool(cls.EXPLICIT_RATE_PATTERNS.search(col_str))
                unique_vals = set(clean_s.unique().tolist()) if not clean_s.empty else set()
                is_binary_flag = (
                    len(clean_s) >= 5
                    and len(unique_vals) == 2
                    and unique_vals.issubset({0, 1, 0.0, 1.0})
                    and not bool(re.search(r"\b(unit|units|qty|quantity|count|items)\b", col_str, re.I))
                )
                if is_binary_flag:
                    stats["is_binary_rate"] = True
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.INTENSIVE_METRIC,
                        dtype="float64",
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats=stats,
                        allowed_aggregations=["MEAN", "SUM"],
                        confidence=0.84,
                        confidence_reason="Binary 0/1 indicator treated as % rate (override to ADDITIVE if count)",
                    )
                elif cls.RATIO_PATTERNS.search(col_str) and not is_tax_or_fee_amount:
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.INTENSIVE_METRIC,
                        dtype="float64",
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats=stats,
                        allowed_aggregations=["WEIGHTED_AVG", "MEDIAN", "MEAN"],
                        confidence=0.82,
                        confidence_reason="Matched ratio/rate keyword; uses weighted average instead of sum",
                    )
                # Check if stock / balance metric
                elif cls.STOCK_PATTERNS.search(str(col)):
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.STOCK_METRIC,
                        dtype=str(series.dtype),
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats=stats,
                        allowed_aggregations=["LAST", "FIRST", "MEDIAN"],
                        confidence=0.80,
                        confidence_reason="Matched balance/inventory keyword; uses point-in-time LAST",
                    )
                else:
                    # Extensive / Additive metric
                    profiles[col] = ColumnProfile(
                        name=col,
                        role=ColumnRole.ADDITIVE_METRIC,
                        dtype=str(series.dtype),
                        uniqueness_ratio=uniqueness_ratio,
                        null_ratio=null_ratio,
                        summary_stats=stats,
                        allowed_aggregations=["SUM", "MEAN", "MIN", "MAX"],
                        confidence=0.94,
                        confidence_reason="Continuous numeric metric",
                    )
                continue

            # 4. Check Distributional Alphanumeric Primary Key (handles cryptic ERP headers like BELNR/VBELN)
            str_s = clean_s.astype(str).str.strip() if not clean_s.empty else pd.Series([], dtype=str)
            if (
                row_count >= 5
                and uniqueness_ratio >= 0.98
                and null_ratio < 0.02
                and not str_s.empty
                and str_s.str.match(r"^(?=.*\d)[A-Za-z0-9._-]{3,32}$").mean() >= 0.90
            ):
                profiles[col] = ColumnProfile(
                    name=col,
                    role=ColumnRole.PRIMARY_KEY,
                    dtype=str(series.dtype),
                    uniqueness_ratio=uniqueness_ratio,
                    null_ratio=null_ratio,
                    summary_stats={"n_unique": n_unique},
                    is_identifier=True,
                    allowed_aggregations=["COUNT_DISTINCT"],
                )
                continue

            # 5. Check Categorical Dimension vs Long Text
            avg_str_len = str_s.str.len().mean() if not str_s.empty else 0
            if avg_str_len > 80:
                profiles[col] = ColumnProfile(
                    name=col,
                    role=ColumnRole.TEXT_NOTE,
                    dtype="text",
                    uniqueness_ratio=uniqueness_ratio,
                    null_ratio=null_ratio,
                    summary_stats={"avg_len": avg_str_len},
                    allowed_aggregations=[],
                )
            else:
                top_vals = (
                    {str(k): int(v) for k, v in clean_s.value_counts().head(5).items()}
                    if not clean_s.empty
                    else {}
                )
                profiles[col] = ColumnProfile(
                    name=col,
                    role=ColumnRole.DIMENSION,
                    dtype="category",
                    uniqueness_ratio=uniqueness_ratio,
                    null_ratio=null_ratio,
                    summary_stats={"n_unique": n_unique, "top_values": top_vals},
                    allowed_aggregations=["COUNT", "COUNT_DISTINCT"],
                )

        return profiles
