"""
Zero-Copy Polars & In-Memory DuckDB Analytical Query Engine.
Materializes Arrow-backed Polars DataFrames, runs sub-15ms SQL rollups in DuckDB,
audits join mass conservation, and manages ephemeral Parquet session caches with 1-hour TTL.
"""

import json
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import duckdb
import numpy as np
import pandas as pd
import polars as pl


from core.storage import DEFAULT_ARTIFACT_ROOT, DEFAULT_RETENTION_SECONDS

SESSION_CACHE_ROOT = DEFAULT_ARTIFACT_ROOT
SESSION_TTL_SECONDS = DEFAULT_RETENTION_SECONDS


def _quote_ident(name: str) -> str:
    escaped = str(name).replace('"', '""')
    return f'"{escaped}"'


class DuckDBQueryEngine:
    """Ephemeral Polars + DuckDB query and Parquet session cache engine."""

    def __init__(self, tables: Dict[str, pd.DataFrame], session_id: Optional[str] = None):
        self.session_id = session_id or uuid.uuid4().hex
        self.polars_tables: Dict[str, pl.DataFrame] = {}
        self.conn = duckdb.connect(":memory:")

        for name, df in tables.items():
            self.register_table(name, df)

    @staticmethod
    def to_polars(df: pd.DataFrame) -> pl.DataFrame:
        """Converts a Pandas DataFrame into an Arrow-backed Polars DataFrame safely."""
        safe_df = df.copy()
        for col in safe_df.columns:
            if safe_df[col].dtype == object:
                safe_df[col] = safe_df[col].where(safe_df[col].notna(), None)
                safe_df[col] = safe_df[col].apply(
                    lambda v: str(v) if (v is not None and not isinstance(v, (str, int, float, bool))) else v
                )
        return pl.from_pandas(safe_df)

    def register_table(self, name: str, df: pd.DataFrame) -> None:
        """Converts a Pandas DataFrame into an Arrow-backed Polars DataFrame and registers it in DuckDB."""
        pl_df = self.to_polars(df)
        self.polars_tables[name] = pl_df
        self.conn.register(name, pl_df)

    def run_sql(self, sql: str, params: Optional[List[Any]] = None) -> pd.DataFrame:
        """Executes a read-only SQL query against registered DuckDB tables."""
        normalized = sql.strip().lstrip("(").upper()
        if not (normalized.startswith("SELECT") or normalized.startswith("WITH")):
            raise ValueError("Only read-only SELECT / WITH queries are permitted.")
        if params:
            arrow_tbl = self.conn.execute(sql, params).to_arrow_table()
        else:
            arrow_tbl = self.conn.sql(sql).to_arrow_table()
        return pl.from_arrow(arrow_tbl).to_pandas()

    def execute_join_and_audit(
        self,
        left_table: str,
        right_table: str,
        left_col: str,
        right_col: str,
        invariant_metrics: Optional[List[str]] = None,
        join_type: str = "LEFT",
    ) -> Tuple[pd.DataFrame, bool, str]:
        """Executes a DuckDB multi-tab join and verifies mass conservation (pre_sum == post_sum)."""
        lt, rt = _quote_ident(left_table), _quote_ident(right_table)
        lc, rc = _quote_ident(left_col), _quote_ident(right_col)

        pre_sums: Dict[str, float] = {}
        for metric in invariant_metrics or []:
            qm = _quote_ident(metric)
            res = self.conn.execute(f"SELECT COALESCE(SUM(CAST({qm} AS DOUBLE)), 0.0) FROM {lt}").fetchone()
            pre_sums[metric] = float(res[0]) if res else 0.0

        # Avoid duplicate join-key collisions by selecting right columns except right_col when identical
        right_cols = [c for c in self.polars_tables[right_table].columns if c != right_col]
        left_cols_existing = set(self.polars_tables[left_table].columns)
        right_select = []
        for c in right_cols:
            qc = _quote_ident(c)
            alias = _quote_ident(f"{c}_joined") if c in left_cols_existing else qc
            right_select.append(f"r.{qc} AS {alias}")

        right_proj = (", " + ", ".join(right_select)) if right_select else ""
        sql = (
            f"SELECT l.*{right_proj} "
            f"FROM {lt} l {join_type} JOIN {rt} r "
            f"ON CAST(l.{lc} AS VARCHAR) = CAST(r.{rc} AS VARCHAR)"
        )
        merged_pl = pl.from_arrow(self.conn.sql(sql).to_arrow_table())
        merged_pd = merged_pl.to_pandas()

        warnings = []
        for metric, pre_sum in pre_sums.items():
            post_sum = float(merged_pl[metric].cast(pl.Float64).fill_null(0.0).sum()) if metric in merged_pl.columns else 0.0
            if not np.isclose(pre_sum, post_sum, rtol=1e-4):
                ratio = post_sum / pre_sum if pre_sum != 0 else float("inf")
                warnings.append(
                    f"Invariant Violated: Metric '{metric}' inflated by {ratio:.2f}x "
                    f"(Pre: {pre_sum:,.2f}, Post: {post_sum:,.2f})"
                )

        if warnings:
            return merged_pd, False, " ; ".join(warnings)
        return merged_pd, True, "DuckDB join completed safely: mass conservation invariants preserved."

    def compute_weighted_metric(
        self,
        table_name: str,
        numerator_col: str,
        denominator_col: str,
        group_by_col: Optional[str] = None,
    ) -> pd.DataFrame:
        """Computes weighted intensive metric SUM(num) / NULLIF(SUM(denom), 0) via DuckDB."""
        qt = _quote_ident(table_name)
        qn = _quote_ident(numerator_col)
        qd = _quote_ident(denominator_col)
        if group_by_col:
            qg = _quote_ident(group_by_col)
            sql = (
                f"SELECT {qg} AS segment, "
                f"SUM(CAST({qn} AS DOUBLE)) AS numerator_sum, "
                f"SUM(CAST({qd} AS DOUBLE)) AS denominator_sum, "
                f"SUM(CAST({qn} AS DOUBLE)) / NULLIF(SUM(CAST({qd} AS DOUBLE)), 0) AS weighted_value "
                f"FROM {qt} GROUP BY {qg} ORDER BY weighted_value DESC"
            )
        else:
            sql = (
                f"SELECT SUM(CAST({qn} AS DOUBLE)) / NULLIF(SUM(CAST({qd} AS DOUBLE)), 0) AS weighted_value "
                f"FROM {qt}"
            )
        return self.run_sql(sql)

    def kitagawa_rollup(
        self,
        table_name: str,
        dimension_col: str,
        numerator_col: str,
        denominator_col: str,
        date_col: str,
        split_ts: str,
    ) -> pd.DataFrame:
        """Executes fast period-split Kitagawa segment aggregation inside DuckDB."""
        qt = _quote_ident(table_name)
        qd_col = _quote_ident(dimension_col)
        qn = _quote_ident(numerator_col)
        qden = _quote_ident(denominator_col)
        qdt = _quote_ident(date_col)
        sql = (
            f"SELECT "
            f"  CASE WHEN CAST({qdt} AS TIMESTAMP) <= TIMESTAMP '{split_ts}' THEN 't0' ELSE 't1' END AS period, "
            f"  CAST({qd_col} AS VARCHAR) AS segment, "
            f"  SUM(CAST({qn} AS DOUBLE)) AS numerator, "
            f"  SUM(CAST({qden} AS DOUBLE)) AS denominator "
            f"FROM {qt} "
            f"WHERE {qdt} IS NOT NULL "
            f"GROUP BY 1, 2"
        )
        return self.run_sql(sql)

    def slice_table(
        self,
        table_name: str,
        date_col: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        filters: Optional[Dict[str, List[str]]] = None,
    ) -> pd.DataFrame:
        """Runs a parameterized DuckDB slice query over cached tables."""
        qt = _quote_ident(table_name)
        clauses: List[str] = []
        params: List[Any] = []

        if date_col and date_col in self.polars_tables[table_name].columns:
            qdt = _quote_ident(date_col)
            if start_date:
                clauses.append(f"TRY_CAST({qdt} AS DATE) >= CAST(? AS DATE)")
                params.append(start_date[:10])
            if end_date:
                clauses.append(f"TRY_CAST({qdt} AS DATE) <= CAST(? AS DATE)")
                params.append(end_date[:10])

        for col, allowed_vals in (filters or {}).items():
            if col in self.polars_tables[table_name].columns and allowed_vals:
                qc = _quote_ident(col)
                placeholders = ", ".join(["?"] * len(allowed_vals))
                clauses.append(f"CAST({qc} AS VARCHAR) IN ({placeholders})")
                params.extend([str(v) for v in allowed_vals])

        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        res_df = self.run_sql(f"SELECT * FROM {qt}{where_sql}", params=params or None)

        # Fallback to pandas date parsing when non-ISO CSV date strings fail TRY_CAST
        if res_df.empty and (start_date or end_date) and date_col and date_col in self.polars_tables[table_name].columns:
            base_df = self.polars_tables[table_name].to_pandas()
            parsed = pd.to_datetime(base_df[date_col], errors="coerce")
            if parsed.notna().any():
                mask = pd.Series(True, index=base_df.index)
                if start_date:
                    mask &= parsed >= pd.to_datetime(start_date[:10])
                if end_date:
                    mask &= parsed <= pd.to_datetime(end_date[:10])
                for col, allowed_vals in (filters or {}).items():
                    if col in base_df.columns and allowed_vals:
                        mask &= base_df[col].astype(str).isin([str(v) for v in allowed_vals])
                return base_df.loc[mask].reset_index(drop=True)
        return res_df

    def close(self) -> None:
        self.conn.close()


class SessionParquetCache:
    """Persists ephemeral Polars Arrow tables to Parquet keyed by session_id with 1-hour TTL."""

    @classmethod
    def cleanup_expired_sessions(cls, root: Path = SESSION_CACHE_ROOT, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        if not root.exists():
            return
        now = time.time()
        for child in root.iterdir():
            if not child.is_dir():
                continue
            meta_file = child / "session_meta.json"
            try:
                if meta_file.exists():
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    created_at = float(meta.get("created_at", 0))
                    if now - created_at > ttl_seconds:
                        shutil.rmtree(child, ignore_errors=True)
                elif now - child.stat().st_mtime > ttl_seconds:
                    shutil.rmtree(child, ignore_errors=True)
            except Exception:
                pass

    @classmethod
    def save_session(
        cls,
        session_id: str,
        raw_tables: Dict[str, pd.DataFrame],
        working_tables: Dict[str, pd.DataFrame],
        metadata: Optional[Dict[str, Any]] = None,
        root: Path = SESSION_CACHE_ROOT,
    ) -> Path:
        cls.cleanup_expired_sessions(root=root)
        session_dir = root / re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)
        raw_dir = session_dir / "raw"
        work_dir = session_dir / "working"
        raw_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        raw_map: Dict[str, str] = {}
        work_map: Dict[str, str] = {}

        for idx, (tbl_name, df) in enumerate(raw_tables.items()):
            fname = f"raw_{idx}.parquet"
            DuckDBQueryEngine.to_polars(df).write_parquet(raw_dir / fname)
            raw_map[tbl_name] = fname

        for idx, (tbl_name, df) in enumerate(working_tables.items()):
            fname = f"work_{idx}.parquet"
            DuckDBQueryEngine.to_polars(df).write_parquet(work_dir / fname)
            work_map[tbl_name] = fname

        payload = {
            "session_id": session_id,
            "created_at": time.time(),
            "raw_map": raw_map,
            "work_map": work_map,
            "metadata": metadata or {},
        }
        (session_dir / "session_meta.json").write_text(json.dumps(payload, default=str), encoding="utf-8")
        return session_dir

    @classmethod
    def load_session(
        cls,
        session_id: str,
        root: Path = SESSION_CACHE_ROOT,
        ttl_seconds: int = SESSION_TTL_SECONDS,
    ) -> Optional[Dict[str, Any]]:
        session_dir = root / re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)
        meta_file = session_dir / "session_meta.json"
        if not meta_file.exists():
            return None

        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if time.time() - float(meta.get("created_at", 0)) > ttl_seconds:
            shutil.rmtree(session_dir, ignore_errors=True)
            return None

        raw_tables: Dict[str, pd.DataFrame] = {}
        working_tables: Dict[str, pd.DataFrame] = {}

        for tbl_name, fname in meta.get("raw_map", {}).items():
            raw_tables[tbl_name] = pl.read_parquet(session_dir / "raw" / fname).to_pandas()

        for tbl_name, fname in meta.get("work_map", {}).items():
            working_tables[tbl_name] = pl.read_parquet(session_dir / "working" / fname).to_pandas()

        return {
            "session_id": meta["session_id"],
            "raw_tables": raw_tables,
            "working_tables": working_tables,
            "metadata": meta.get("metadata", {}),
        }
