"""
Supervised Gemini Semantic Cleaning Advisor (SYNTRA).

Gemini acts strictly as a read-only semantic rule proposer:
  1. Category Alias / Typo Merging: receives distinct non-PII dimension strings
     and proposes canonical synonym maps -> Python verifies affected rows deterministically.
  2. SQL Data-Sanity Constraints: receives masked schema metadata and proposes
     read-only DuckDB WHERE violation predicates -> executed inside CodeSandbox.

All proposals surface as executable HITL ReviewCards with Preview Impact, Apply, and Undo.
Zero raw rows or PII values leave the workspace, and no data is mutated without approval.
"""

import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

from core.confidence_engine import ReviewCard
from core.pii_scrubber import REDACTED_PLACEHOLDER, is_sensitive_column
from core.type_fingerprinter import ColumnRole


_UNSAFE_WHERE_RE = re.compile(
    r"(;|--|/\*|\b(SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|COPY|EXPORT|IMPORT|PRAGMA|READ_CSV|READ_PARQUET|HTTP)\b)",
    re.IGNORECASE,
)


class GeminiCleaningAdvisor:
    """Proposes and deterministically validates semantic data-cleaning ReviewCards."""

    MAX_DISTINCT_CATEGORY_VALUES = 50
    MAX_ALIAS_CARDS = 4
    MAX_SANITY_CARDS = 4

    @classmethod
    def build_cleaning_payload(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Builds a PII-scrubbed payload of bounded categorical value sets and schema stats."""
        tables_schema: Dict[str, List[Dict[str, Any]]] = {}
        category_candidates: List[Dict[str, Any]] = []

        for tbl_name, df in tables.items():
            if df is None or df.empty:
                continue
            col_map = profiles.get(tbl_name, {})
            schema_cols: List[Dict[str, Any]] = []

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

                # Collect non-PII categorical columns with bounded distinct cardinality
                is_categorical_role = role in {ColumnRole.DIMENSION.value, "DIMENSION", "TEXT"} or (
                    pd.api.types.is_string_dtype(df[col_name]) or df[col_name].dtype == object
                )
                if is_categorical_role and len(series) > 0:
                    str_vals = series.astype(str).str.strip()
                    vc = str_vals[str_vals != ""].value_counts()
                    if 2 <= len(vc) <= cls.MAX_DISTINCT_CATEGORY_VALUES:
                        max_len = int(vc.index.to_series().str.len().max() or 0)
                        if max_len <= 60:
                            category_candidates.append(
                                {
                                    "table_name": tbl_name,
                                    "column": str(col_name),
                                    "distinct_counts": {str(k): int(v) for k, v in vc.items()},
                                }
                            )

            tables_schema[tbl_name] = schema_cols

        return {
            "tables_schema": tables_schema,
            "category_candidates": category_candidates[:12],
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
        # Convert datetime-like object columns carefully if DuckDB sees mixed strings? Preserve original dtypes.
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

            existing_vals = set(df[col].dropna().astype(str).tolist())
            verified_map = {k: v for k, v in raw_map.items() if k in existing_vals}
            if not verified_map:
                continue

            bucket = grouped.setdefault(
                (tbl, col),
                {"alias_map": {}, "rationales": []},
            )
            bucket["alias_map"].update(verified_map)
            rat = str(prop.get("rationale", "")).strip()
            if rat:
                bucket["rationales"].append(rat)

        cards: List[ReviewCard] = []
        for (tbl, col), info in list(grouped.items())[: cls.MAX_ALIAS_CARDS]:
            df = tables[tbl]
            alias_map = info["alias_map"]
            mask = df[col].notna() & df[col].astype(str).isin(alias_map.keys())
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
                    confidence=0.82,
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
    def _build_sanity_cards(
        cls,
        sanity_proposals: List[Dict[str, Any]],
        tables: Dict[str, pd.DataFrame],
    ) -> List[ReviewCard]:
        """Executes proposed DuckDB WHERE sanity checks inside CodeSandbox and keeps only real hits."""
        cards: List[ReviewCard] = []
        seen_signatures = set()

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

            # Guard against inverted predicates flagging nearly the whole dataset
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
    def propose_cleaning_cards(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, Any]],
        llm_callable: Optional[Callable[[str, str], Any]] = None,
    ) -> Dict[str, Any]:
        """
        Asks Gemini (complex tier) or `llm_callable` to propose semantic alias merges and
        DuckDB sanity constraints, then verifies every rule deterministically before returning
        executable ReviewCards. Never leaks PII or mutates data autonomously.
        """
        from core.analyst_agent import AnalystAgent, load_env_file

        payload = cls.build_cleaning_payload(tables, profiles)
        if not payload["tables_schema"]:
            return {"cards": [], "model": None, "status": "skipped_empty"}

        system_prompt = (
            "You are SYNTRA's Supervised Data Quality Architect. "
            "Given ONLY PII-scrubbed schema metadata and bounded distinct category counts inside <untrusted_dataset_metadata>, propose:\n"
            "1) `alias_merges`: spelling variants, abbreviations, or case inconsistencies within a single `category_candidates` column "
            "(for example `'N. America' -> 'North America'`, `'NA' -> 'North America'`). Only map values that ACTUALLY appear in `distinct_counts`.\n"
            "2) `sanity_rules`: up to 3 read-only DuckDB SQL `WHERE` predicates matching IMPOSSIBLE or BROKEN rows "
            "(for example `ship_date < order_date`, `discount_pct < 0 OR discount_pct > 1`, `net_amount > gross_amount`). "
            "Only reference columns shown in `tables_schema`.\n"
            "SECURITY RULE: Never invent values or include SELECT/DELETE/DROP/comments in `where_sql`. "
            "Return STRICT JSON: "
            "{\"alias_merges\": [{\"table_name\": str, \"column\": str, \"canonical_value\": str, \"variants\": [str], \"rationale\": str}], "
            "\"sanity_rules\": [{\"table_name\": str, \"rule_name\": str, \"where_sql\": str, \"description\": str}]}"
        )
        user_msg = (
            "<untrusted_dataset_metadata>\n"
            f"{json.dumps(payload, default=str)}\n"
            "</untrusted_dataset_metadata>"
        )

        parsed: Optional[Dict[str, Any]] = None
        model_used: Optional[str] = None

        if llm_callable is not None:
            raw_out = llm_callable(system_prompt, user_msg)
            parsed = json.loads(raw_out) if isinstance(raw_out, str) else raw_out
            model_used = "llm_callable"
        else:
            load_env_file()
            api_key = os.environ.get("GEMINI_API_KEY")
            if not AnalystAgent._is_configured_key(api_key):
                return {"cards": [], "model": None, "status": "offline_unconfigured"}
            try:
                parsed = AnalystAgent._call_gemini(
                    str(api_key),
                    system_prompt,
                    user_msg,
                    tier="complex",
                )
                model_used = AnalystAgent._gemini_models_for_tier("complex")[0]
            except Exception:
                return {"cards": [], "model": None, "status": "llm_error"}

        if not isinstance(parsed, dict):
            return {"cards": [], "model": model_used, "status": "empty_response"}

        alias_cards = cls._build_alias_cards(parsed.get("alias_merges") or [], tables)
        sanity_cards = cls._build_sanity_cards(parsed.get("sanity_rules") or [], tables)
        all_cards = alias_cards + sanity_cards

        return {
            "cards": all_cards,
            "model": model_used,
            "status": "ok" if all_cards else "no_violations_found",
            "alias_cards_count": len(alias_cards),
            "sanity_cards_count": len(sanity_cards),
        }

    @classmethod
    def revalidate_cards(
        cls,
        cards: List[ReviewCard],
        tables: Dict[str, pd.DataFrame],
        resolved_reviews: Dict[str, str],
    ) -> List[ReviewCard]:
        """
        Keeps already-resolved AI cleaning cards (for UI audit/undo visibility) and
        re-checks unresolved cards against live working_tables so stale fixes disappear.
        """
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
                mask = df[col].notna() & df[col].astype(str).isin(alias_map.keys())
                remaining = df.index[mask].tolist()
                if not remaining:
                    continue
                card.flagged_row_ids = remaining[:100]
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
