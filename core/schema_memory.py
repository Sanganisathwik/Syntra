"""
Persistent Self-Learning Schema Contract Memory (Phase 2).
Stores normalized schema fingerprints and user-approved HITL repair contracts
in SQLite so recurring spreadsheet uploads can reuse or pre-select verified fixes.
"""

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Dict, List, Any, Optional
import pandas as pd

from core.storage import DEFAULT_DATA_DIR

DEFAULT_MEMORY_DB = DEFAULT_DATA_DIR / "schema_memory.db"


class SchemaMemory:
    """SQLite-backed registry of learned HITL repair contracts keyed by schema signature."""

    def __init__(self, db_path: Optional[Path | str] = None):
        self.db_path = str(db_path or DEFAULT_MEMORY_DB)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learned_contracts (
                    owner_scope TEXT NOT NULL DEFAULT 'global',
                    schema_signature TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    card_prefix TEXT NOT NULL,
                    category TEXT NOT NULL,
                    repair_action TEXT,
                    chosen_option TEXT NOT NULL,
                    repair_params_json TEXT,
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (schema_signature, table_name, card_prefix)
                )
                """
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(learned_contracts)").fetchall()}
            if "owner_scope" not in cols:
                conn.execute("ALTER TABLE learned_contracts ADD COLUMN owner_scope TEXT NOT NULL DEFAULT 'global'")
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def compute_schema_signature(tables: Dict[str, pd.DataFrame]) -> str:
        """Computes a deterministic hash from sorted table names and normalized column names."""
        parts = []
        for tbl in sorted(tables.keys()):
            cols = sorted(str(c).strip().lower() for c in tables[tbl].columns)
            parts.append(f"{tbl.strip().lower()}:{','.join(cols)}")
        payload = "|".join(parts)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def _normalize_card_prefix(card_id: str, target_table: Optional[str]) -> str:
        if target_table and card_id.endswith(f"_{target_table}"):
            return card_id[: -(len(target_table) + 1)]
        return card_id

    def record_resolution(
        self,
        schema_signature: str,
        table_name: str,
        card_id: str,
        category: str,
        repair_action: Optional[str],
        chosen_option: str,
        repair_params: Optional[Dict[str, Any]] = None,
        owner_scope: str = "global",
    ) -> None:
        prefix = self._normalize_card_prefix(card_id, table_name)
        now = time.time()
        params_json = json.dumps(repair_params or {}, default=str)
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO learned_contracts (
                    owner_scope, schema_signature, table_name, card_prefix, category,
                    repair_action, chosen_option, repair_params_json, hit_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(schema_signature, table_name, card_prefix) DO UPDATE SET
                    owner_scope = excluded.owner_scope,
                    category = excluded.category,
                    repair_action = excluded.repair_action,
                    chosen_option = excluded.chosen_option,
                    repair_params_json = excluded.repair_params_json,
                    hit_count = learned_contracts.hit_count + 1,
                    updated_at = excluded.updated_at
                """,
                (
                    owner_scope or "global",
                    schema_signature,
                    table_name or "",
                    prefix,
                    category,
                    repair_action or "",
                    chosen_option,
                    params_json,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def delete_owner_contracts(self, owner_scope: str) -> int:
        if not owner_scope:
            return 0
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM learned_contracts WHERE owner_scope = ?", (owner_scope,))
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()

    def lookup_contracts(self, schema_signature: str) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT table_name, card_prefix, category, repair_action, chosen_option,
                       repair_params_json, hit_count, updated_at
                FROM learned_contracts
                WHERE schema_signature = ?
                ORDER BY updated_at DESC
                """,
                (schema_signature,),
            ).fetchall()
        finally:
            conn.close()
        results: List[Dict[str, Any]] = []
        for tbl, prefix, cat, action, choice, pjson, hits, ts in rows:
            results.append(
                {
                    "schema_signature": schema_signature,
                    "table_name": tbl,
                    "card_prefix": prefix,
                    "category": cat,
                    "repair_action": action,
                    "chosen_option": choice,
                    "repair_params": json.loads(pjson) if pjson else {},
                    "hit_count": hits,
                    "updated_at": ts,
                }
            )
        return results

    def list_all_contracts(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT schema_signature, table_name, card_prefix, category, repair_action,
                       chosen_option, hit_count, updated_at
                FROM learned_contracts
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "schema_signature": sig,
                "table_name": tbl,
                "card_prefix": prefix,
                "category": cat,
                "repair_action": action,
                "chosen_option": choice,
                "hit_count": hits,
                "updated_at": ts,
            }
            for sig, tbl, prefix, cat, action, choice, hits, ts in rows
        ]
