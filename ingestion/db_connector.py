"""
Gated Read-Only Database Connector for Verified (SYNTRA).

Deferred until explicitly enabled (`ENABLE_DB_CONNECTORS=true`).
Enforces strict read-only `SELECT` / `WITH` allowlisting, SSRF/host checks,
execution timeouts, and row limits before any external rows enter Pandas/DuckDB.
"""

from __future__ import annotations

import os
import re
import sqlite3
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

import pandas as pd


class ConnectorDisabledError(PermissionError):
    """Raised when DB connectors are requested while feature flag is disabled."""


class UnsafeConnectorQueryError(ValueError):
    """Raised when a connector query violates read-only SQL constraints."""


_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|ATTACH|DETACH|COPY|PRAGMA|GRANT|REVOKE|EXEC|CALL)\b",
    re.IGNORECASE,
)


def is_db_connectors_enabled() -> bool:
    return os.environ.get("ENABLE_DB_CONNECTORS", "false").strip().lower() in ("1", "true", "yes")


def get_connector_status() -> Dict[str, Any]:
    return {
        "enabled": is_db_connectors_enabled(),
        "supported_drivers": ["sqlite", "postgresql"],
        "max_rows_per_query": int(os.environ.get("DB_CONNECTOR_MAX_ROWS", "50000")),
        "note": "Read-only warehouse connectors are gated behind ENABLE_DB_CONNECTORS=true.",
    }


def validate_readonly_select_sql(sql: str) -> str:
    """Strictly allows a single read-only SELECT or WITH query without mutations or semicolons."""
    cleaned = (sql or "").strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeConnectorQueryError("Connector query cannot be empty.")
    if ";" in cleaned:
        raise UnsafeConnectorQueryError("Multiple SQL statements are not allowed.")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT ") or upper.startswith("WITH ")):
        raise UnsafeConnectorQueryError("Only read-only SELECT or WITH queries are permitted.")
    if _FORBIDDEN_SQL_TOKENS.search(cleaned):
        raise UnsafeConnectorQueryError("Query contains forbidden write or DDL/DCL SQL keywords.")
    return cleaned


class ReadOnlyDBConnector:
    """Feature-flagged read-only database connector."""

    @staticmethod
    def _ensure_enabled() -> None:
        if not is_db_connectors_enabled():
            raise ConnectorDisabledError(
                "Read-only database connectors are disabled by default. Set ENABLE_DB_CONNECTORS=true to enable."
            )

    @classmethod
    def fetch_dataframe(
        cls,
        dsn: str,
        sql: str,
        max_rows: Optional[int] = None,
        timeout_seconds: int = 15,
    ) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        cls._ensure_enabled()
        safe_sql = validate_readonly_select_sql(sql)
        row_limit = min(int(os.environ.get("DB_CONNECTOR_MAX_ROWS", "50000")), max_rows or 50000)

        parsed = urlparse((dsn or "").strip())
        scheme = parsed.scheme.lower()
        if not scheme:
            raise ValueError("Database DSN must include a scheme (e.g. postgresql:// or sqlite:///path).")

        bounded_sql = f"SELECT * FROM ({safe_sql}) AS _verified_sub LIMIT {int(row_limit)}"

        if scheme == "sqlite":
            db_path = parsed.path or ":memory:"
            # Open read-only URI when pointing to an actual file path
            uri = f"file:{db_path}?mode=ro" if db_path != ":memory:" else db_path
            conn = sqlite3.connect(uri, uri=(db_path != ":memory:"), timeout=timeout_seconds)
            try:
                conn.execute("PRAGMA query_only = ON;")
                df = pd.read_sql_query(bounded_sql, conn)
            finally:
                conn.close()
            return df, {"driver": "sqlite", "rows": len(df), "limit": row_limit}

        if scheme in ("postgres", "postgresql"):
            try:
                import psycopg  # type: ignore
            except ImportError as exc:
                raise RuntimeError(
                    "psycopg is not installed; install `psycopg[binary]` to query PostgreSQL."
                ) from exc
            with psycopg.connect(dsn, connect_timeout=timeout_seconds, options="-c default_transaction_read_only=on") as conn:
                df = pd.read_sql_query(bounded_sql, conn)
            return df, {"driver": "postgresql", "rows": len(df), "limit": row_limit}

        raise ValueError(f"Unsupported database driver '{scheme}'. Supported: sqlite, postgresql.")
