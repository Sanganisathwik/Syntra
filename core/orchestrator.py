"""
Autonomous AI Data Analyst Orchestrator.
Coordinates zero-prompt discovery, safe cross-tab joins, statistical driver surfacing,
and mutating Human-in-the-Loop (HITL) repair workflows.
"""

import copy
from typing import Dict, List, Any, Optional
import numpy as np
import pandas as pd
from core.spatial_extractor import SpatialExtractor
from core.type_fingerprinter import TypeFingerprinter, ColumnProfile, ColumnRole
from core.semantic_domain import DomainClassifier
from core.kpi_engine import KPIEngine, KPICandidate
from core.relational_graph import RelationalGraph, JoinEdge
from core.confidence_engine import ConfidenceEngine, ReviewCard
from core.schema_memory import SchemaMemory
from core.statistical_core import StatisticalCore
from core.algebraic_discovery import AlgebraicDiscovery
from core.eda_engine import EDAEngine
from core.investigator import AutonomousInvestigator
from core.planner import ExecutionLedger, SyntraPlanner
from core.report_generator import ReportGenerator
from core.visual_grammar import VisualGrammarEngine
from core.prompts import (
    LOADER_ONE_ANALYST_PROMPT,
    LOADER_TWO_BI_TRAINER_PROMPT,
    get_prompt,
)


class AnalysisSession:
    def __init__(
        self,
        raw_tables: Dict[str, pd.DataFrame],
        working_tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        domain: str,
        domain_confidence: float,
        kpis: List[KPICandidate],
        joins: List[JoinEdge],
        confidence_score: float,
        review_cards: List[ReviewCard],
        kitagawa_drivers: Optional[Dict[str, Any]] = None,
        anomalies: Optional[List[Dict[str, Any]]] = None,
        ingest_metadata: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        schema_memory: Optional[SchemaMemory] = None,
        objective: Optional[str] = None,
        autonomy_mode: str = "autonomous_supervised",
        owner_user_id: Optional[str] = None,
    ):
        self.session_id = session_id or "default"
        self.owner_user_id: Optional[str] = owner_user_id
        self.raw_tables: Dict[str, pd.DataFrame] = {k: v.copy(deep=True) for k, v in raw_tables.items()}
        self.working_tables: Dict[str, pd.DataFrame] = working_tables
        self.profiles = profiles
        self.domain = domain
        self.domain_confidence = domain_confidence
        self.kpis = kpis
        self.joins = joins
        self.confidence_score = confidence_score
        self.review_cards = review_cards
        self.resolved_reviews: Dict[str, str] = {}
        self.kitagawa_drivers: Dict[str, Any] = kitagawa_drivers or {}
        self.anomalies: List[Dict[str, Any]] = anomalies or []
        self.ingest_metadata: Dict[str, Any] = ingest_metadata or {}
        self.schema_memory: Optional[SchemaMemory] = schema_memory
        self.schema_signature: str = SchemaMemory.compute_schema_signature(self.raw_tables)
        self.objective: str = (objective or "").strip() or SyntraPlanner.DEFAULT_OBJECTIVE
        self.autonomy_mode: str = autonomy_mode
        self.execution_ledger: ExecutionLedger = ExecutionLedger()
        self.dataset_versions: List[Dict[str, Any]] = []
        self.column_overrides: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.custom_kpis: List[Dict[str, Any]] = []
        self.ai_proposals: Dict[str, Any] = {}
        self.ai_cleaning_cards: List[ReviewCard] = []
        self.ai_cleaning_meta: Dict[str, Any] = {}
        self.last_repair_diff: Optional[Dict[str, Any]] = None
        self.applied_filters: Dict[str, List[str]] = {}
        self.applied_date_range: Dict[str, Optional[str]] = {}
        self.plan: Dict[str, Any] = {}
        self.eda_summary: Dict[str, Any] = {}
        self.investigation: Dict[str, Any] = {}
        self.report: Dict[str, Any] = {}
        self.loader_one_prompt = LOADER_ONE_ANALYST_PROMPT
        self.loader_two_prompt = LOADER_TWO_BI_TRAINER_PROMPT
        self.active_role: str = "loader_one"

    def get_active_prompt(self) -> str:
        return get_prompt(self.active_role)

    @property
    def tables(self) -> Dict[str, pd.DataFrame]:
        """Alias to live working_tables for backward compatibility."""
        return self.working_tables

    def is_autonomous(self) -> bool:
        unresolved = [c for c in self.review_cards if c.card_id not in self.resolved_reviews]
        return self.confidence_score >= ConfidenceEngine.AUTONOMOUS_THRESHOLD and len(unresolved) == 0

    @staticmethod
    def _apply_mutation_to_tables(
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        card: ReviewCard,
        choice_id: str,
    ) -> None:
        """Applies a single HITL repair choice in-place on `tables`."""
        target_tbl = card.target_table
        params = card.repair_params or {}
        if not (target_tbl and target_tbl in tables):
            return

        df = tables[target_tbl].copy()

        if choice_id == "drop_rows":
            row_indices = [idx for idx in params.get("row_indices", []) if idx in df.index]
            if row_indices:
                df = df.drop(index=row_indices).reset_index(drop=True)
            elif card.flagged_row_ids:
                id_col = df.columns[0]
                df = df[~df[id_col].astype(str).isin([str(x) for x in card.flagged_row_ids])].reset_index(drop=True)
            tables[target_tbl] = df

        elif choice_id == "recompute_formula":
            row_indices = [idx for idx in params.get("row_indices", []) if idx in df.index]
            target_col = params.get("target_col")
            u_col = params.get("units_col")
            p_col = params.get("price_col")
            d_col = params.get("discount_col")
            if target_col and u_col and p_col and row_indices:
                units = pd.to_numeric(df.loc[row_indices, u_col], errors="coerce").fillna(0)
                price = pd.to_numeric(df.loc[row_indices, p_col], errors="coerce").fillna(0)
                disc = pd.to_numeric(df.loc[row_indices, d_col], errors="coerce").fillna(0) if d_col and d_col in df.columns else 0.0
                df.loc[row_indices, target_col] = units * price * (1.0 - disc)
            tables[target_tbl] = df

        elif choice_id == "recompute_algebraic":
            row_indices = [idx for idx in params.get("row_indices", []) if idx in df.index]
            target_col = params.get("target_col")
            lhs_cols = params.get("lhs_cols") or []
            op = params.get("op")
            if target_col and len(lhs_cols) == 2 and row_indices:
                a = pd.to_numeric(df.loc[row_indices, lhs_cols[0]], errors="coerce").fillna(0)
                b = pd.to_numeric(df.loc[row_indices, lhs_cols[1]], errors="coerce").fillna(0)
                if op == "MUL":
                    df.loc[row_indices, target_col] = a * b
                elif op == "ADD":
                    df.loc[row_indices, target_col] = a + b
            tables[target_tbl] = df

        elif choice_id == "impute_zero":
            cols_to_fill = params.get("missing_cols") or ([params["column"]] if params.get("column") else [])
            for col in cols_to_fill:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
            tables[target_tbl] = df

        elif choice_id == "drop_nulls":
            col = params.get("column")
            if col and col in df.columns:
                df = df.dropna(subset=[col]).reset_index(drop=True)
                tables[target_tbl] = df

        elif choice_id in ("day_first", "month_first"):
            col = params.get("column")
            if col and col in df.columns:
                if choice_id == "day_first":
                    def _swap_dm(val: Any) -> Any:
                        if pd.isna(val):
                            return val
                        ts = pd.to_datetime(val, errors="coerce")
                        if pd.isna(ts):
                            return val
                        if ts.day <= 12:
                            try:
                                return ts.replace(month=ts.day, day=ts.month)
                            except ValueError:
                                return ts
                        return ts

                    df[col] = pd.to_datetime(df[col].apply(_swap_dm), errors="coerce")
                if hasattr(df, "attrs") and "ambiguous_dates" in df.attrs:
                    df.attrs["ambiguous_dates"].pop(col, None)
                tables[target_tbl] = df

        elif choice_id == "pre_aggregate_join":
            from_tbl = params.get("from_table")
            from_col = params.get("from_col")
            to_tbl = params.get("to_table")
            to_col = params.get("to_col")
            if from_tbl in tables and to_tbl in tables:
                df_left = tables[from_tbl]
                df_right = tables[to_tbl]
                agg_dict = {}
                for c in df_right.columns:
                    if c == to_col:
                        continue
                    if pd.api.types.is_numeric_dtype(df_right[c]):
                        agg_dict[c] = "sum"
                    else:
                        agg_dict[c] = "first"
                if agg_dict:
                    df_right_agg = df_right.groupby(to_col, as_index=False).agg(agg_dict)
                    inv_metrics = [
                        c for c, p in profiles.get(from_tbl, {}).items()
                        if p.role == ColumnRole.ADDITIVE_METRIC
                    ]
                    merged, passed, _ = RelationalGraph.execute_safe_join(
                        df_left=df_left,
                        df_right=df_right_agg,
                        left_on=from_col,
                        right_on=to_col,
                        invariant_metrics=inv_metrics,
                    )
                    if passed:
                        tables[from_tbl] = merged

        elif choice_id == "merge_aliases":
            col = params.get("column")
            alias_map = params.get("alias_map") or {}
            if target_tbl and target_tbl in tables and col and alias_map:
                df = tables[target_tbl].copy()
                if col in df.columns:
                    non_null = df[col].notna()
                    series = df[col].astype(object)
                    series.loc[non_null] = series.loc[non_null].astype(str).str.strip().map(lambda x: alias_map.get(x, x))
                    df[col] = series
                    tables[target_tbl] = df

        elif choice_id == "normalize_fx":
            amt_col = params.get("amount_col")
            curr_col = params.get("currency_col")
            rate_map = params.get("rate_map") or {}
            out_col = params.get("output_col")
            if target_tbl and target_tbl in tables and amt_col and curr_col and rate_map and out_col:
                df = tables[target_tbl].copy()
                if amt_col in df.columns and curr_col in df.columns:
                    amt = pd.to_numeric(df[amt_col], errors="coerce")
                    rates = df[curr_col].astype(str).str.strip().str.upper().map(rate_map)
                    rates = pd.to_numeric(rates, errors="coerce").replace(0, pd.NA)
                    df[out_col] = (amt / rates).round(2)
                    tables[target_tbl] = df

        elif choice_id == "unpivot_wide":
            id_vars = [c for c in (params.get("id_vars") or []) if c in tables.get(target_tbl, pd.DataFrame()).columns]
            value_vars = [c for c in (params.get("value_vars") or []) if c in tables.get(target_tbl, pd.DataFrame()).columns]
            var_name = params.get("var_name") or "Period_Date"
            value_name = params.get("value_name") or "Amount_Local"
            if target_tbl and target_tbl in tables and value_vars:
                df = tables[target_tbl].copy()
                melted = pd.melt(
                    df,
                    id_vars=id_vars,
                    value_vars=value_vars,
                    var_name=var_name,
                    value_name=value_name,
                )
                melted[value_name] = pd.to_numeric(melted[value_name], errors="coerce")
                try:
                    parsed_period = pd.to_datetime(melted[var_name], format="%b-%y", errors="coerce")
                    if parsed_period.notna().sum() >= max(1, len(melted) // 2):
                        melted[var_name] = parsed_period
                except Exception:
                    pass
                tables[target_tbl] = melted.reset_index(drop=True)

        elif choice_id == "normalize_booleans":
            col = params.get("column")
            if col and col in df.columns:
                truthy = {"yes", "y", "true", "t", "1", "1.0"}
                falsy = {"no", "n", "false", "f", "0", "0.0"}
                def _norm_bool(v: Any) -> Any:
                    if pd.isna(v):
                        return v
                    s = str(v).strip().lower()
                    if s in truthy:
                        return "Yes"
                    if s in falsy:
                        return "No"
                    return str(v).strip()
                df[col] = df[col].map(_norm_bool)
                tables[target_tbl] = df

        elif choice_id == "normalize_casing":
            col = params.get("column")
            if col and col in df.columns:
                non_null = df[col].dropna().astype(str).str.strip()
                if not non_null.empty:
                    # Pick most common existing form, preferring Title Case if tied
                    canonical_map: Dict[str, str] = {}
                    for lower_val, grp in non_null.groupby(non_null.str.lower()):
                        counts = grp.value_counts()
                        best = counts.index[0]
                        if best.islower() or best.isupper():
                            best = str(lower_val).title()
                        canonical_map[str(lower_val)] = best
                    mask = df[col].notna()
                    s_obj = df[col].astype(object)
                    s_obj.loc[mask] = s_obj.loc[mask].astype(str).str.strip().str.lower().map(lambda k: canonical_map.get(k, k))
                    df[col] = s_obj
                tables[target_tbl] = df

        elif choice_id == "clean_sentinels":
            cols = params.get("columns") or []
            sentinels = {"none", "--", "n/a", "na", "null", "-", "nil", "nan"}
            for col in cols:
                if col in df.columns:
                    df[col] = df[col].map(
                        lambda v: pd.NA if (pd.notna(v) and str(v).strip().lower() in sentinels) else v
                    )
            tables[target_tbl] = df

        elif choice_id == "deduplicate_keep_first":
            col = params.get("column")
            if col and col in df.columns:
                df = df.drop_duplicates(subset=[col], keep="first").reset_index(drop=True)
                tables[target_tbl] = df

        elif choice_id == "quarantine_future_dates":
            col = params.get("column")
            if col and col in df.columns:
                now_cutoff = pd.Timestamp.utcnow().tz_localize(None) + pd.Timedelta(days=1)
                parsed_dt = pd.to_datetime(df[col], errors="coerce")
                df = df[~(parsed_dt.notna() & (parsed_dt > now_cutoff))].reset_index(drop=True)
                tables[target_tbl] = df
            else:
                row_indices = [idx for idx in params.get("row_indices", []) if idx in df.index]
                if row_indices:
                    df = df.drop(index=row_indices).reset_index(drop=True)
                    tables[target_tbl] = df

        elif choice_id == "quarantine_temporal_logic":
            s_col = params.get("start_col")
            e_col = params.get("end_col")
            if s_col and e_col and s_col in df.columns and e_col in df.columns:
                s_dt = pd.to_datetime(df[s_col], errors="coerce")
                e_dt = pd.to_datetime(df[e_col], errors="coerce")
                bad_t = s_dt.notna() & e_dt.notna() & (e_dt < s_dt)
                df = df[~bad_t].reset_index(drop=True)
                tables[target_tbl] = df
            else:
                row_indices = [idx for idx in params.get("row_indices", []) if idx in df.index]
                if row_indices:
                    df = df.drop(index=row_indices).reset_index(drop=True)
                    tables[target_tbl] = df

        elif choice_id == "null_invalid_end_dates":
            s_col = params.get("start_col")
            e_col = params.get("end_col")
            if s_col and e_col and s_col in df.columns and e_col in df.columns:
                s_dt = pd.to_datetime(df[s_col], errors="coerce")
                e_dt = pd.to_datetime(df[e_col], errors="coerce")
                bad_t = s_dt.notna() & e_dt.notna() & (e_dt < s_dt)
                df.loc[bad_t, e_col] = pd.NaT
                tables[target_tbl] = df

        elif choice_id == "reconcile_range_violations":
            col = params.get("column")
            mode = params.get("mode", "abs")
            if col and col in df.columns:
                nums = pd.to_numeric(df[col], errors="coerce")
                if mode == "clamp_0_100":
                    mask = nums.notna() & ((nums < 0) | (nums > 100))
                    df.loc[mask, col] = nums.loc[mask].clip(lower=0.0, upper=100.0)
                else:
                    mask = nums.notna() & (nums < 0)
                    df.loc[mask, col] = nums.loc[mask].abs()
                tables[target_tbl] = df

        elif choice_id == "quarantine_scale_outliers":
            col = params.get("column")
            med_val = params.get("median_val")
            if col and col in df.columns and med_val is not None:
                nums = pd.to_numeric(df[col], errors="coerce")
                med_f = float(med_val)
                if med_f > 0:
                    mask = nums.notna() & (nums > med_f * 25.0)
                    df.loc[mask, col] = med_f
                    tables[target_tbl] = df

        elif choice_id == "quarantine_near_dups":
            sub_cols = [c for c in (params.get("subset_cols") or []) if c in df.columns]
            if sub_cols:
                valid_sub = df[sub_cols].notna().all(axis=1)
                dup_m = valid_sub & df.duplicated(subset=sub_cols, keep="first")
                df = df[~dup_m].reset_index(drop=True)
                tables[target_tbl] = df

        elif choice_id == "inner_join":
            from_tbl = params.get("from_table")
            from_col = params.get("from_col")
            to_tbl = params.get("to_table")
            to_col = params.get("to_col")
            if from_tbl in tables and to_tbl in tables:
                df_left = tables[from_tbl]
                df_right = tables[to_tbl]
                merged = pd.merge(
                    df_left,
                    df_right,
                    left_on=from_col,
                    right_on=to_col,
                    how="inner",
                    suffixes=("", "_joined"),
                )
                tables[from_tbl] = merged

    def preview_review_resolution(self, card_id: str, choice_id: str) -> Optional[Dict[str, Any]]:
        """Simulates a HITL repair without mutating live working_tables and returns before/after diffs."""
        card = next((c for c in self.review_cards if c.card_id == card_id), None)
        if card is None:
            return None

        sim_tables = {k: v.copy(deep=True) for k, v in self.working_tables.items()}
        self._apply_mutation_to_tables(sim_tables, self.profiles, card, choice_id)

        target_tbl = card.target_table or next(iter(self.working_tables.keys()), "")
        before_df = self.working_tables.get(target_tbl, pd.DataFrame())
        after_df = sim_tables.get(target_tbl, pd.DataFrame())

        primary_kpi = next((k for k in self.kpis if k.role == "NORTH_STAR"), self.kpis[0] if self.kpis else None)
        kpi_before = None
        kpi_after = None
        kpi_name = primary_kpi.display_name if primary_kpi else None
        if primary_kpi and primary_kpi.table_name in self.working_tables:
            b_cards = VisualGrammarEngine.build_scorecards(self.working_tables, [primary_kpi], self.profiles)
            a_cards = VisualGrammarEngine.build_scorecards(sim_tables, [primary_kpi], self.profiles)
            kpi_before = b_cards[0]["value_formatted"] if b_cards else None
            kpi_after = a_cards[0]["value_formatted"] if a_cards else None

        return {
            "card_id": card_id,
            "choice_id": choice_id,
            "target_table": target_tbl,
            "rows_before": int(len(before_df)),
            "rows_after": int(len(after_df)),
            "row_delta": int(len(after_df) - len(before_df)),
            "nulls_before": int(before_df.isna().sum().sum()) if not before_df.empty else 0,
            "nulls_after": int(after_df.isna().sum().sum()) if not after_df.empty else 0,
            "kpi_name": kpi_name,
            "kpi_before": kpi_before,
            "kpi_after": kpi_after,
        }

    def _snapshot_metrics(self, target_tbl: Optional[str]) -> Dict[str, Any]:
        from core.visual_grammar import VisualGrammarEngine

        df = self.working_tables.get(target_tbl or "", pd.DataFrame()) if target_tbl else pd.DataFrame()
        if df.empty and self.working_tables:
            df = next(iter(self.working_tables.values()))
        cards = VisualGrammarEngine.build_scorecards(self.working_tables, self.kpis, self.profiles)
        fmt_lookup = {k.name: str(k.format_type).lower() for k in self.kpis}
        return {
            "confidence_pct": round(float(self.confidence_score) * 100),
            "rows": int(sum(len(t) for t in self.working_tables.values())),
            "nulls": int(df.isna().sum().sum()) if not df.empty else 0,
            "kpis": {
                c["kpi_name"]: {
                    "name": c["display_name"],
                    "format_type": fmt_lookup.get(c["kpi_name"], "number"),
                    "formatted": c["value_formatted"],
                    "raw": float(c["value_raw"]),
                }
                for c in cards[:4]
            },
        }

    @staticmethod
    def _build_repair_diff(
        before: Dict[str, Any],
        after: Dict[str, Any],
        card_id: str,
        card_title: str,
        choice_id: str,
        target_table: Optional[str],
        action_type: str,
    ) -> Dict[str, Any]:
        from datetime import datetime, timezone

        kpi_diffs = []
        for kname, binfo in before["kpis"].items():
            ainfo = after["kpis"].get(kname)
            if ainfo and (abs(binfo["raw"] - ainfo["raw"]) > 1e-6 or binfo["formatted"] != ainfo["formatted"]):
                delta = round(ainfo["raw"] - binfo["raw"], 2)
                delta_pct = round((delta / binfo["raw"]) * 100.0, 2) if abs(binfo["raw"]) > 1e-9 else None
                kpi_diffs.append({
                    "name": binfo["name"],
                    "format_type": binfo.get("format_type", "number"),
                    "before": round(float(binfo["raw"]), 2),
                    "after": round(float(ainfo["raw"]), 2),
                    "delta": delta,
                    "delta_pct": delta_pct,
                })
        return {
            "action_type": action_type,
            "card_id": card_id,
            "card_title": card_title,
            "action_label": choice_id,
            "choice_id": choice_id,
            "target_table": target_table or "",
            "confidence_before_pct": before["confidence_pct"],
            "confidence_after_pct": after["confidence_pct"],
            "confidence_delta_pct": after["confidence_pct"] - before["confidence_pct"],
            "rows_before": before["rows"],
            "rows_after": after["rows"],
            "row_delta": after["rows"] - before["rows"],
            "nulls_before": before["nulls"],
            "nulls_after": after["nulls"],
            "kpi_diffs": kpi_diffs[:3],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def undo_last_repair(self) -> bool:
        """Restores the most recent dataset snapshot and recomputes session metrics."""
        if not self.dataset_versions:
            return False
        snap = self.dataset_versions.pop()
        card_id = snap.get("card_id", "")
        choice_id = snap.get("choice_id", "")
        card = next((c for c in self.review_cards if c.card_id == card_id), None)
        target_tbl = card.target_table if card else next(iter(self.working_tables.keys()), "")
        before = self._snapshot_metrics(target_tbl)

        self.working_tables = {k: v.copy(deep=True) for k, v in snap["tables_snapshot"].items()}
        self.resolved_reviews = dict(snap["resolved_reviews_snapshot"])
        if card_id in ("batch_auto_clean_safe", "batch_repair_all"):
            self.ingest_metadata.pop("auto_cleaned_checks", None)
        self.execution_ledger.record(
            step_id="stage_2_quality",
            action="undo_repair",
            engine="Orchestrator",
            autonomy_level="SUPERVISED",
            summary=f"Reverted repair '{card_id}' ({choice_id}).",
        )
        Orchestrator.recompute_session(self)
        after = self._snapshot_metrics(target_tbl)
        reverted_title = (
            "Auto-cleaned formatting batch"
            if card_id == "batch_auto_clean_safe"
            else ("All autonomous data repairs" if card_id == "batch_repair_all" else (card.title if card else card_id))
        )
        self.last_repair_diff = self._build_repair_diff(
            before, after, card_id, reverted_title, choice_id, target_tbl, "reverted"
        )
        return True

    _SAFE_FORMATTING_ACTIONS = ("normalize_casing", "normalize_booleans", "clean_sentinels")

    def apply_safe_formatting_repairs(self) -> List[str]:
        """
        Applies all low-risk formatting normalizations (mixed-case categories, boolean synonyms,
        sentinel null strings) in one atomic Undo snapshot without touching high-stakes anomalies.
        """
        safe_cards = [
            c for c in self.review_cards
            if c.card_id not in self.resolved_reviews
            and c.repair_action in self._SAFE_FORMATTING_ACTIONS
        ]
        if not safe_cards:
            return []

        primary_tbl = safe_cards[0].target_table or next(iter(self.working_tables.keys()), "")
        before = self._snapshot_metrics(primary_tbl)

        self.dataset_versions.append({
            "card_id": "batch_auto_clean_safe",
            "choice_id": "auto_clean_safe",
            "tables_snapshot": {k: v.copy(deep=True) for k, v in self.working_tables.items()},
            "resolved_reviews_snapshot": dict(self.resolved_reviews),
        })

        applied_titles: List[str] = []
        for card in safe_cards:
            choice_id = card.repair_action
            self.resolved_reviews[card.card_id] = choice_id
            self._apply_mutation_to_tables(self.working_tables, self.profiles, card, choice_id)
            applied_titles.append(card.title)
            if self.schema_memory is not None:
                self.schema_memory.record_resolution(
                    schema_signature=self.schema_signature,
                    table_name=card.target_table or "",
                    card_id=card.card_id,
                    category=card.category,
                    repair_action=card.repair_action,
                    chosen_option=choice_id,
                    repair_params=card.repair_params or {},
                    owner_scope=getattr(self, "owner_user_id", None) or "global",
                )

        self.ingest_metadata["auto_cleaned_checks"] = applied_titles
        self.execution_ledger.record(
            step_id="stage_2_quality",
            action="apply_safe_formatting_batch",
            engine="ConfidenceEngine + Orchestrator",
            autonomy_level="AUTO_SAFE",
            summary=f"Auto-cleaned {len(applied_titles)} low-risk formatting issue(s) with single Undo snapshot.",
            details={"applied": applied_titles},
        )
        Orchestrator.recompute_session(self)
        after = self._snapshot_metrics(primary_tbl)
        self.last_repair_diff = self._build_repair_diff(
            before,
            after,
            "batch_auto_clean_safe",
            f"Auto-cleaned {len(applied_titles)} formatting issue(s)",
            "auto_clean_safe",
            primary_tbl,
            "applied",
        )
        return applied_titles

    _REPAIR_STAGE_ORDER = {
        "unpivot_wide": 0,
        "month_first": 0,
        "day_first": 0,
        "clean_sentinels": 1,
        "normalize_booleans": 1,
        "normalize_casing": 1,
        "merge_aliases": 1,
        "normalize_fx": 2,
        "reconcile_range_violations": 2,
        "quarantine_scale_outliers": 2,
        "quarantine_future_dates": 3,
        "quarantine_temporal_logic": 3,
        "deduplicate_keep_first": 3,
        "quarantine_near_dups": 3,
        "recompute_formula": 4,
        "recompute_algebraic": 4,
        "impute_zero": 4,
        "drop_nulls": 4,
        "drop_rows": 4,
        "pre_aggregate_join": 4,
    }

    def apply_all_repairs(self, policy: str = "all_recommended") -> List[str]:
        """
        Dependency-ordered autonomous self-healing engine:
        executes all open data sanity checks in topological order under a single atomic
        Undo checkpoint, re-evaluating fresh row indices after structural/row-dropping steps.
        """
        if policy == "safe_only":
            return self.apply_safe_formatting_repairs()

        unresolved = [c for c in self.review_cards if c.card_id not in self.resolved_reviews]
        if not unresolved:
            return []

        primary_tbl = unresolved[0].target_table or next(iter(self.working_tables.keys()), "")
        before = self._snapshot_metrics(primary_tbl)

        self.dataset_versions.append({
            "card_id": "batch_repair_all",
            "choice_id": "repair_all",
            "tables_snapshot": {k: v.copy(deep=True) for k, v in self.working_tables.items()},
            "resolved_reviews_snapshot": dict(self.resolved_reviews),
        })

        applied_titles: List[str] = []
        max_steps = 25
        for _ in range(max_steps):
            current_unresolved = [c for c in self.review_cards if c.card_id not in self.resolved_reviews]
            if not current_unresolved:
                break
            current_unresolved.sort(
                key=lambda c: self._REPAIR_STAGE_ORDER.get(c.default_choice or c.repair_action or "", 5)
            )
            card = current_unresolved[0]
            choice_id = card.default_choice or card.repair_action or "keep_raw"
            if choice_id == "keep_raw" and card.options:
                non_keep = next((o["id"] for o in card.options if o.get("id") != "keep_raw"), None)
                if non_keep:
                    choice_id = non_keep

            self.resolved_reviews[card.card_id] = choice_id
            self._apply_mutation_to_tables(self.working_tables, self.profiles, card, choice_id)
            applied_titles.append(card.title)
            self.execution_ledger.record(
                step_id="stage_2_quality",
                action="repair_all_step",
                engine="ConfidenceEngine + Orchestrator",
                autonomy_level="AUTONOMOUS_BATCH",
                summary=f"Resolved '{card.title}' via '{choice_id}'.",
                details={"card_id": card.card_id, "target_table": card.target_table},
            )
            if self.schema_memory is not None:
                self.schema_memory.record_resolution(
                    schema_signature=self.schema_signature,
                    table_name=card.target_table or "",
                    card_id=card.card_id,
                    category=card.category,
                    repair_action=card.repair_action,
                    chosen_option=choice_id,
                    repair_params=card.repair_params or {},
                    owner_scope=getattr(self, "owner_user_id", None) or "global",
                )

            # Re-profile working tables & refresh cards so row indices and downstream invariants stay accurate
            fresh_profs = {
                t: TypeFingerprinter.profile_dataframe(tdf, table_name=t)
                for t, tdf in self.working_tables.items()
            }
            fresh_joins = RelationalGraph.discover_joins(self.working_tables, fresh_profs)
            fresh_kpis = KPIEngine.discover_kpis(fresh_profs, domain=self.domain)
            _, fresh_cards = ConfidenceEngine.evaluate(
                tables_count=len(self.working_tables),
                profiles=fresh_profs,
                joins=fresh_joins,
                kpis=fresh_kpis,
                domain_confidence=self.domain_confidence,
                tables=self.working_tables,
                ingest_metadata=None,
            )
            self.profiles = fresh_profs
            existing_ai = getattr(self, "ai_cleaning_cards", None) or []
            if existing_ai:
                from core.gemini_cleaning_advisor import GeminiCleaningAdvisor

                surviving_ai = GeminiCleaningAdvisor.revalidate_cards(
                    existing_ai,
                    self.working_tables,
                    self.resolved_reviews,
                )
                self.ai_cleaning_cards = surviving_ai
                seen_f = {c.card_id for c in fresh_cards}
                for ac in surviving_ai:
                    if ac.card_id not in seen_f:
                        fresh_cards.append(ac)
                        seen_f.add(ac.card_id)
            self.review_cards = fresh_cards

        Orchestrator.recompute_session(self)
        after = self._snapshot_metrics(primary_tbl)
        self.last_repair_diff = self._build_repair_diff(
            before,
            after,
            "batch_repair_all",
            f"Repaired {len(applied_titles)} data issue(s) end-to-end",
            "repair_all",
            primary_tbl,
            "applied",
        )
        return applied_titles

    def apply_review_resolution(self, card_id: str, choice_id: str) -> bool:
        """
        Snapshots working_tables for Undo, applies the selected repair action,
        and re-runs KPIEngine, StatisticalCore, EDAEngine, Investigator, and ConfidenceEngine.
        """
        card = next((c for c in self.review_cards if c.card_id == card_id), None)
        if card is None:
            return False

        target_tbl = card.target_table
        before = self._snapshot_metrics(target_tbl)

        self.dataset_versions.append({
            "card_id": card_id,
            "choice_id": choice_id,
            "tables_snapshot": {k: v.copy(deep=True) for k, v in self.working_tables.items()},
            "resolved_reviews_snapshot": dict(self.resolved_reviews),
        })

        self.resolved_reviews[card_id] = choice_id
        params = card.repair_params or {}

        # 1. Execute mutation on working_tables
        self._apply_mutation_to_tables(self.working_tables, self.profiles, card, choice_id)
        self.execution_ledger.record(
            step_id="stage_2_quality",
            action="apply_repair",
            engine="ConfidenceEngine + Orchestrator",
            autonomy_level="SUPERVISED",
            summary=f"Approved '{choice_id}' on '{card.title}'",
            details={"card_id": card_id, "target_table": target_tbl},
        )

        # 2. Persist learned resolution to SchemaMemory (Phase 2) if attached
        if self.schema_memory is not None:
            self.schema_memory.record_resolution(
                schema_signature=self.schema_signature,
                table_name=target_tbl or "",
                card_id=card_id,
                category=card.category,
                repair_action=card.repair_action,
                chosen_option=choice_id,
                repair_params=params,
                owner_scope=getattr(self, "owner_user_id", None) or "global",
            )

        # 3. Recompute profiles, KPIs, statistical drivers, and confidence on updated working_tables
        Orchestrator.recompute_session(self, override_north_star=choice_id if card.repair_action == "select_north_star" else None)
        after = self._snapshot_metrics(target_tbl)
        self.last_repair_diff = self._build_repair_diff(
            before, after, card_id, card.title, choice_id, target_tbl, "applied"
        )
        return True


class Orchestrator:
    @classmethod
    def ingest_and_analyze(
        cls,
        raw_tabs: Dict[str, List[List[Any]]],
        ingest_metadata: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        schema_memory: Optional[SchemaMemory] = None,
        auto_apply_learned: bool = False,
        objective: Optional[str] = None,
        autonomy_mode: str = "autonomous_supervised",
    ) -> AnalysisSession:
        """
        Zero-Prompt Ingestion and Holistic Multi-Tab Intelligence.
        Accepts raw grid data for N sheets, discovers islands, profiles schemas,
        executes safe 1:1 / N:1 joins, surfaces statistical drivers, and evaluates uncertainty.
        """
        extracted_tables: Dict[str, pd.DataFrame] = {}

        # 1. Spatial Island Extraction
        for tab_name, grid in raw_tabs.items():
            islands = SpatialExtractor.parse_raw_sheet_grid(grid, tab_name=tab_name)
            for island in islands:
                extracted_tables[island.name] = island.df

        raw_tables_copy = {k: v.copy(deep=True) for k, v in extracted_tables.items()}
        working_tables = {k: v.copy(deep=True) for k, v in extracted_tables.items()}

        # 2. Initial profiling & safe cross-tab join discovery
        initial_profiles: Dict[str, Dict[str, ColumnProfile]] = {
            tbl_name: TypeFingerprinter.profile_dataframe(df, table_name=tbl_name)
            for tbl_name, df in working_tables.items()
        }
        joins = RelationalGraph.discover_joins(working_tables, initial_profiles)

        # 3. Execute safe 1:1 and N:1 joins automatically (>= 0.85 confidence)
        cls._execute_safe_auto_joins(working_tables, initial_profiles, joins)

        session = AnalysisSession(
            raw_tables=raw_tables_copy,
            working_tables=working_tables,
            profiles=initial_profiles,
            domain="GENERAL_ANALYTICS",
            domain_confidence=0.5,
            kpis=[],
            joins=joins,
            confidence_score=0.5,
            review_cards=[],
            ingest_metadata=ingest_metadata or {},
            session_id=session_id,
            schema_memory=schema_memory,
            objective=objective,
            autonomy_mode=autonomy_mode,
        )

        cls.recompute_session(session)
        if schema_memory is not None:
            cls.apply_learned_contracts(session, auto_apply=auto_apply_learned)
        cls.populate_ai_proposals(session)
        cls.populate_cleaning_proposals(session)
        return session

    @classmethod
    def populate_cleaning_proposals(
        cls,
        session: AnalysisSession,
        llm_callable: Optional[Any] = None,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Supervised Gemini Semantic Cleaning Assistant:
        - Proposes category alias merges and DuckDB WHERE sanity constraints (zero PII).
        - Verifies every match deterministically and surfaces executable ReviewCards for HITL approval.
        """
        if getattr(session, "ai_cleaning_meta", None) and not force:
            return session.ai_cleaning_meta
        try:
            from core.gemini_cleaning_advisor import GeminiCleaningAdvisor

            res = GeminiCleaningAdvisor.propose_cleaning_cards(
                tables=session.working_tables,
                profiles=session.profiles,
                llm_callable=llm_callable,
            )
            if not res:
                return None

            session.ai_cleaning_meta = {
                k: v for k, v in res.items() if k != "cards"
            }
            new_cards = res.get("cards") or []
            if new_cards:
                existing_by_id = {c.card_id: c for c in (session.ai_cleaning_cards or [])}
                for card in new_cards:
                    existing_by_id[card.card_id] = card
                session.ai_cleaning_cards = list(existing_by_id.values())
                cls.recompute_session(session)
                session.execution_ledger.record(
                    step_id="stage_2_ai_cleaning",
                    action="propose_semantic_cleaning",
                    engine=f"GeminiCleaningAdvisor ({res.get('model', 'gemini')})",
                    autonomy_level="SUPERVISED",
                    summary=(
                        f"Proposed {len(new_cards)} verified HITL cleaning card(s) "
                        f"({res.get('alias_cards_count', 0)} alias, {res.get('fx_cards_count', 0)} FX, "
                        f"{res.get('unpivot_cards_count', 0)} unpivot, {res.get('sanity_cards_count', 0)} SQL sanity)."
                    ),
                )
            return res
        except Exception:
            return None

    @classmethod
    def populate_ai_proposals(
        cls,
        session: AnalysisSession,
        llm_callable: Optional[Any] = None,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Supervised Analytics Stage Assistant: calls Gemini with schema-only metadata
        to propose custom KPIs and business-friendly chart/brand titles without mutating KPIs automatically.
        """
        if session.ai_proposals and not force:
            return session.ai_proposals
        try:
            from core.gemini_analytics_advisor import GeminiAnalyticsAdvisor
            from core.visual_grammar import VisualGrammarEngine

            raw_spec = VisualGrammarEngine.build_dashboard_spec(session)
            chart_dicts = [c.model_dump() for c in raw_spec.charts]
            proposals = GeminiAnalyticsAdvisor.propose(
                domain=session.domain,
                objective=session.objective,
                profiles=session.profiles,
                kpis=session.kpis,
                charts=chart_dicts,
                llm_callable=llm_callable,
            )
            if proposals:
                session.ai_proposals = proposals
                n_kpis = len(proposals.get("kpi_proposals") or [])
                n_titles = len(proposals.get("chart_title_proposals") or {})
                session.execution_ledger.record(
                    step_id="stage_4_ai_proposals",
                    action="propose_analytics_enhancements",
                    engine=f"GeminiAnalyticsAdvisor ({proposals.get('model', 'gemini')})",
                    autonomy_level="SUPERVISED",
                    summary=f"Proposed {n_kpis} domain KPI(s) and {n_titles} chart title refinement(s) awaiting user approval.",
                )
            return proposals
        except Exception:
            return None

    @classmethod
    def apply_ai_proposal(
        cls,
        session: AnalysisSession,
        proposal_type: str,
        proposal_id: Optional[str] = None,
        approve: bool = True,
    ) -> bool:
        """Executes human-approved Gemini KPI or chart-title proposals deterministically."""
        proposals = getattr(session, "ai_proposals", None) or {}
        if not proposals:
            return False

        if proposal_type == "kpi" and proposal_id:
            target = next(
                (p for p in (proposals.get("kpi_proposals") or []) if p.get("proposal_id") == proposal_id),
                None,
            )
            if target is None:
                return False
            if approve:
                target["status"] = "approved"
                custom_kpi = {
                    "name": target["name"],
                    "display_name": target["display_name"],
                    "table_name": target["table_name"],
                    "formula_expr": target["formula_expr"],
                    "source_columns": target["source_columns"],
                    "format_type": target.get("format_type", "NUMBER"),
                }
                session.custom_kpis = [k for k in session.custom_kpis if k["name"] != custom_kpi["name"]]
                session.custom_kpis.append(custom_kpi)
                session.execution_ledger.record(
                    step_id="stage_4_ai_proposals",
                    action="approve_gemini_kpi",
                    engine="Orchestrator + KPIEngine",
                    autonomy_level="SUPERVISED",
                    sql_or_formula=target["formula_expr"],
                    summary=f"Approved Gemini KPI '{target['display_name']}' ({target['formula_expr']}).",
                )
                cls.recompute_session(session)
            else:
                target["status"] = "rejected"
                session.execution_ledger.record(
                    step_id="stage_4_ai_proposals",
                    action="reject_gemini_kpi",
                    engine="Orchestrator",
                    autonomy_level="SUPERVISED",
                    summary=f"Skipped Gemini KPI '{target['display_name']}'.",
                )
            return True

        if proposal_type == "chart_titles":
            proposals["titles_status"] = "approved" if approve else "rejected"
            session.execution_ledger.record(
                step_id="stage_4_ai_proposals",
                action="approve_gemini_chart_titles" if approve else "revert_raw_chart_titles",
                engine="VisualGrammarEngine",
                autonomy_level="SUPERVISED",
                summary=(
                    f"Approved Gemini business-friendly chart titles & brand subtitle ({len(proposals.get('chart_title_proposals') or {})} chart(s))."
                    if approve
                    else "Reverted to raw deterministic column-derived chart titles."
                ),
            )
            return True

        return False

    @classmethod
    def apply_learned_contracts(cls, session: AnalysisSession, auto_apply: bool = False) -> List[str]:
        """
        Matches current session review cards against persisted SchemaMemory contracts.
        Updates default_choice to learned preferences, and optionally auto-applies them.
        """
        if session.schema_memory is None:
            return []
        learned = session.schema_memory.lookup_contracts(session.schema_signature)
        if not learned:
            return []

        applied_ids: List[str] = []
        # Iterate over snapshot of review_cards since apply_review_resolution recomputes cards
        cards_snapshot = list(session.review_cards)
        for card in cards_snapshot:
            if card.card_id in session.resolved_reviews:
                continue
            prefix = SchemaMemory._normalize_card_prefix(card.card_id, card.target_table)
            match = next(
                (
                    c for c in learned
                    if c["card_prefix"] == prefix and c["table_name"] == (card.target_table or "")
                ),
                None,
            )
            if not match:
                continue
            valid_opt_ids = {opt["id"] for opt in card.options}
            if match["chosen_option"] not in valid_opt_ids:
                continue

            card.default_choice = match["chosen_option"]
            if "[Learned Contract]" not in card.description:
                card.description += f" [Learned Contract: previously approved '{match['chosen_option']}' ({match['hit_count']}x)]"

            if auto_apply:
                if session.apply_review_resolution(card.card_id, match["chosen_option"]):
                    applied_ids.append(card.card_id)

        if applied_ids:
            session.ingest_metadata["learned_contracts_applied"] = applied_ids
        return applied_ids

    @classmethod
    def _execute_safe_auto_joins(
        cls,
        working_tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        joins: List[JoinEdge],
    ) -> None:
        """
        Automatically joins 1:1 and N:1 edges scoring >= 0.85 match confidence,
        orienting the fact/many side on the left and dimension/unique side on the right.
        """
        for edge in joins:
            if not edge.is_safe or edge.match_rate < 0.85:
                continue
            if edge.from_table not in working_tables or edge.to_table not in working_tables:
                continue

            df1 = working_tables[edge.from_table]
            df2 = working_tables[edge.to_table]
            if edge.from_col not in df1.columns or edge.to_col not in df2.columns:
                continue

            u1 = df1[edge.from_col].dropna().nunique() / max(1, len(df1[edge.from_col].dropna()))
            u2 = df2[edge.to_col].dropna().nunique() / max(1, len(df2[edge.to_col].dropna()))

            # Orient so unique side is on the right (N:1 or 1:1)
            if u2 >= u1:
                fact_tbl, dim_tbl = edge.from_table, edge.to_table
                left_df, right_df = df1, df2
                left_on, right_on = edge.from_col, edge.to_col
            else:
                fact_tbl, dim_tbl = edge.to_table, edge.from_table
                left_df, right_df = df2, df1
                left_on, right_on = edge.to_col, edge.from_col

            # Strip deprecated historical FX metadata columns if an active replacement rate column exists
            if any("dec2026" in str(c).lower() for c in right_df.columns):
                drop_dep = [
                    c for c in right_df.columns
                    if c != right_on and ("fy25" in str(c).lower() or str(c).strip().lower() == "status")
                ]
                if drop_dep:
                    right_df = right_df.drop(columns=drop_dep)

            inv_metrics = [
                c for c, p in profiles.get(fact_tbl, {}).items()
                if p.role == ColumnRole.ADDITIVE_METRIC and c in left_df.columns
            ]

            merged, passed, _ = RelationalGraph.execute_safe_join(
                df_left=left_df,
                df_right=right_df,
                left_on=left_on,
                right_on=right_on,
                invariant_metrics=inv_metrics,
            )
            if passed:
                working_tables[fact_tbl] = merged

    @classmethod
    def recompute_session(
        cls,
        session: AnalysisSession,
        override_north_star: Optional[str] = None,
    ) -> None:
        """
        Re-profiles working_tables, discovers KPIs, computes Kitagawa drivers & anomalies,
        and updates ConfidenceEngine scores while respecting resolved reviews.
        """
        all_profiles: Dict[str, Dict[str, ColumnProfile]] = {}
        all_col_names: List[str] = []
        discovered_eqs: Dict[str, List[Dict[str, Any]]] = {}

        for tbl_name, df in session.working_tables.items():
            prof = TypeFingerprinter.profile_dataframe(df, table_name=tbl_name)
            # Reapply user column role/aggregation overrides cleanly
            tbl_overrides = (getattr(session, "column_overrides", None) or {}).get(tbl_name, {})
            for col_name, ov in tbl_overrides.items():
                if col_name in prof:
                    if ov.get("role"):
                        try:
                            prof[col_name].role = ColumnRole(ov["role"])
                            prof[col_name].confidence = 1.0
                            prof[col_name].confidence_reason = "User confirmed override"
                        except ValueError:
                            pass
                    if ov.get("allowed_aggregations"):
                        prof[col_name].allowed_aggregations = list(ov["allowed_aggregations"])
            all_profiles[tbl_name] = prof
            all_col_names.extend(list(df.columns))
            try:
                eqs = AlgebraicDiscovery.discover_equations(df)
                if eqs:
                    discovered_eqs[tbl_name] = [e.to_dict() for e in eqs]
            except Exception:
                pass

        session.ingest_metadata["discovered_equations"] = discovered_eqs

        domain, domain_conf = DomainClassifier.classify_domain(
            table_names=list(session.working_tables.keys()),
            column_names=all_col_names,
        )

        kpis = KPIEngine.discover_kpis(all_profiles, domain=domain)
        # Reattach user custom KPIs
        for ck in getattr(session, "custom_kpis", []) or []:
            kpis = [k for k in kpis if k.name != ck["name"]]
            kpis.insert(
                0,
                KPICandidate(
                    name=ck["name"],
                    display_name=ck.get("display_name", ck["name"]),
                    table_name=ck.get("table_name", next(iter(session.working_tables.keys()), "")),
                    role=ck.get("role", "EFFICIENCY"),
                    metric_type=ck.get("metric_type", "SYNTHETIC"),
                    format_type=ck.get("format_type", "NUMBER"),
                    priority_score=0.99,
                    formula_expr=ck.get("formula_expr"),
                    source_columns=ck.get("source_columns", []),
                    source_tables=[ck.get("table_name", next(iter(session.working_tables.keys()), ""))],
                ),
            )
        if override_north_star:
            for k in kpis:
                k.role = "NORTH_STAR" if k.name == override_north_star else ("VOLUME" if k.role == "NORTH_STAR" else k.role)
            kpis.sort(key=lambda x: (x.role != "NORTH_STAR", -x.priority_score))

        joins = RelationalGraph.discover_joins(session.working_tables, all_profiles)

        kitagawa_drivers, anomalies = cls._compute_statistical_drivers(
            session.working_tables, all_profiles, kpis
        )

        # Evaluate confidence on current working tables
        new_conf, new_cards = ConfidenceEngine.evaluate(
            tables_count=len(session.working_tables),
            profiles=all_profiles,
            joins=joins,
            kpis=kpis,
            domain_confidence=domain_conf,
            tables=session.working_tables,
            ingest_metadata=session.ingest_metadata if not session.resolved_reviews else None,
        )

        # Preserve and revalidate supervised AI semantic cleaning cards across recomputations
        existing_ai_cards = getattr(session, "ai_cleaning_cards", None) or []
        if existing_ai_cards:
            from core.gemini_cleaning_advisor import GeminiCleaningAdvisor

            surviving_ai = GeminiCleaningAdvisor.revalidate_cards(
                existing_ai_cards,
                session.working_tables,
                session.resolved_reviews,
            )
            session.ai_cleaning_cards = surviving_ai
            seen_ids = {c.card_id for c in new_cards}
            for ac in surviving_ai:
                if ac.card_id not in seen_ids:
                    new_cards.append(ac)
                    seen_ids.add(ac.card_id)
            if any(ac.card_id not in session.resolved_reviews for ac in surviving_ai):
                new_conf = min(new_conf, 0.84)

        # Filter out cards already explicitly resolved (e.g., if user picked keep_raw)
        unresolved_cards = [c for c in new_cards if c.card_id not in session.resolved_reviews]
        if session.resolved_reviews and len(unresolved_cards) == 0:
            new_conf = max(new_conf, 0.95)

        session.profiles = all_profiles
        session.domain = domain
        session.domain_confidence = domain_conf
        session.kpis = kpis
        session.joins = joins
        session.kitagawa_drivers = kitagawa_drivers
        session.anomalies = anomalies
        session.review_cards = new_cards
        session.confidence_score = new_conf
        cls.populate_syntra_deliverables(session)

    @classmethod
    def populate_syntra_deliverables(cls, session: AnalysisSession) -> None:
        """Runs EDAEngine, SyntraPlanner, AutonomousInvestigator, and ReportGenerator on current session state."""
        all_profiles = session.profiles
        unresolved_cards = [c for c in session.review_cards if c.card_id not in session.resolved_reviews]

        eda_summary = EDAEngine.analyze(session.working_tables, all_profiles)
        has_timestamp = any(
            p.role == ColumnRole.TIMESTAMP
            for col_map in all_profiles.values()
            for p in col_map.values()
        )
        has_dimensions = any(
            p.role == ColumnRole.DIMENSION
            for col_map in all_profiles.values()
            for p in col_map.values()
        )
        plan = SyntraPlanner.build_plan(
            objective=session.objective,
            autonomy_mode=session.autonomy_mode,
            has_timestamp=has_timestamp,
            has_dimensions=has_dimensions,
            unresolved_hitl_count=len(unresolved_cards),
        )
        investigation = AutonomousInvestigator.investigate(
            tables=session.working_tables,
            profiles=all_profiles,
            kpis=session.kpis,
            kitagawa_drivers=session.kitagawa_drivers,
            anomalies=session.anomalies,
            objective=session.objective,
            unresolved_hitl_count=len(unresolved_cards),
            unresolved_hitl_titles=[c.title for c in unresolved_cards],
        )
        scorecards = VisualGrammarEngine.build_scorecards(session.working_tables, session.kpis, all_profiles)
        hitl_dicts = [
            {
                "card_id": c.card_id,
                "title": c.title,
                "description": c.description,
                "resolved": c.card_id in session.resolved_reviews,
                "selected_choice": session.resolved_reviews.get(c.card_id),
            }
            for c in session.review_cards
        ]

        if not session.execution_ledger.entries:
            session.execution_ledger.record(
                step_id="stage_1_discovery",
                action="profile_and_join",
                engine="TypeFingerprinter + RelationalGraph",
                summary=f"Profiled {len(session.working_tables)} table(s) ({sum(len(df) for df in session.working_tables.values())} rows), domain={session.domain} ({session.domain_confidence:.0%}), joins={len(session.joins)}.",
            )
            session.execution_ledger.record(
                step_id="stage_3_eda",
                action="run_eda",
                engine="EDAEngine",
                summary=f"Computed {len(eda_summary.get('numeric_distributions', []))} distributions, {len(eda_summary.get('correlations', []))} correlations, and {len(eda_summary.get('data_dictionary', []))} dictionary fields.",
            )
        session.execution_ledger.record(
            step_id="stage_5_investigation",
            action="investigate_and_report",
            engine="StatisticalCore + AutonomousInvestigator + ReportGenerator",
            summary=f"Generated {len(investigation.get('findings', []))} finding(s), {len(investigation.get('hypothesis_tests', []))} hypothesis test(s), and {len(investigation.get('recommendations', []))} recommendation(s).",
        )

        report = ReportGenerator.build_report(
            objective=session.objective,
            domain=session.domain,
            confidence_score=session.confidence_score,
            is_autonomous=session.is_autonomous(),
            hero_kpis=scorecards,
            eda_summary=eda_summary,
            investigation=investigation,
            kitagawa_drivers=session.kitagawa_drivers,
            hitl_cards=hitl_dicts,
            ledger_entries=session.execution_ledger.to_list(),
            applied_filters=getattr(session, "applied_filters", {}) or {},
            applied_date_range=getattr(session, "applied_date_range", {}) or {},
        )
        session.plan = plan
        session.eda_summary = eda_summary
        session.investigation = investigation
        session.report = report

    @classmethod
    def apply_schema_override(
        cls,
        session: AnalysisSession,
        table_name: str,
        column_name: str,
        new_role: Optional[str] = None,
        new_aggregation: Optional[str] = None,
        custom_kpi: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Applies user edits to column role, aggregation, or KPI formula and recomputes the session."""
        if column_name:
            tbl_map = session.column_overrides.setdefault(table_name, {})
            entry = tbl_map.setdefault(column_name, {})
            if new_role:
                entry["role"] = new_role
            if new_aggregation:
                entry["allowed_aggregations"] = [new_aggregation]
            if session.schema_memory is not None:
                session.schema_memory.record_resolution(
                    schema_signature=session.schema_signature,
                    table_name=table_name,
                    card_id=f"schema_override_{table_name}_{column_name}",
                    category="SCHEMA_OVERRIDE",
                    repair_action="override_column",
                    chosen_option=new_role or new_aggregation or "custom",
                    repair_params={"column": column_name, "role": new_role, "aggregation": new_aggregation},
                    owner_scope=getattr(session, "owner_user_id", None) or "global",
                )

        if custom_kpi and custom_kpi.get("name") and custom_kpi.get("source_columns"):
            session.custom_kpis = [k for k in session.custom_kpis if k["name"] != custom_kpi["name"]]
            session.custom_kpis.append(custom_kpi)

        session.execution_ledger.record(
            step_id="stage_4_bi_kpis",
            action="schema_kpi_override",
            engine="Orchestrator + SchemaMemory",
            autonomy_level="SUPERVISED",
            summary=f"User edited schema/KPI on '{table_name}.{column_name or custom_kpi.get('name', '')}' (role={new_role}, agg={new_aggregation}).",
        )
        cls.recompute_session(session)

    @classmethod
    def _compute_statistical_drivers(
        cls,
        tables: Dict[str, pd.DataFrame],
        profiles: Dict[str, Dict[str, ColumnProfile]],
        kpis: List[KPICandidate],
    ) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        Runs Kitagawa variance decomposition on the North Star KPI across the top categorical dimension,
        and detects statistical anomalies on the North Star time trajectory.
        """
        if not kpis:
            return {}, []

        ns_kpi = next(
            (k for k in kpis if k.role == "NORTH_STAR" and k.format_type == "CURRENCY"),
            next((k for k in kpis if k.role == "NORTH_STAR"), kpis[0]),
        )
        df = tables.get(ns_kpi.table_name)
        tbl_prof = profiles.get(ns_kpi.table_name, {})
        if df is None or df.empty or ns_kpi.name not in df.columns:
            return {}, []

        date_col = next((c for c, p in tbl_prof.items() if p.role == ColumnRole.TIMESTAMP and c in df.columns), None)
        _free_text_kws = ("note", "comment", "description", "remark", "memo", "feedback", "reason", "detail")
        dim_candidates = []
        for c, p in tbl_prof.items():
            if p.role != ColumnRole.DIMENSION or c not in df.columns:
                continue
            if not (2 <= p.summary_stats.get("n_unique", 0) <= 40):
                continue
            if any(fk in c.lower() for fk in _free_text_kws):
                continue
            sample_vals = df[c].dropna().astype(str).head(40)
            if len(sample_vals) > 0:
                avg_words = float(sample_vals.str.split().str.len().mean())
                if avg_words > 4.2:
                    continue
            dim_candidates.append(c)

        # Prefer high-signal business dimensions (product, region, market, branch, channel) over generic attributes
        dim_col = next(
            (
                c for c in dim_candidates
                if any(kw in c.lower() for kw in ("product", "category", "region", "market", "branch", "channel", "segment", "tier", "country", "city"))
            ),
            dim_candidates[0] if dim_candidates else None,
        )

        # Quarantine future-corrupted dates unless entire dataset is forward-scheduled
        cutoff_dt = pd.Timestamp.now() + pd.Timedelta(days=1)

        # Anomalies on time trajectory
        anomalies: List[Dict[str, Any]] = []
        if date_col:
            try:
                tmp = df[[date_col, ns_kpi.name]].copy()
                tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
                tmp[ns_kpi.name] = pd.to_numeric(tmp[ns_kpi.name], errors="coerce")
                tmp = tmp.dropna().sort_values(by=date_col)
                hist_tmp = tmp[tmp[date_col] <= cutoff_dt]
                if len(hist_tmp) >= 5:
                    tmp = hist_tmp
                if len(tmp) >= 5:
                    n_days = (tmp[date_col].max() - tmp[date_col].min()).days
                    freq = "D" if n_days <= 60 else "W-MON" if n_days <= 365 else "ME"
                    ts = tmp.set_index(date_col)[ns_kpi.name].resample(freq).sum()
                    anomalies = StatisticalCore.detect_anomalies(ts, threshold_z=2.0)
            except Exception:
                anomalies = []

        # Kitagawa decomposition (requires time split + categorical dimension + denominator)
        kitagawa: Dict[str, Any] = {}
        if date_col and dim_col:
            try:
                tmp = df.copy()
                tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
                tmp = tmp.dropna(subset=[date_col]).sort_values(by=date_col)
                hist_tmp = tmp[tmp[date_col] <= cutoff_dt]
                if len(hist_tmp) >= 4:
                    tmp = hist_tmp
                # Strip sentinel null labels on the segmentation dimension so 'None'/'--' never appear as drivers
                total_dated = len(tmp)
                dim_str = tmp[dim_col].astype(str).str.strip()
                valid_dim = tmp[dim_col].notna() & (~dim_str.str.lower().isin({"none", "--", "n/a", "na", "null", "nan", ""}))
                tmp = tmp[valid_dim].copy()
                excluded_rows = max(0, total_dated - len(tmp))

                if len(tmp) >= 4:
                    mid_dt = tmp[date_col].min() + (tmp[date_col].max() - tmp[date_col].min()) / 2
                    df_t0 = tmp[tmp[date_col] <= mid_dt].copy()
                    df_t1 = tmp[tmp[date_col] > mid_dt].copy()

                    if not df_t0.empty and not df_t1.empty:
                        # Find denominator (units, quantity, clicks, or row count if none)
                        denom_col = next(
                            (
                                c for c, p in tbl_prof.items()
                                if p.role == ColumnRole.ADDITIVE_METRIC
                                and c != ns_kpi.name
                                and any(kw in c.lower() for kw in ("unit", "qty", "quantity", "click", "visitor", "order", "deal"))
                            ),
                            None,
                        )
                        if denom_col is None:
                            df_t0["_tx_count"] = 1.0
                            df_t1["_tx_count"] = 1.0
                            denom_col = "_tx_count"

                        rvm = StatisticalCore.decompose_variance_rvm(
                            df_t0=df_t0,
                            df_t1=df_t1,
                            dimension_col=dim_col,
                            numerator_col=ns_kpi.name,
                            denominator_col=denom_col,
                        )
                        if "error" not in rvm:
                            rvm["dimension"] = dim_col
                            rvm["numerator"] = ns_kpi.name
                            rvm["denominator"] = denom_col
                            rvm["format_type"] = ns_kpi.format_type
                            rvm["n_rows"] = int(len(tmp))
                            rvm["excluded_rows"] = int(excluded_rows)
                            rvm["period_t0"] = f"{df_t0[date_col].min().strftime('%Y-%m-%d')} to {df_t0[date_col].max().strftime('%Y-%m-%d')}"
                            rvm["period_t1"] = f"{df_t1[date_col].min().strftime('%Y-%m-%d')} to {df_t1[date_col].max().strftime('%Y-%m-%d')}"
                            rvm["top_drivers"] = rvm.get("segments", [])[:3]
                            kitagawa = rvm
            except Exception:
                kitagawa = {}

        return kitagawa, anomalies
