"""
Durable Metadata, Workspace & Parquet Artifact Storage for Verified (SYNTRA).

Replaces ephemeral /tmp storage and unbounded in-memory dicts with:
- Persistent SQLite (WAL mode) at `SYNTRA_DATA_DIR/syntra.db` (or PostgreSQL if configured)
- Durable Parquet dataset storage at `SYNTRA_DATA_DIR/artifacts/{session_id}`
- Bounded in-memory LRU hot cache (`HotSessionCache`) in `api/main.py`
- Multi-tenant ownership & complete hard deletion (`delete_workspace`, `delete_user_data`)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import polars as pl


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = Path(os.environ.get("SYNTRA_DATA_DIR") or (PROJECT_ROOT / "data"))
DEFAULT_ARTIFACT_ROOT = DEFAULT_DATA_DIR / "artifacts"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "syntra.db"
DEFAULT_RETENTION_SECONDS = int(os.environ.get("SESSION_RETENTION_DAYS", "30")) * 86400


def _sanitize_id(raw_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", str(raw_id or "default"))[:120]


class PersistentStore:
    """Thread-safe persistent relational metadata store for users, workspaces, conversations, and state."""

    def __init__(self, db_path: Optional[Path | str] = None, data_dir: Optional[Path | str] = None):
        if db_path is not None:
            self.db_path = Path(db_path)
            self.data_dir = Path(data_dir) if data_dir is not None else self.db_path.parent
        else:
            env_db_url = os.environ.get("DATABASE_URL", "").strip()
            if env_db_url.startswith("sqlite:///"):
                self.db_path = Path(env_db_url[len("sqlite:///") :])
                self.data_dir = Path(data_dir) if data_dir is not None else self.db_path.parent
            else:
                self.data_dir = Path(data_dir or DEFAULT_DATA_DIR)
                self.db_path = self.data_dir / "syntra.db"

        self.artifact_root = self.data_dir / "artifacts"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.artifact_root.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workspaces (
                    session_id TEXT PRIMARY KEY,
                    owner_user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL DEFAULT 'Workspace',
                    domain TEXT NOT NULL DEFAULT 'GENERAL_ANALYTICS',
                    source_type TEXT NOT NULL DEFAULT 'upload',
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    confidence_score REAL NOT NULL DEFAULT 0.5,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_workspaces_owner ON workspaces(owner_user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS workspace_states (
                    session_id TEXT PRIMARY KEY REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    raw_map_json TEXT NOT NULL,
                    work_map_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    turn_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_conv_session ON conversation_turns(session_id, id ASC);

                CREATE TABLE IF NOT EXISTS conversation_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    turn_id TEXT NOT NULL,
                    rating TEXT NOT NULL,
                    note TEXT,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS share_links (
                    token_hash TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    owner_user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
                    filters_json TEXT NOT NULL DEFAULT '{}',
                    start_date TEXT,
                    end_date TEXT,
                    allow_raw_rows INTEGER NOT NULL DEFAULT 0,
                    expires_at REAL,
                    revoked_at REAL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_briefs (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    owner_user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
                    cadence TEXT NOT NULL DEFAULT 'weekly',
                    delivery_channel TEXT NOT NULL DEFAULT 'email',
                    recipient_email TEXT,
                    slack_webhook_url TEXT,
                    source_url TEXT,
                    alert_threshold_pct REAL,
                    mute_alerts INTEGER NOT NULL DEFAULT 0,
                    last_run_at REAL,
                    last_snapshot_json TEXT,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_automation_rules (
                    session_id TEXT PRIMARY KEY REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    recipients_json TEXT NOT NULL DEFAULT '[]',
                    attachment_format TEXT NOT NULL DEFAULT 'pdf',
                    trigger_on_export INTEGER NOT NULL DEFAULT 0,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS published_reports (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    custom_note TEXT,
                    charts_count INTEGER NOT NULL DEFAULT 0,
                    filters_json TEXT NOT NULL DEFAULT '{}',
                    start_date TEXT,
                    end_date TEXT,
                    pdf_filename TEXT,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS delivery_logs (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES workspaces(session_id) ON DELETE CASCADE,
                    channel TEXT NOT NULL DEFAULT 'email',
                    recipient TEXT NOT NULL,
                    attachment_formats TEXT NOT NULL DEFAULT 'pdf',
                    status TEXT NOT NULL,
                    provider_message_id TEXT,
                    error_detail TEXT,
                    preview_subject TEXT,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_delivery_session ON delivery_logs(session_id, created_at DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    # ── User Accounts ────────────────────────────────────────────────────────
    def create_user(self, user_id: str, email: str, display_name: str, password_hash: str) -> Dict[str, Any]:
        now = time.time()
        clean_email = email.strip().lower()
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO users (id, email, display_name, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, clean_email, display_name.strip() or clean_email.split("@")[0], password_hash, now),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "id": user_id,
            "email": clean_email,
            "display_name": display_name.strip() or clean_email.split("@")[0],
            "created_at": now,
        }

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, email, display_name, password_hash, created_at FROM users WHERE email = ?",
                (email.strip().lower(),),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, email, display_name, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    # ── Durable Workspaces & Parquet Artifacts ───────────────────────────────
    def list_user_workspaces(self, owner_user_id: str) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT session_id, owner_user_id, title, domain, source_type, total_rows,
                       confidence_score, created_at, updated_at
                FROM workspaces
                WHERE owner_user_id = ?
                ORDER BY updated_at DESC
                """,
                (owner_user_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_workspace_meta(self, session_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT session_id, owner_user_id, title, domain, source_type, total_rows,
                       confidence_score, created_at, updated_at
                FROM workspaces
                WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def save_workspace_session(
        self,
        session_id: str,
        raw_tables: Dict[str, pd.DataFrame],
        working_tables: Dict[str, pd.DataFrame],
        metadata: Dict[str, Any],
        owner_user_id: Optional[str] = None,
        title: Optional[str] = None,
        domain: str = "GENERAL_ANALYTICS",
        source_type: str = "upload",
        total_rows: int = 0,
        confidence_score: float = 0.5,
    ) -> None:
        safe_id = _sanitize_id(session_id)
        session_dir = self.artifact_root / safe_id
        raw_dir = session_dir / "raw"
        work_dir = session_dir / "working"
        raw_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        raw_map: Dict[str, str] = {}
        work_map: Dict[str, str] = {}

        def _df_to_polars(df: pd.DataFrame) -> pl.DataFrame:
            norm = df.copy()
            for col in norm.columns:
                if pd.api.types.is_object_dtype(norm[col]) or pd.api.types.is_string_dtype(norm[col]):
                    norm[col] = norm[col].where(norm[col].isna(), norm[col].astype(str))
            return pl.from_pandas(norm)

        for idx, (tbl_name, df) in enumerate(raw_tables.items()):
            fname = f"raw_{idx}.parquet"
            _df_to_polars(df).write_parquet(raw_dir / fname)
            raw_map[tbl_name] = fname

        for idx, (tbl_name, df) in enumerate(working_tables.items()):
            fname = f"work_{idx}.parquet"
            _df_to_polars(df).write_parquet(work_dir / fname)
            work_map[tbl_name] = fname

        now = time.time()
        resolved_title = title or next(iter(working_tables.keys()), "Workspace")
        conn = self._connect()
        try:
            existing = conn.execute(
                "SELECT owner_user_id, created_at, title FROM workspaces WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            eff_owner = owner_user_id if owner_user_id is not None else (existing["owner_user_id"] if existing else None)
            eff_created = existing["created_at"] if existing else now
            eff_title = title or (existing["title"] if existing else resolved_title)

            conn.execute(
                """
                INSERT INTO workspaces (session_id, owner_user_id, title, domain, source_type, total_rows, confidence_score, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    owner_user_id = COALESCE(excluded.owner_user_id, workspaces.owner_user_id),
                    title = excluded.title,
                    domain = excluded.domain,
                    total_rows = excluded.total_rows,
                    confidence_score = excluded.confidence_score,
                    updated_at = excluded.updated_at
                """,
                (session_id, eff_owner, eff_title, domain, source_type, int(total_rows), float(confidence_score), eff_created, now),
            )
            conn.execute(
                """
                INSERT INTO workspace_states (session_id, raw_map_json, work_map_json, metadata_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    raw_map_json = excluded.raw_map_json,
                    work_map_json = excluded.work_map_json,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    json.dumps(raw_map),
                    json.dumps(work_map),
                    json.dumps(metadata, default=str),
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def load_workspace_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT w.session_id, w.owner_user_id, w.title, w.domain, w.source_type, w.created_at, w.updated_at,
                       s.raw_map_json, s.work_map_json, s.metadata_json
                FROM workspaces w
                JOIN workspace_states s ON w.session_id = s.session_id
                WHERE w.session_id = ?
                """,
                (session_id,),
            ).fetchone()
            if not row:
                return None
        finally:
            conn.close()

        safe_id = _sanitize_id(session_id)
        session_dir = self.artifact_root / safe_id
        raw_map = json.loads(row["raw_map_json"])
        work_map = json.loads(row["work_map_json"])
        metadata = json.loads(row["metadata_json"])

        raw_tables: Dict[str, pd.DataFrame] = {}
        working_tables: Dict[str, pd.DataFrame] = {}

        for tbl_name, fname in raw_map.items():
            pq_path = session_dir / "raw" / fname
            if not pq_path.exists():
                return None
            raw_tables[tbl_name] = pl.read_parquet(pq_path).to_pandas()

        for tbl_name, fname in work_map.items():
            pq_path = session_dir / "working" / fname
            if not pq_path.exists():
                return None
            working_tables[tbl_name] = pl.read_parquet(pq_path).to_pandas()

        return {
            "session_id": row["session_id"],
            "owner_user_id": row["owner_user_id"],
            "title": row["title"],
            "domain": row["domain"],
            "raw_tables": raw_tables,
            "working_tables": working_tables,
            "metadata": metadata,
        }

    # ── Hard Deletion (Workspace & Full User Account Purge) ──────────────────
    def delete_workspace(self, session_id: str) -> bool:
        safe_id = _sanitize_id(session_id)
        session_dir = self.artifact_root / safe_id
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM workspaces WHERE session_id = ?", (session_id,))
            conn.commit()
            existed = cur.rowcount > 0
        finally:
            conn.close()

        if session_dir.exists():
            shutil.rmtree(session_dir, ignore_errors=True)
            existed = True
        return existed

    def delete_user_account(self, user_id: str) -> List[str]:
        """Deletes the user account, all owned workspaces, and all associated Parquet artifacts."""
        workspaces = self.list_user_workspaces(user_id)
        deleted_ids = [w["session_id"] for w in workspaces]
        for sid in deleted_ids:
            self.delete_workspace(sid)

        conn = self._connect()
        try:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.commit()
        finally:
            conn.close()
        return deleted_ids

    # ── Persistent Conversations & Feedback ──────────────────────────────────
    def append_conversation_turn(self, session_id: str, turn_payload: Dict[str, Any]) -> None:
        if not self.get_workspace_meta(session_id):
            return
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO conversation_turns (session_id, turn_id, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (session_id, str(turn_payload.get("turn_id", "")), json.dumps(turn_payload, default=str), time.time()),
            )
            conn.commit()
        finally:
            conn.close()

    def load_conversation_turns(self, session_id: str) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM conversation_turns WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def record_conversation_feedback(self, session_id: str, turn_id: str, rating: str, note: Optional[str] = None) -> None:
        if not self.get_workspace_meta(session_id):
            return
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO conversation_feedback (session_id, turn_id, rating, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, turn_id, rating, note, time.time()),
            )
            conn.commit()
        finally:
            conn.close()

    # ── Revocable Read-Only Share Links ──────────────────────────────────────
    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_share_link(
        self,
        session_id: str,
        owner_user_id: Optional[str] = None,
        filters: Optional[Dict[str, List[str]]] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        allow_raw_rows: bool = False,
        expires_hours: Optional[int] = 168,
    ) -> Dict[str, Any]:
        raw_token = secrets.token_urlsafe(24)
        token_hash = self._hash_token(raw_token)
        now = time.time()
        expires_at = now + (expires_hours * 3600) if expires_hours and expires_hours > 0 else None
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO share_links (
                    token_hash, session_id, owner_user_id, filters_json,
                    start_date, end_date, allow_raw_rows, expires_at, revoked_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    token_hash,
                    session_id,
                    owner_user_id,
                    json.dumps(filters or {}),
                    start_date,
                    end_date,
                    1 if allow_raw_rows else 0,
                    expires_at,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "token": raw_token,
            "token_hash": token_hash,
            "session_id": session_id,
            "allow_raw_rows": bool(allow_raw_rows),
            "filters": filters or {},
            "start_date": start_date,
            "end_date": end_date,
            "expires_at": expires_at,
            "revoked_at": None,
            "created_at": now,
        }

    def get_share_link(self, raw_token: str) -> Optional[Dict[str, Any]]:
        token_hash = self._hash_token(raw_token)
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT token_hash, session_id, owner_user_id, filters_json,
                       start_date, end_date, allow_raw_rows, expires_at, revoked_at, created_at
                FROM share_links
                WHERE token_hash = ? OR token_hash = ?
                """,
                (token_hash, raw_token),
            ).fetchone()
            if not row:
                return None
            out = dict(row)
            out["filters"] = json.loads(out.pop("filters_json") or "{}")
            out["allow_raw_rows"] = bool(out["allow_raw_rows"])
            return out
        finally:
            conn.close()

    def list_share_links(self, session_id: str) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT token_hash, session_id, allow_raw_rows, filters_json,
                       start_date, end_date, expires_at, revoked_at, created_at
                FROM share_links
                WHERE session_id = ?
                ORDER BY created_at DESC
                """,
                (session_id,),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                item["filters"] = json.loads(item.pop("filters_json") or "{}")
                item["allow_raw_rows"] = bool(item["allow_raw_rows"])
                out.append(item)
            return out
        finally:
            conn.close()

    def revoke_share_link(self, token_or_hash: str) -> bool:
        token_hash = self._hash_token(token_or_hash)
        now = time.time()
        conn = self._connect()
        try:
            cur = conn.execute(
                """
                UPDATE share_links
                SET revoked_at = ?
                WHERE (token_hash = ? OR token_hash = ?) AND revoked_at IS NULL
                """,
                (now, token_hash, token_or_hash),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    # ── Scheduled Recurring Briefs (Slack & Email) ───────────────────────────
    def create_schedule(
        self,
        session_id: str,
        owner_user_id: Optional[str] = None,
        cadence: str = "weekly",
        delivery_channel: str = "email",
        recipient_email: Optional[str] = None,
        slack_webhook_url: Optional[str] = None,
        source_url: Optional[str] = None,
        alert_threshold_pct: Optional[float] = 10.0,
        mute_alerts: bool = False,
    ) -> Dict[str, Any]:
        sched_id = f"sch_{secrets.token_urlsafe(10)}"
        now = time.time()
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO scheduled_briefs (
                    id, session_id, owner_user_id, cadence, delivery_channel,
                    recipient_email, slack_webhook_url, source_url,
                    alert_threshold_pct, mute_alerts, last_run_at, last_snapshot_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
                """,
                (
                    sched_id,
                    session_id,
                    owner_user_id,
                    cadence,
                    delivery_channel,
                    recipient_email,
                    slack_webhook_url,
                    source_url,
                    alert_threshold_pct,
                    1 if mute_alerts else 0,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_schedule(sched_id)  # type: ignore[return-value]

    def get_schedule(self, schedule_id: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM scheduled_briefs WHERE id = ?",
                (schedule_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["mute_alerts"] = bool(item.get("mute_alerts"))
            if item.get("last_snapshot_json"):
                item["last_snapshot"] = json.loads(item["last_snapshot_json"])
            else:
                item["last_snapshot"] = None
            return item
        finally:
            conn.close()

    def list_schedules(self, session_id: str) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM scheduled_briefs WHERE session_id = ? ORDER BY created_at DESC",
                (session_id,),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                item["mute_alerts"] = bool(item.get("mute_alerts"))
                item["last_snapshot"] = (
                    json.loads(item["last_snapshot_json"]) if item.get("last_snapshot_json") else None
                )
                out.append(item)
            return out
        finally:
            conn.close()

    def list_all_schedules(self) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM scheduled_briefs ORDER BY created_at ASC").fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                item["mute_alerts"] = bool(item.get("mute_alerts"))
                item["last_snapshot"] = (
                    json.loads(item["last_snapshot_json"]) if item.get("last_snapshot_json") else None
                )
                out.append(item)
            return out
        finally:
            conn.close()

    def update_schedule_run(self, schedule_id: str, snapshot: Dict[str, Any]) -> None:
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE scheduled_briefs SET last_run_at = ?, last_snapshot_json = ? WHERE id = ?",
                (time.time(), json.dumps(snapshot, default=str), schedule_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_schedule_mute(self, schedule_id: str, mute_alerts: bool) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute(
                "UPDATE scheduled_briefs SET mute_alerts = ? WHERE id = ?",
                (1 if mute_alerts else 0, schedule_id),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def delete_schedule(self, schedule_id: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM scheduled_briefs WHERE id = ?", (schedule_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    # ── Email Automation Rules, Published Reports & Delivery Logs ────────────
    def get_email_rule(self, session_id: str) -> Dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM email_automation_rules WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return {
                    "session_id": session_id,
                    "recipients": [],
                    "attachment_format": "pdf",
                    "trigger_on_export": False,
                    "enabled": True,
                }
            return {
                "session_id": row["session_id"],
                "recipients": json.loads(row["recipients_json"] or "[]"),
                "attachment_format": row["attachment_format"] or "pdf",
                "trigger_on_export": bool(row["trigger_on_export"]),
                "enabled": bool(row["enabled"]),
                "updated_at": row["updated_at"],
            }
        finally:
            conn.close()

    def upsert_email_rule(
        self,
        session_id: str,
        recipients: List[str],
        attachment_format: str = "pdf",
        trigger_on_export: bool = False,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        clean_recipients = [r.strip() for r in recipients if r and "@" in r]
        fmt = attachment_format if attachment_format in ("pdf", "pdf+xlsx") else "pdf"
        now = time.time()
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO email_automation_rules (
                    session_id, recipients_json, attachment_format, trigger_on_export, enabled, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    recipients_json = excluded.recipients_json,
                    attachment_format = excluded.attachment_format,
                    trigger_on_export = excluded.trigger_on_export,
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    json.dumps(clean_recipients),
                    fmt,
                    1 if trigger_on_export else 0,
                    1 if enabled else 0,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_email_rule(session_id)

    def save_published_report(
        self,
        session_id: str,
        title: str,
        pdf_bytes: bytes,
        custom_note: Optional[str] = None,
        charts_count: int = 0,
        filters: Optional[Dict[str, List[str]]] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        report_id = f"rpt_{secrets.token_urlsafe(10)}"
        safe_id = _sanitize_id(session_id)
        session_dir = self.artifact_root / safe_id / "reports"
        session_dir.mkdir(parents=True, exist_ok=True)
        pdf_filename = f"{report_id}.pdf"
        (session_dir / pdf_filename).write_bytes(pdf_bytes)
        now = time.time()
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO published_reports (
                    id, session_id, title, custom_note, charts_count,
                    filters_json, start_date, end_date, pdf_filename, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    session_id,
                    title,
                    custom_note,
                    int(charts_count),
                    json.dumps(filters or {}),
                    start_date,
                    end_date,
                    pdf_filename,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "report_id": report_id,
            "session_id": session_id,
            "title": title,
            "charts_count": int(charts_count),
            "size_bytes": len(pdf_bytes),
            "created_at": now,
        }

    def get_published_report_bytes(self, session_id: str, report_id: str) -> Optional[bytes]:
        safe_id = _sanitize_id(session_id)
        safe_rpt = _sanitize_id(report_id)
        pdf_path = self.artifact_root / safe_id / "reports" / f"{safe_rpt}.pdf"
        if not pdf_path.is_file():
            return None
        return pdf_path.read_bytes()

    def record_delivery_log(
        self,
        session_id: str,
        channel: str,
        recipient: str,
        attachment_formats: str,
        status: str,
        provider_message_id: Optional[str] = None,
        error_detail: Optional[str] = None,
        preview_subject: Optional[str] = None,
    ) -> Dict[str, Any]:
        log_id = f"dlv_{secrets.token_urlsafe(10)}"
        now = time.time()
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO delivery_logs (
                    id, session_id, channel, recipient, attachment_formats,
                    status, provider_message_id, error_detail, preview_subject, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_id,
                    session_id,
                    channel,
                    recipient,
                    attachment_formats,
                    status,
                    provider_message_id,
                    error_detail,
                    preview_subject,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "id": log_id,
            "session_id": session_id,
            "channel": channel,
            "recipient": recipient,
            "attachment_formats": attachment_formats,
            "status": status,
            "provider_message_id": provider_message_id,
            "error_detail": error_detail,
            "preview_subject": preview_subject,
            "created_at": now,
        }

    def list_delivery_logs(self, session_id: str, limit: int = 25) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM delivery_logs
                WHERE session_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (session_id, max(1, min(100, limit))),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
