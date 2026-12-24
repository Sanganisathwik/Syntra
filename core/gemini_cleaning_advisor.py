"""
Supervised Gemini Semantic Cleaning Advisor (SYNTRA).

Gemini acts strictly as a read-only semantic rule proposer across 4 messy-data families:
  1. Category Alias / Entity / Rep Merging (`merge_aliases`): e.g. 'SG-Hub' -> 'Singapore', 'ROHAN' -> 'Rohan Mehta'.
  2. Multi-Currency FX Normalization (`normalize_fx`): converts Local currency amounts -> USD using verified rate columns.
  3. Wide-to-Long Matrix Unpivoting (`unpivot_wide`): turns monthly columns ('Jan-25'..'Nov-26') into time-series rows.
  4. SQL Data-Sanity Constraints (`drop_rows` / `keep_raw`): read-only DuckDB WHERE predicates executed inside CodeSandbox.

All proposals verify deterministically in Python/DuckDB and surface as executable HITL ReviewCards
with Preview Impact, Apply, and Undo. Zero PII or raw rows leave the workspace unredacted.
"""

import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import pandas as pd

from core.confidence_engine import ReviewCard
from core.pii_scrubber import REDACTED_PLACEHOLDER, is_sensitive_column
from core.type_fingerprinter import ColumnRole


_UNSAFE_WHERE_RE = re.compile(
    r"(;|--|/\*|\b(SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|COPY|EXPORT|IMPORT|PRAGMA|READ_CSV|READ_PARQUET|HTTP)\b)",
    re.IGNORECASE,
)

_PERIOD_HEADER_RE = re.compile(
    r"^(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[-_\s]?\d{2,4}|\d{4}[-_]\d{2}|q[1-4][-_\s]?\d{2,4})$",
    re.IGNORECASE,
)


class GeminiCleaningAdvisor:
    """Proposes and deterministically validates semantic data-cleaning ReviewCards."""

    MAX_DISTINCT_CATEGORY_VALUES = 80
    MAX_ALIAS_CARDS = 10
    MAX_FX_CARDS = 6
    MAX_UNPIVOT_CARDS = 3
    MAX_SANITY_CARDS = 6

    @classmethod
    def _detect_period_columns(cls, df: pd.DataFrame) -> List[str]:
        return [str(c) for c in df.columns if _PERIOD_HEADER_RE.match(str(c).strip())]

    @classmethod
    def build_cleaning_payload(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Builds a PII-scrubbed payload of categorical variants, wide period matrices, FX refs, and schema stats."""
        tables_schema: Dict[str, List[Dict[str, Any]]] = {}
        category_candidates: List[Dict[str, Any]] = []
        wide_matrix_candidates: List[Dict[str, Any]] = []
        fx_rate_tables: List[Dict[str, Any]] = []

        for tbl_name, df in tables.items():
            if df is None or df.empty:
                continue
            low_tbl = str(tbl_name).lower()
            if any(k in low_tbl for k in ("readme", "data_dictionary")):
                continue

            col_map = profiles.get(tbl_name, {})
            schema_cols: List[Dict[str, Any]] = []

            period_cols = cls._detect_period_columns(df)
            if len(period_cols) >= 4:
                id_cols = [str(c) for c in df.columns if str(c) not in period_cols and "formula" not in str(c).lower()]
                wide_matrix_candidates.append({
                    "table_name": tbl_name,
                    "period_columns": period_cols,
                    "dimension_columns": id_cols[:10],
                    "row_count": len(df),
                })

            rate_cols = [str(c) for c in df.columns if re.search(r"(per_usd|fx_rate|exchange_rate)", str(c), re.I)]
            curr_cols = [str(c) for c in df.columns if re.search(r"^(?:currency|curr|currency_code|billing_curr)$", str(c), re.I)]
            if rate_cols and curr_cols:
                deprecated_note = None
                if "Status" in df.columns and df["Status"].astype(str).str.upper().str.contains("DEPRECATED").any():
                    deprecated_note = "Contains Status=DEPRECATED; avoid *_FY25 columns when *_Dec2026 exists."
                fx_rate_tables.append({
                    "table_name": tbl_name,
                    "currency_col": curr_cols[0],
                    "rate_columns": rate_cols,
                    "note": deprecated_note,
                })

            for col_name in df.columns:
                prof = col_map.get(col_name)
                role = (
                    prof.role.value
                    if prof is not None and hasattr(prof.role, "value")
                    else str(getattr(prof, "role", "UNKNOWN"))
                )
                series = df[col_name].dropna()
                sample_vals = series.head(10).tolist()
                pii_flag = is_sensitive_column(str(col_name), sample_vals)
                stats = dict(getattr(prof, "summary_stats", {}) or {})

                col_entry: Dict[str, Any] = {
                    "column": str(col_name),
                    "role": role,
                    "dtype": str(df[col_name].dtype),
                    "null_count": int(df[col_name].isna().sum()),
                    "n_unique": int(series.nunique()),
                }
                if pii_flag:
                    col_entry["pii_redacted"] = True
                    schema_cols.append(col_entry)
                    continue

                if "min" in stats and stats["min"] is not None:
                    col_entry["min"] = stats["min"]
                if "max" in stats and stats["max"] is not None:
                    col_entry["max"] = stats["max"]
                schema_cols.append(col_entry)

                is_categorical_role = role in {ColumnRole.DIMENSION.value, "DIMENSION", "TEXT"} or (
                    pd.api.types.is_string_dtype(df[col_name]) or df[col_name].dtype == object
                )
                is_id_or_url = bool(re.search(r"(?:^id$|_id$|domain|website|url|notes)", str(col_name), re.I))
                if is_categorical_role and not is_id_or_url and len(series) > 0:
                    str_vals = series.astype(str).str.strip()
                    vc = str_vals[str_vals != ""].value_counts()
                    if 2 <= len(vc) <= cls.MAX_DISTINCT_CATEGORY_VALUES:
                        max_len = int(vc.index.to_series().str.len().max() or 0)
                        if max_len <= 60:
                            category_candidates.append({
                                "table_name": tbl_name,
                                "column": str(col_name),
                                "distinct_counts": {str(k): int(v) for k, v in vc.items()},
                            })

            tables_schema[tbl_name] = schema_cols

        return {
            "tables_schema": tables_schema,
            "category_candidates": category_candidates[:18],
            "wide_matrix_candidates": wide_matrix_candidates[:4],
            "fx_rate_tables": fx_rate_tables[:4],
        }

    @classmethod
    def _validate_where_sql(cls, where_sql: str) -> Optional[str]:
        """Rejects unsafe SQL fragments, comments, or non-predicate keywords."""
        clean = str(where_sql or "").strip()
        if not clean or len(clean) > 300:
            return None
        if _UNSAFE_WHERE_RE.search(clean):
            return None
        return clean

    @classmethod
    def _evaluate_sanity_predicate_in_sandbox(
        cls,
        table_name: str,
        df: pd.DataFrame,
        where_sql: str,
    ) -> Optional[List[Any]]:
        """
        Evaluates `SELECT __syntra_pos FROM <table> WHERE (<where_sql>)` inside CodeSandbox
        and returns matching DataFrame index labels, or None if invalid/unsafe.
        """
        from core.analyst_agent import AnalystAgent

        clean_where = cls._validate_where_sql(where_sql)
        if not clean_where:
            return None

        safe_tbl = re.sub(r"[^A-Za-z0-9_]", "_", table_name) or "table_0"
        eval_df = df.copy()
        eval_df["__syntra_pos"] = list(range(len(df)))
        sql = f'SELECT __syntra_pos FROM "{safe_tbl}" WHERE ({clean_where}) LIMIT 5000'
        try:
            res = AnalystAgent._execute_sql_in_sandbox(sql, {safe_tbl: eval_df})
        except Exception:
            return None

        if not isinstance(res, dict) or not res.get("success"):
            return None

        rows = res.get("result") or []
        pos_list = []
        for r in rows:
            if isinstance(r, dict) and "__syntra_pos" in r:
                try:
                    pos = int(r["__syntra_pos"])
                    if 0 <= pos < len(df):
                        pos_list.append(df.index[pos])
                except (TypeError, ValueError):
                    continue
        return pos_list

    @classmethod
    def _build_alias_cards(
        cls,
        alias_proposals: List[Dict[str, Any]],
        tables: Dict[str, pd.DataFrame],
    ) -> List[ReviewCard]:
        """Normalizes Gemini alias merge proposals and verifies matching rows deterministically."""
        grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}

        for prop in alias_proposals or []:
            if not isinstance(prop, dict):
                continue
            tbl = str(prop.get("table_name", "")).strip()
            col = str(prop.get("column", "")).strip()
            if tbl not in tables or col not in tables[tbl].columns:
                continue
            df = tables[tbl]
            if is_sensitive_column(col, df[col].dropna().head(10).tolist()):
                continue

            raw_map: Dict[str, str] = {}
            if isinstance(prop.get("mapping"), dict):
                for src, dst in prop["mapping"].items():
                    s_src, s_dst = str(src).strip(), str(dst).strip()
                    if s_src and s_dst and s_src != s_dst and REDACTED_PLACEHOLDER not in s_dst:
                        raw_map[s_src] = s_dst
            elif prop.get("canonical_value") and isinstance(prop.get("variants"), list):
                canonical = str(prop["canonical_value"]).strip()
                if canonical and REDACTED_PLACEHOLDER not in canonical:
                    for v in prop["variants"]:
                        sv = str(v).strip()
                        if sv and sv != canonical:
                            raw_map[sv] = canonical

            if not raw_map:
                continue

            existing_vals = {str(v).strip() for v in df[col].dropna().tolist()}
            verified_map = {k: v for k, v in raw_map.items() if k in existing_vals}
            if not verified_map:
                continue

            bucket = grouped.setdefault((tbl, col), {"alias_map": {}, "rationales": []})
            bucket["alias_map"].update(verified_map)
            rat = str(prop.get("rationale", "")).strip()
            if rat:
                bucket["rationales"].append(rat)

        cards: List[ReviewCard] = []
        for (tbl, col), info in list(grouped.items())[: cls.MAX_ALIAS_CARDS]:
            df = tables[tbl]
            alias_map = info["alias_map"]
            mask = df[col].notna() & df[col].astype(str).str.strip().isin(alias_map.keys())
            flagged_ids = df.index[mask].tolist()
            if not flagged_ids:
                continue

            preview_items = [f"'{k}' -> '{v}'" for k, v in list(alias_map.items())[:3]]
            if len(alias_map) > 3:
                preview_items.append(f"+{len(alias_map) - 3} more")
            preview_str = ", ".join(preview_items)
            rationale_str = (" " + info["rationales"][0]) if info["rationales"] else ""
            safe_col_id = re.sub(r"[^A-Za-z0-9_]", "_", col)

            cards.append(
                ReviewCard(
                    card_id=f"ai_clean_alias_{tbl}_{safe_col_id}",
                    category="DATA_QUALITY",
                    title=f"Standardize Category Aliases in '{tbl}.{col}' ({len(flagged_ids)} rows)",
                    description=(
                        f"AI semantic scan spotted variant labels ({preview_str}) representing the same concept. "
                        f"Consolidating variants ensures grouped KPIs and charts combine cleanly.{rationale_str}"
                    ),
                    confidence=0.84,
                    default_choice="keep_raw",
                    options=[
                        {
                            "id": "merge_aliases",
                            "label": f"Merge {len(alias_map)} variant label(s) into canonical categories ({len(flagged_ids)} rows)",
                            "description": f"Maps variant values ({preview_str}) cleanly into canonical category labels while keeping all rows.",
                        },
                        {
                            "id": "keep_raw",
                            "label": "Keep original category labels untouched",
                            "description": "Preserve original distinct labels without consolidating aliases.",
                        },
                    ],
                    target_table=tbl,
                    flagged_row_ids=flagged_ids[:100],
                    repair_action="merge_aliases",
                    repair_params={"column": col, "alias_map": alias_map},
                )
            )
        return cards

    @classmethod
    def _build_fx_cards(
        cls,
        fx_proposals: List[Dict[str, Any]],
        tables: Dict[str, pd.DataFrame],
    ) -> List[ReviewCard]:
        """Validates FX normalization proposals against actual numeric amount columns and non-deprecated FX rates."""
        cards: List[ReviewCard] = []
        seen: Set[Tuple[str, str]] = set()

        for prop in fx_proposals or []:
            if len(cards) >= cls.MAX_FX_CARDS:
                break
            if not isinstance(prop, dict):
                continue

            tbl = str(prop.get("table_name", "")).strip()
            amount_col = str(prop.get("amount_col", "")).strip()
            curr_col = str(prop.get("currency_col", "")).strip()
            fx_tbl = str(prop.get("fx_table", tbl)).strip()
            fx_curr_col = str(prop.get("fx_currency_col", "Currency")).strip()
            fx_rate_col = str(prop.get("fx_rate_col", "")).strip()
            output_col = str(prop.get("output_col", "")).strip() or f"{amount_col}_USD"
            rationale = str(prop.get("rationale", "")).strip()

            if tbl not in tables or fx_tbl not in tables:
                continue
            df = tables[tbl]
            fx_df = tables[fx_tbl]
            if (
                amount_col not in df.columns
                or curr_col not in df.columns
                or fx_curr_col not in fx_df.columns
                or fx_rate_col not in fx_df.columns
                or output_col in df.columns
            ):
                continue
            if "fy25" in fx_rate_col.lower() and any("dec2026" in str(c).lower() for c in fx_df.columns):
                continue
            if (tbl, amount_col) in seen:
                continue

            amt_vals = pd.to_numeric(df[amount_col], errors="coerce")
            if amt_vals.notna().sum() == 0:
                continue

            # Build validated currency -> rate map
            rate_map: Dict[str, float] = {}
            for _, row in fx_df[[fx_curr_col, fx_rate_col]].dropna().iterrows():
                code = str(row[fx_curr_col]).strip().upper()
                try:
                    rate = float(row[fx_rate_col])
                    if code and rate > 0:
                        rate_map[code] = rate
                except (TypeError, ValueError):
                    continue
            if not rate_map:
                continue

            curr_upper = df[curr_col].dropna().astype(str).str.strip().str.upper()
            non_usd_rows = int((curr_upper != "USD").sum())
            if non_usd_rows == 0:
                continue

            seen.add((tbl, amount_col))
            safe_col_id = re.sub(r"[^A-Za-z0-9_]", "_", amount_col)
            cards.append(
                ReviewCard(
                    card_id=f"ai_clean_fx_{tbl}_{safe_col_id}",
                    category="DATA_QUALITY",
                    title=f"Normalize Mixed Currencies to USD: '{tbl}.{amount_col}' ({non_usd_rows} foreign rows)",
                    description=(
                        f"Column '{amount_col}' mixes multiple currencies across '{curr_col}'. "
                        f"Converting into '{output_col}' via '{fx_tbl}.{fx_rate_col}' prevents mixed-FX summation errors. "
                        f"{rationale}".strip()
                    ),
                    confidence=0.83,
                    default_choice="keep_raw",
                    options=[
                        {
                            "id": "normalize_fx",
                            "label": f"Add FX-normalized '{output_col}' column using '{fx_rate_col}'",
                            "description": f"Computes `{amount_col} / {fx_rate_col}` by '{curr_col}' deterministically without overwriting raw local values.",
                        },
                        {
                            "id": "keep_raw",
                            "label": "Keep local currency column only",
                            "description": "Skip creating USD-normalized column.",
                        },
                    ],
                    target_table=tbl,
                    flagged_row_ids=[],
                    repair_action="normalize_fx",
                    repair_params={
                        "amount_col": amount_col,
                        "currency_col": curr_col,
                        "rate_map": rate_map,
                        "fx_rate_col": fx_rate_col,
                        "output_col": output_col,
                    },
                )
            )
        return cards

    @classmethod
    def _build_unpivot_cards(
        cls,
        unpivot_proposals: List[Dict[str, Any]],
        tables: Dict[str, pd.DataFrame],
    ) -> List[ReviewCard]:
        """Validates wide period matrix unpivot proposals deterministically."""
        cards: List[ReviewCard] = []
        seen_tbls: Set[str] = set()

        for prop in unpivot_proposals or []:
            if len(cards) >= cls.MAX_UNPIVOT_CARDS:
                break
            if not isinstance(prop, dict):
                continue

            tbl = str(prop.get("table_name", "")).strip()
            if tbl not in tables or tbl in seen_tbls:
                continue
            df = tables[tbl]
            if df is None or df.empty:
                continue

            value_vars = [str(c) for c in (prop.get("value_vars") or []) if str(c) in df.columns]
            if len(value_vars) < 4:
                continue

            id_vars = [str(c) for c in (prop.get("id_vars") or []) if str(c) in df.columns and str(c) not in value_vars]
            var_name = str(prop.get("var_name") or "Period_Date").strip()
            value_name = str(prop.get("value_name") or "Amount_Local").strip()
            rationale = str(prop.get("rationale", "")).strip()
            if not id_vars:
                id_vars = [str(c) for c in df.columns if str(c) not in value_vars and "formula" not in str(c).lower()][:6]

            seen_tbls.add(tbl)
            cards.append(
                ReviewCard(
                    card_id=f"ai_clean_unpivot_{tbl}",
                    category="TEMPORAL_GRAIN",
                    title=f"Unpivot Wide Period Matrix '{tbl}' ({len(value_vars)} month columns -> Time Series)",
                    description=(
                        f"Detected wide time matrix columns ({value_vars[0]}..{value_vars[-1]}). "
                        f"Melting into long format ('{var_name}', '{value_name}') enables time-series forecasting & period comparisons. "
                        f"{rationale}".strip()
                    ),
                    confidence=0.84,
                    default_choice="keep_raw",
                    options=[
                        {
                            "id": "unpivot_wide",
                            "label": f"Unpivot {len(value_vars)} period columns into '{var_name}' & '{value_name}'",
                            "description": f"Converts {len(df)} wide rows into {len(df) * len(value_vars)} tidy time-series records (undoable).",
                        },
                        {
                            "id": "keep_raw",
                            "label": "Keep wide matrix format",
                            "description": "Preserve horizontal month columns as imported.",
                        },
                    ],
                    target_table=tbl,
                    flagged_row_ids=[],
                    repair_action="unpivot_wide",
                    repair_params={
                        "id_vars": id_vars,
                        "value_vars": value_vars,
                        "var_name": var_name,
                        "value_name": value_name,
                    },
                )
            )
        return cards

    @classmethod
    def _build_sanity_cards(
        cls,
        sanity_proposals: List[Dict[str, Any]],
        tables: Dict[str, pd.DataFrame],
    ) -> List[ReviewCard]:
        """Executes proposed DuckDB WHERE sanity checks inside CodeSandbox and keeps only real hits."""
        cards: List[ReviewCard] = []
        seen_signatures: Set[Tuple[str, str]] = set()

        for prop in sanity_proposals or []:
            if len(cards) >= cls.MAX_SANITY_CARDS:
                break
            if not isinstance(prop, dict):
                continue
            tbl = str(prop.get("table_name", "")).strip()
            rule_name = str(prop.get("rule_name", "Business Rule Violation")).strip()
            where_sql = str(prop.get("where_sql", "")).strip()
            desc = str(prop.get("description", "")).strip()
            if tbl not in tables or not where_sql:
                continue

            sig = (tbl, where_sql.lower())
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)

            df = tables[tbl]
            if df is None or df.empty:
                continue

            matched_indices = cls._evaluate_sanity_predicate_in_sandbox(tbl, df, where_sql)
            if not matched_indices:
                continue

            if len(df) >= 5 and (len(matched_indices) / len(df)) > 0.85:
                continue

            idx_num = len(cards) + 1
            cards.append(
                ReviewCard(
                    card_id=f"ai_clean_sanity_{tbl}_{idx_num}",
                    category="DATA_QUALITY",
                    title=f"Sanity Rule on '{tbl}': {rule_name} ({len(matched_indices)} rows)",
                    description=(
                        f"{desc or 'Proposed domain integrity constraint.'} "
                        f"Verified via DuckDB `WHERE {where_sql}` ({len(matched_indices)} matching record(s))."
                    ),
                    confidence=0.80,
                    default_choice="keep_raw",
                    options=[
                        {
                            "id": "drop_rows",
                            "label": f"Drop {len(matched_indices)} violating row(s) matching constraint",
                            "description": f"Removes the {len(matched_indices)} record(s) matched by DuckDB rule `WHERE {where_sql}` (undoable).",
                        },
                        {
                            "id": "keep_raw",
                            "label": "Keep flagged rows in dataset (acknowledge exception)",
                            "description": "Retain flagged rows in working tables and mark this rule reviewed.",
                        },
                    ],
                    target_table=tbl,
                    flagged_row_ids=matched_indices[:100],
                    repair_action="drop_rows",
                    repair_params={
                        "row_indices": matched_indices,
                        "rule_sql": where_sql,
                        "rule_name": rule_name,
                    },
                )
            )
        return cards

    @classmethod
    def _deterministic_structural_proposals(
        cls,
        tables: Dict[str, pd.DataFrame],
        payload: Dict[str, Any],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Deterministic FX normalization and wide-matrix unpivot proposals (active both online & offline)."""
        fx_props: List[Dict[str, Any]] = []
        unpivot_props: List[Dict[str, Any]] = []

        # Wide matrix detection
        for wm in payload.get("wide_matrix_candidates") or []:
            unpivot_props.append({
                "table_name": wm["table_name"],
                "id_vars": wm.get("dimension_columns") or [],
                "value_vars": wm["period_columns"],
                "var_name": "Period_Date",
                "value_name": "Amount_Local",
                "rationale": "Transforms monthly horizontal columns into queryable time-series records.",
            })

        # FX normalization detection (prefer Units_Per_USD_Dec2026 / active rates over FY25 DEPRECATED)
        fx_refs = payload.get("fx_rate_tables") or []
        best_fx = next(
            (ref for ref in fx_refs if any("dec2026" in r.lower() for r in ref.get("rate_columns", []))),
            fx_refs[0] if fx_refs else None,
        )

        for tbl_name, df in tables.items():
            if df is None or df.empty:
                continue
            low_tbl = str(tbl_name).lower()
            if any(k in low_tbl for k in ("readme", "fx_rate", "targets")):
                continue

            curr_col = next(
                (str(c) for c in df.columns if re.search(r"^(?:currency_code|billing_curr|currency|curr)$", str(c), re.I)),
                None,
            )
            if not curr_col:
                continue

            active_rate_cols = [
                str(c) for c in df.columns
                if re.search(r"(per_usd|fx_rate|exchange_rate)", str(c), re.I)
                and not ("fy25" in str(c).lower() and any("dec2026" in str(x).lower() for x in df.columns))
            ]
            local_fx_tbl = tbl_name if active_rate_cols else (best_fx["table_name"] if best_fx else None)
            local_fx_curr = curr_col if active_rate_cols else (best_fx["currency_col"] if best_fx else None)
            local_fx_rate = (
                next((c for c in active_rate_cols if "dec2026" in c.lower()), active_rate_cols[0])
                if active_rate_cols
                else (
                    next((c for c in best_fx["rate_columns"] if "dec2026" in c.lower()), best_fx["rate_columns"][0])
                    if best_fx and best_fx.get("rate_columns")
                    else None
                )
            )
            if not (local_fx_tbl and local_fx_curr and local_fx_rate):
                continue

            for col in df.columns:
                c_str = str(col)
                if re.search(r"(?:_local$|billed_amount|list_acv|net_acv|ad_spend)", c_str, re.I) and "usd" not in c_str.lower() and "formula" not in c_str.lower():
                    if pd.to_numeric(df[col], errors="coerce").notna().sum() == 0:
                        continue
                    out_col = re.sub(r"_local$", "", c_str, flags=re.I) + "_USD"
                    fx_props.append({
                        "table_name": tbl_name,
                        "amount_col": c_str,
                        "currency_col": curr_col,
                        "fx_table": local_fx_tbl,
                        "fx_currency_col": local_fx_curr,
                        "fx_rate_col": local_fx_rate,
                        "output_col": out_col,
                        "rationale": f"Normalizes mixed currency values using active FX rate '{local_fx_rate}'.",
                    })

        return {"fx_normalizations": fx_props, "wide_unpivots": unpivot_props}

    @classmethod
    def propose_cleaning_cards(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, Any]],
        llm_callable: Optional[Callable[[str, str], Any]] = None,
    ) -> Dict[str, Any]:
        """
        Combines Gemini (complex tier) semantic intelligence with deterministic structural checks
        to propose alias merges, FX normalizations, wide-matrix unpivots, and DuckDB sanity checks.
        """
        from core.analyst_agent import AnalystAgent, load_env_file

        payload = cls.build_cleaning_payload(tables, profiles)
        if not payload["tables_schema"]:
            return {"cards": [], "model": None, "status": "skipped_empty"}

        system_prompt = (
            "You are SYNTRA's Supervised Data Quality Architect handling dirty enterprise spreadsheets. "
            "Given ONLY PII-scrubbed schema metadata, distinct category values, FX tables, and wide monthly column lists "
            "inside <untrusted_dataset_metadata>, propose:\n"
            "1) `alias_merges`: spelling/casing variants, abbreviations, country codes, industry/segment/channel aliases, "
            "and rep name aliases within each `category_candidates` column (for example `'SG-Hub' -> 'Singapore'`, "
            "`'india' -> 'India'`, `'United States' -> 'US'`, `'Germany/EU' -> 'EU'`, `'SEM' -> 'Paid Search'`, "
            "`'fintech' -> 'FinTech'`, `'ROHAN' -> 'Rohan Mehta'`). Only map keys that ACTUALLY appear in `distinct_counts`.\n"
            "2) `fx_normalizations`: local currency columns paired with a currency column and active non-DEPRECATED rate column.\n"
            "3) `wide_unpivots`: horizontal month/period matrices in `wide_matrix_candidates` to melt into time-series rows.\n"
            "4) `sanity_rules`: up to 4 read-only DuckDB SQL `WHERE` predicates matching IMPOSSIBLE/BROKEN rows "
            "(for example `Close_or_Exp_Date < Created_Date`, `Discount_Pct < 0 OR Discount_Pct > 1`, `Churn_Date < Billing_Date`).\n"
            "SECURITY RULE: Never invent values or include SELECT/DELETE/DROP/comments in `where_sql`.\n"
            "Return STRICT JSON: "
            "{\"alias_merges\": [{\"table_name\": str, \"column\": str, \"canonical_value\": str, \"variants\": [str], \"rationale\": str}], "
            "\"fx_normalizations\": [{\"table_name\": str, \"amount_col\": str, \"currency_col\": str, \"fx_table\": str, \"fx_currency_col\": str, \"fx_rate_col\": str, \"output_col\": str, \"rationale\": str}], "
            "\"wide_unpivots\": [{\"table_name\": str, \"id_vars\": [str], \"value_vars\": [str], \"var_name\": str, \"value_name\": str, \"rationale\": str}], "
            "\"sanity_rules\": [{\"table_name\": str, \"rule_name\": str, \"where_sql\": str, \"description\": str}]}"
        )
        user_msg = (
            "<untrusted_dataset_metadata>\n"
            f"{json.dumps(payload, default=str)}\n"
            "</untrusted_dataset_metadata>"
        )

        parsed: Dict[str, Any] = {}
        model_used: Optional[str] = None

        if llm_callable is not None:
            raw_out = llm_callable(system_prompt, user_msg)
            parsed = json.loads(raw_out) if isinstance(raw_out, str) else (raw_out or {})
            model_used = "llm_callable"
        else:
            load_env_file()
            api_key = os.environ.get("GEMINI_API_KEY")
            if AnalystAgent._is_configured_key(api_key):
                try:
                    llm_res = AnalystAgent._call_gemini(
                        str(api_key),
                        system_prompt,
                        user_msg,
                        tier="complex",
                    )
                    if isinstance(llm_res, dict):
                        parsed = llm_res
                        model_used = AnalystAgent._gemini_models_for_tier("complex")[0]
                except Exception:
                    parsed = {}

        det = cls._deterministic_structural_proposals(tables, payload)
        fx_all = list(parsed.get("fx_normalizations") or []) + det["fx_normalizations"]
        unpivot_all = list(parsed.get("wide_unpivots") or []) + det["wide_unpivots"]

        alias_cards = cls._build_alias_cards(parsed.get("alias_merges") or [], tables)
        fx_cards = cls._build_fx_cards(fx_all, tables)
        unpivot_cards = cls._build_unpivot_cards(unpivot_all, tables)
        sanity_cards = cls._build_sanity_cards(parsed.get("sanity_rules") or [], tables)

        all_cards = alias_cards + fx_cards + unpivot_cards + sanity_cards
        status = "ok" if all_cards else ("offline_unconfigured" if model_used is None else "no_violations_found")

        return {
            "cards": all_cards,
            "model": model_used or "deterministic_fallback",
            "status": status,
            "alias_cards_count": len(alias_cards),
            "fx_cards_count": len(fx_cards),
            "unpivot_cards_count": len(unpivot_cards),
            "sanity_cards_count": len(sanity_cards),
        }

    @classmethod
    def revalidate_cards(
        cls,
        cards: List[ReviewCard],
        tables: Dict[str, pd.DataFrame],
        resolved_reviews: Dict[str, str],
    ) -> List[ReviewCard]:
        """Keeps resolved AI cleaning cards and re-checks unresolved cards against live working_tables."""
        kept: List[ReviewCard] = []
        for card in cards or []:
            if card.card_id in resolved_reviews:
                kept.append(card)
                continue
            tbl = card.target_table or ""
            df = tables.get(tbl)
            if df is None or df.empty:
                continue

            if card.repair_action == "merge_aliases":
                col = (card.repair_params or {}).get("column")
                alias_map = (card.repair_params or {}).get("alias_map") or {}
                if not col or col not in df.columns or not alias_map:
                    continue
                mask = df[col].notna() & df[col].astype(str).str.strip().isin(alias_map.keys())
                remaining = df.index[mask].tolist()
                if not remaining:
                    continue
                card.flagged_row_ids = remaining[:100]
                kept.append(card)
            elif card.repair_action == "normalize_fx":
                out_col = (card.repair_params or {}).get("output_col")
                amt_col = (card.repair_params or {}).get("amount_col")
                if not amt_col or amt_col not in df.columns or (out_col and out_col in df.columns):
                    continue
                kept.append(card)
            elif card.repair_action == "unpivot_wide":
                val_vars = (card.repair_params or {}).get("value_vars") or []
                if not any(v in df.columns for v in val_vars):
                    continue
                kept.append(card)
            elif card.repair_action == "drop_rows" and (card.repair_params or {}).get("rule_sql"):
                remaining = [
                    idx for idx in ((card.repair_params or {}).get("row_indices") or [])
                    if idx in df.index
                ]
                if not remaining:
                    continue
                card.repair_params["row_indices"] = remaining
                card.flagged_row_ids = remaining[:100]
                kept.append(card)
            else:
                kept.append(card)
        return kept
