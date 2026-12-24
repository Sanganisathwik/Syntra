"""
FastAPI Progressive SSE Streaming, HITL Override, and DuckDB Slice API.
"""

import asyncio
import json
import os
import secrets
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Dict, List, Any, Optional

try:
    from dotenv import load_dotenv

    load_dotenv(override=False)
except ImportError:  # pragma: no cover - optional in bare minimal environments
    pass

from fastapi import FastAPI, HTTPException, Request, Response as FastAPIResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from core.analyst_agent import AnalystAgent, AnalystQueryError
from core.chart_snapshot import (
    decode_validated_chart_images,
    render_headless_charts_from_specs,
)
from core.auth import (
    clear_auth_cookie,
    create_access_token,
    enforce_workspace_access,
    get_current_user_optional,
    hash_password,
    require_authenticated_user,
    set_auth_cookie,
    verify_password,
)
from core.confidence_engine import ConfidenceEngine
from core.contract_exporter import ContractExporter
from core.conversation_store import ConversationStore
from core.prompts import PROMPT_ROLES
from core.dashboard_spec import ColumnProfileSpec, DashboardSpec
from core.kpi_engine import KPIEngine
from core.orchestrator import AnalysisSession, Orchestrator
from core.query_engine import DuckDBQueryEngine, SessionParquetCache
from core.relational_graph import RelationalGraph
from core.report_generator import ReportGenerator
from core.scheduler import ScheduledBriefManager, validate_slack_webhook_url
from core.schema_memory import SchemaMemory
from core.semantic_domain import DomainClassifier
from core.spatial_extractor import SpatialExtractor
from core.storage import PersistentStore
from core.type_fingerprinter import TypeFingerprinter
from core.visual_grammar import VisualGrammarEngine
from ingestion.db_connector import (
    ConnectorDisabledError,
    ReadOnlyDBConnector,
    UnsafeConnectorQueryError,
    get_connector_status,
)
from ingestion.sheet_loader import SheetLoader
from ingestion.source_resolver import SourceResolver, SourceResolutionError
from tests.evaluation.golden_eval import load_golden_baseline


def _json_safe(obj: Any) -> Any:
    """Recursively converts dict keys & numpy/datetime values into strict JSON-serializable primitives."""
    import math as _math
    if isinstance(obj, dict):
        return {
            (k if isinstance(k, (str, int, float, bool)) or k is None else str(k)): _json_safe(v)
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float):
        return None if (_math.isnan(obj) or _math.isinf(obj)) else obj
    if hasattr(obj, "item") and callable(obj.item):
        try:
            return _json_safe(obj.item())
        except Exception:
            return str(obj)
    if not isinstance(obj, (str, int, bool)) and obj is not None:
        return str(obj)
    return obj


def _resolve_cors_origins() -> List[str]:
    raw = os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    if raw:
        origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
        if "*" in origins:
            raise RuntimeError("Wildcard '*' is forbidden in CORS_ALLOWED_ORIGINS.")
        return origins
    return [
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


class _HotSessionLRU:
    """Bounded in-memory hot cache backed by durable PersistentStore + Parquet storage."""

    def __init__(self, max_size: int = 32):
        self._max_size = max_size
        self._cache: OrderedDict[str, AnalysisSession] = OrderedDict()

    def get(self, session_id: str) -> Optional[AnalysisSession]:
        sess = self._cache.get(session_id)
        if sess is not None:
            self._cache.move_to_end(session_id)
        return sess

    def set(self, session_id: str, session: AnalysisSession) -> None:
        self._cache[session_id] = session
        self._cache.move_to_end(session_id)
        while len(self._cache) > self._max_size:
            self._cache.popitem(last=False)

    def pop(self, session_id: str) -> None:
        self._cache.pop(session_id, None)

    def clear(self) -> None:
        self._cache.clear()

    def __len__(self) -> int:
        return len(self._cache)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    disabled = os.environ.get("SYNTRA_DISABLE_BACKGROUND_SCHEDULER", "").strip().lower() in ("1", "true", "yes")
    interval_sec = max(30, int(os.environ.get("SYNTRA_SCHEDULER_INTERVAL_SEC", "300")))
    stop_event = asyncio.Event()
    task: Optional[asyncio.Task[Any]] = None

    async def _scheduler_loop():
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_sec)
            except asyncio.TimeoutError:
                try:
                    await BRIEF_MANAGER.dispatch_due_schedules()
                except Exception:
                    pass

    if not disabled:
        task = asyncio.create_task(_scheduler_loop())
    try:
        yield
    finally:
        stop_event.set()
        if task is not None:
            task.cancel()


app = FastAPI(
    title="Verified (SYNTRA) API",
    version="2.1.0",
    description="Verified Autonomous AI Data Analyst with durable persistence, accounts, HITL repairs, and DuckDB receipts.",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_resolve_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Bounded LRU hot cache backed cleanly by durable SQLite/Postgres + Parquet storage (never /tmp)
STORE = PersistentStore()
SESSIONS = _HotSessionLRU(max_size=int(os.environ.get("SYNTRA_HOT_SESSION_LIMIT", "32")))
SCHEMA_MEMORY = SchemaMemory()
BRIEF_MANAGER = ScheduledBriefManager(STORE, SCHEMA_MEMORY)


class ResolveRequest(BaseModel):
    card_id: str
    choice_id: str


class SliceRequest(BaseModel):
    table_name: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    filters: Dict[str, List[str]] = Field(default_factory=dict)


class AskRequest(BaseModel):
    question: str
    role: str = "loader_one"
    history: List[Dict[str, str]] = Field(default_factory=list)
    active_filters: Dict[str, List[str]] = Field(default_factory=dict)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    selected_chart: Optional[Dict[str, Any]] = None
    selected_kpi: Optional[Dict[str, Any]] = None


class FeedbackRequest(BaseModel):
    turn_id: str
    rating: str
    note: Optional[str] = None


class SchemaOnlyRequest(BaseModel):
    tables: Dict[str, List[ColumnProfileSpec]]
    domain_hint: Optional[str] = None


class SchemaOverrideRequest(BaseModel):
    table_name: str
    column_name: str = ""
    role: Optional[str] = None
    aggregation: Optional[str] = None
    custom_kpi: Optional[Dict[str, Any]] = None


class AIProposalDecisionRequest(BaseModel):
    proposal_type: str  # "kpi" | "chart_titles"
    proposal_id: Optional[str] = None
    approve: bool = True


class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


def _require_auth_enabled() -> bool:
    return os.environ.get("SYNTRA_REQUIRE_AUTH", "").strip().lower() in ("1", "true", "yes")


def _get_or_restore_session(session_id: str, request: Optional[Request] = None) -> AnalysisSession:
    if request is not None:
        current_user = get_current_user_optional(request, STORE)
        enforce_workspace_access(STORE, session_id, current_user)

    cached_mem = SESSIONS.get(session_id)
    if cached_mem is not None:
        if cached_mem.schema_memory is None:
            cached_mem.schema_memory = SCHEMA_MEMORY
        return cached_mem

    cached = STORE.load_workspace_session(session_id)
    if cached is None:
        cached = SessionParquetCache.load_session(session_id)
    if cached is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found or expired.")

    meta = cached.get("metadata", {})
    session = AnalysisSession(
        raw_tables=cached["raw_tables"],
        working_tables=cached["working_tables"],
        profiles={},
        domain=cached.get("domain", "GENERAL_ANALYTICS"),
        domain_confidence=0.5,
        kpis=[],
        joins=[],
        confidence_score=0.5,
        review_cards=[],
        ingest_metadata=meta.get("ingest_metadata", {}),
        session_id=session_id,
        objective=meta.get("objective"),
        autonomy_mode=meta.get("autonomy_mode", "autonomous_supervised"),
        owner_user_id=cached.get("owner_user_id"),
    )
    session.schema_memory = SCHEMA_MEMORY
    session.resolved_reviews = dict(meta.get("resolved_reviews", {}))
    session.column_overrides = dict(meta.get("column_overrides", {}))
    session.custom_kpis = list(meta.get("custom_kpis", []))
    session.ai_proposals = dict(meta.get("ai_proposals", {}))
    session.ai_cleaning_meta = dict(meta.get("ai_cleaning_meta", {}))
    session.last_repair_diff = meta.get("last_repair_diff")
    Orchestrator.recompute_session(session)
    SESSIONS.set(session_id, session)
    return session


def _persist_session(session: AnalysisSession) -> None:
    SESSIONS.set(session.session_id, session)
    STORE.save_workspace_session(
        session_id=session.session_id,
        raw_tables=session.raw_tables,
        working_tables=session.working_tables,
        metadata={
            "resolved_reviews": session.resolved_reviews,
            "column_overrides": session.column_overrides,
            "custom_kpis": session.custom_kpis,
            "ai_proposals": getattr(session, "ai_proposals", {}) or {},
            "ai_cleaning_meta": getattr(session, "ai_cleaning_meta", {}) or {},
            "last_repair_diff": getattr(session, "last_repair_diff", None),
            "ingest_metadata": session.ingest_metadata,
            "objective": session.objective,
            "autonomy_mode": session.autonomy_mode,
        },
        owner_user_id=getattr(session, "owner_user_id", None),
        domain=session.domain,
        total_rows=sum(len(df) for df in session.working_tables.values()),
        confidence_score=session.confidence_score,
    )


@app.get("/api/v1/health")
async def health_check():
    return {"status": "ok", "active_sessions": len(SESSIONS)}


@app.get("/api/v1/ready")
async def readiness_check():
    """Verifies DuckDB execution, SQLite SchemaMemory, and durable PersistentStore readiness."""
    try:
        SCHEMA_MEMORY.list_all_contracts(limit=1)
        STORE.get_workspace_meta("__probe__")
        import duckdb
        con = duckdb.connect(":memory:")
        val = con.execute("SELECT 1").fetchone()[0]
        con.close()
        return {
            "status": "ready",
            "duckdb": val == 1,
            "schema_memory": True,
            "store": True,
            "active_sessions": len(SESSIONS),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Service not ready: {exc}")


@app.get("/api/v1/benchmark")
async def get_benchmark_summary():
    """Returns the published Verified 50-question golden evaluation score & gates."""
    return load_golden_baseline()


@app.post("/api/v1/auth/register")
async def register_user(body: RegisterRequest, response: FastAPIResponse):
    email = body.email.strip().lower()
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if STORE.get_user_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user_id = f"usr_{secrets.token_urlsafe(12)}"
    pw_hash = hash_password(body.password)
    user = STORE.create_user(user_id=user_id, email=email, display_name=body.display_name, password_hash=pw_hash)
    token = create_access_token(user_id=user["id"], email=user["email"])
    set_auth_cookie(response, token)
    return {"user": user, "token": token}


@app.post("/api/v1/auth/login")
async def login_user(body: LoginRequest, response: FastAPIResponse):
    user_row = STORE.get_user_by_email(body.email)
    if not user_row or not verify_password(body.password, user_row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    user = {
        "id": user_row["id"],
        "email": user_row["email"],
        "display_name": user_row["display_name"],
        "created_at": user_row["created_at"],
    }
    token = create_access_token(user_id=user["id"], email=user["email"])
    set_auth_cookie(response, token)
    return {"user": user, "token": token}


@app.post("/api/v1/auth/logout")
async def logout_user(response: FastAPIResponse):
    clear_auth_cookie(response)
    return {"status": "logged_out"}


@app.get("/api/v1/auth/me")
async def get_auth_me(request: Request):
    user = get_current_user_optional(request, STORE)
    return {"user": user, "require_auth": _require_auth_enabled()}


@app.get("/api/v1/workspaces")
async def list_workspaces(request: Request):
    user = require_authenticated_user(request, STORE)
    return {"workspaces": STORE.list_user_workspaces(user["id"])}


@app.delete("/api/v1/session/{session_id}")
async def delete_workspace(session_id: str, request: Request):
    user = get_current_user_optional(request, STORE)
    enforce_workspace_access(STORE, session_id, user)
    meta = STORE.get_workspace_meta(session_id)
    if meta is None and SESSIONS.get(session_id) is None and SessionParquetCache.load_session(session_id) is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    SESSIONS.pop(session_id)
    STORE.delete_workspace(session_id)
    return {"status": "deleted", "session_id": session_id}


@app.delete("/api/v1/account")
async def delete_account(request: Request, response: FastAPIResponse):
    user = require_authenticated_user(request, STORE)
    workspaces = STORE.list_user_workspaces(user["id"])
    for ws in workspaces:
        SESSIONS.pop(ws["session_id"])
    SCHEMA_MEMORY.delete_owner_contracts(f"user:{user['id']}")
    STORE.delete_user_account(user["id"])
    clear_auth_cookie(response)
    return {"status": "deleted", "user_id": user["id"], "deleted_workspaces": len(workspaces)}


@app.get("/api/v1/roles")
async def list_roles():
    return [
        {"id": r["id"], "name": r["name"], "short_label": r["short_label"]}
        for r in PROMPT_ROLES.values()
    ]


@app.get("/api/v1/contracts")
async def list_learned_contracts(limit: int = 50):
    """Returns persisted self-learning schema repair contracts."""
    return {"contracts": SCHEMA_MEMORY.list_all_contracts(limit=max(1, min(200, limit)))}


@app.get("/api/v1/session/{session_id}", response_model=DashboardSpec)
async def get_session_spec(session_id: str, request: Request):
    session = _get_or_restore_session(session_id, request=request)
    return VisualGrammarEngine.build_dashboard_spec(session)


async def _load_raw_tabs_from_form(form: Any) -> tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
    raw_tabs: Dict[str, List[List[Any]]] = {}
    ingest_metadata: Dict[str, Any] = {"skipped_lines": {}, "warnings": [], "garbled_text_detected": False}
    raw_files = [
        item
        for item in list(form.getlist("files")) + list(form.getlist("file"))
        if hasattr(item, "read")
    ]
    url_raw = form.get("url")
    url = url_raw.strip() if isinstance(url_raw, str) and url_raw.strip() else None
    sample_raw = form.get("sample")
    sample = sample_raw.strip() if isinstance(sample_raw, str) and sample_raw.strip() else None

    max_upload_bytes = 50 * 1024 * 1024
    total_upload_bytes = 0
    uploaded_payloads: List[tuple[str, bytes]] = []
    for f in raw_files:
        payload = await f.read()
        total_upload_bytes += len(payload)
        if total_upload_bytes > max_upload_bytes:
            raise HTTPException(status_code=413, detail="Uploaded payload exceeds 50 MB limit.")
        uploaded_payloads.append((getattr(f, "filename", None) or "Upload.csv", payload))

    if uploaded_payloads:
        for fname, content in uploaded_payloads:
            try:
                if fname.lower().endswith((".xlsx", ".xls", ".xlsm", ".ods")):
                    tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(content)
                else:
                    tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(content, filename=fname)
            except ValueError as exc:
                raise HTTPException(status_code=413, detail=str(exc))
            raw_tabs.update(tabs)
            ingest_metadata["skipped_lines"].update(meta.get("skipped_lines", {}))
            ingest_metadata["warnings"].extend(meta.get("warnings", []))
            if meta.get("garbled_text_detected"):
                ingest_metadata["garbled_text_detected"] = True
                ingest_metadata["encoding"] = meta.get("encoding", "latin1")
    elif url:
        tabs, meta = await SourceResolver.resolve_url(url)
        raw_tabs.update(tabs)
        ingest_metadata.update(meta)
    elif sample == "trap_demo":
        trap_path = "demo_data/enterprise_trap_audit.xlsx"
        if not os.path.exists(trap_path):
            from demo_data.generate_sample_data import generate_trap_audit_excel
            generate_trap_audit_excel(trap_path)
        with open(trap_path, "rb") as f:
            tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(f.read())
        raw_tabs.update(tabs)
        ingest_metadata.update(meta)
    elif sample == "saas_demo":
        demo_path = "demo_data/saas_growth_dirty.xlsx"
        if not os.path.exists(demo_path):
            from demo_data.generate_sample_data import generate_saas_multi_tab_excel
            generate_saas_multi_tab_excel(demo_path)
        with open(demo_path, "rb") as f:
            tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(f.read())
        raw_tabs.update(tabs)
        ingest_metadata.update(meta)
    else:
        pasted_path = "demo_data/user_pasted_orders.csv"
        with open(pasted_path, "rb") as f:
            tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(f.read(), filename="Orders.csv")
        raw_tabs.update(tabs)
        ingest_metadata.update(meta)
    return raw_tabs, ingest_metadata


@app.post("/api/v1/ingest/preview")
async def preview_ingestion(request: Request):
    """
    Pre-analysis import preview: detects sheet islands, headers, skipped rows,
    ambiguous DD/MM vs MM/DD dates, and encoding warnings before full execution.
    """
    import pandas as pd

    form = await request.form()
    try:
        raw_tabs, ingest_metadata = await _load_raw_tabs_from_form(form)
    except SourceResolutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    tables_preview: List[Dict[str, Any]] = []
    ambiguous_dates: Dict[str, Dict[str, List[str]]] = {}
    for tab_name, grid in raw_tabs.items():
        islands = SpatialExtractor.parse_raw_sheet_grid(grid, tab_name=tab_name)
        for isl in islands:
            df = isl.df
            amb = (getattr(df, "attrs", {}) or {}).get("ambiguous_dates") or {}
            if amb:
                ambiguous_dates[isl.name] = amb
            samp = df.head(5).copy()
            for col in samp.columns:
                if pd.api.types.is_datetime64_any_dtype(samp[col]):
                    samp[col] = samp[col].dt.strftime("%Y-%m-%d").where(samp[col].notna(), None)
            samp = samp.astype(object).where(pd.notna(samp), None)
            tables_preview.append({
                "table_name": isl.name,
                "source_tab": tab_name,
                "row_count": int(len(df)),
                "columns": [str(c) for c in df.columns],
                "header_row_index": int(isl.bbox[0]) if hasattr(isl, "bbox") and isl.bbox else 0,
                "sample_rows": samp.to_dict(orient="records"),
            })

    return {
        "tabs": list(raw_tabs.keys()),
        "tables": tables_preview,
        "skipped_lines": ingest_metadata.get("skipped_lines", {}),
        "warnings": ingest_metadata.get("warnings", []),
        "garbled_text_detected": bool(ingest_metadata.get("garbled_text_detected")),
        "ambiguous_dates": ambiguous_dates,
    }


@app.post("/api/v1/analyze/stream")
async def analyze_stream(request: Request):
    """
    Progressive SSE endpoint emitting four typed milestones:
    1. stage_ingestion
    2. stage_schema
    3. stage_kpis
    4. stage_complete
    """
    current_user = get_current_user_optional(request, STORE)
    if _require_auth_enabled() and current_user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    owner_user_id = current_user["id"] if current_user else None

    session_id = secrets.token_urlsafe(24)
    form = await request.form()
    objective_raw = form.get("objective")
    objective = objective_raw.strip() if isinstance(objective_raw, str) and objective_raw.strip() else None
    autonomy_raw = form.get("autonomy_mode")
    autonomy_mode = autonomy_raw.strip() if isinstance(autonomy_raw, str) and autonomy_raw.strip() else "autonomous_supervised"
    auto_apply_raw = form.get("auto_apply_learned")
    auto_apply_learned = isinstance(auto_apply_raw, str) and auto_apply_raw.strip().lower() in ("true", "1", "yes")
    auto_clean_raw = form.get("auto_clean_safe")
    auto_clean_safe = isinstance(auto_clean_raw, str) and auto_clean_raw.strip().lower() in ("true", "1", "yes")

    raw_tabs, ingest_metadata = await _load_raw_tabs_from_form(form)

    async def event_generator():
        try:
            # Stage 1: Spatial Extraction (offloaded from event loop)
            def _run_stage_1():
                extracted: Dict[str, Any] = {}
                islands_cnt: Dict[str, int] = {}
                for tab_name, grid in raw_tabs.items():
                    islands = SpatialExtractor.parse_raw_sheet_grid(grid, tab_name=tab_name)
                    islands_cnt[tab_name] = len(islands)
                    for island in islands:
                        extracted[island.name] = island.df
                return extracted, islands_cnt

            extracted_tables, island_counts = await asyncio.to_thread(_run_stage_1)

            yield {
                "event": "stage_ingestion",
                "data": json.dumps(_json_safe({
                    "session_id": session_id,
                    "tabs": list(raw_tabs.keys()),
                    "island_counts": island_counts,
                    "tables": {k: len(v) for k, v in extracted_tables.items()},
                    "total_rows": sum(len(v) for v in extracted_tables.values()),
                })),
            }
            await asyncio.sleep(0)

            # Stage 2: Schema Profiling, Safe Auto-Joins, & Domain Detection
            def _run_stage_2():
                r_copy = {k: v.copy(deep=True) for k, v in extracted_tables.items()}
                w_tables = {k: v.copy(deep=True) for k, v in extracted_tables.items()}
                init_profs = {
                    tbl: TypeFingerprinter.profile_dataframe(df, table_name=tbl)
                    for tbl, df in w_tables.items()
                }
                discovered_joins = RelationalGraph.discover_joins(w_tables, init_profs)
                Orchestrator._execute_safe_auto_joins(w_tables, init_profs, discovered_joins)

                profs = {
                    tbl: TypeFingerprinter.profile_dataframe(df, table_name=tbl)
                    for tbl, df in w_tables.items()
                }
                col_names = [c for df in w_tables.values() for c in df.columns]
                dom, dom_conf = DomainClassifier.classify_domain(
                    table_names=list(w_tables.keys()),
                    column_names=col_names,
                )
                return r_copy, w_tables, discovered_joins, profs, dom, dom_conf

            raw_copy, working_tables, joins, all_profiles, domain, domain_conf = await asyncio.to_thread(_run_stage_2)

            yield {
                "event": "stage_schema",
                "data": json.dumps(_json_safe({
                    "session_id": session_id,
                    "domain": domain,
                    "domain_confidence": domain_conf,
                    "join_topology": [j.to_dict() for j in joins],
                    "table_schemas": {
                        tbl: [p.to_dict() for p in col_dict.values()]
                        for tbl, col_dict in all_profiles.items()
                    },
                })),
            }
            await asyncio.sleep(0)

            # Stage 3: KPI Discovery & HITL Confidence Evaluation
            def _run_stage_3():
                discovered_kpis = KPIEngine.discover_kpis(all_profiles, domain=domain)
                c_score, r_cards = ConfidenceEngine.evaluate(
                    tables_count=len(working_tables),
                    profiles=all_profiles,
                    joins=joins,
                    kpis=discovered_kpis,
                    domain_confidence=domain_conf,
                    tables=working_tables,
                    ingest_metadata=ingest_metadata,
                )
                h_kpis = VisualGrammarEngine.build_scorecards(working_tables, discovered_kpis, all_profiles)
                return discovered_kpis, c_score, r_cards, h_kpis

            kpis, conf_score, review_cards, hero_kpis = await asyncio.to_thread(_run_stage_3)

            yield {
                "event": "stage_kpis",
                "data": json.dumps(_json_safe({
                    "session_id": session_id,
                    "confidence_score": conf_score,
                    "hero_kpis": hero_kpis,
                    "hitl_cards": [c.to_dict() for c in review_cards],
                })),
            }
            await asyncio.sleep(0)

            # Stage 4: Kitagawa Drivers, Anomaly Detection, Forecasts, Gemini Brief & Parquet Cache
            def _run_stage_4():
                k_drivers, anom = Orchestrator._compute_statistical_drivers(
                    working_tables, all_profiles, kpis
                )
                sess = AnalysisSession(
                    raw_tables=raw_copy,
                    working_tables=working_tables,
                    profiles=all_profiles,
                    domain=domain,
                    domain_confidence=domain_conf,
                    kpis=kpis,
                    joins=joins,
                    confidence_score=conf_score,
                    review_cards=review_cards,
                    kitagawa_drivers=k_drivers,
                    anomalies=anom,
                    ingest_metadata=ingest_metadata,
                    session_id=session_id,
                    schema_memory=SCHEMA_MEMORY,
                    objective=objective,
                    autonomy_mode=autonomy_mode,
                    owner_user_id=owner_user_id,
                )
                Orchestrator.populate_syntra_deliverables(sess)
                Orchestrator.apply_learned_contracts(sess, auto_apply=auto_apply_learned)
                if auto_clean_safe:
                    sess.apply_safe_formatting_repairs()
                Orchestrator.populate_ai_proposals(sess)
                Orchestrator.populate_cleaning_proposals(sess)
                _persist_session(sess)
                return VisualGrammarEngine.build_dashboard_spec(sess)

            spec = await asyncio.to_thread(_run_stage_4)

            yield {
                "event": "stage_complete",
                "data": spec.model_dump_json(),
            }
        except SourceResolutionError as exc:
            yield {"event": "error", "data": json.dumps({"detail": str(exc)})}
        except Exception as exc:
            import traceback
            traceback.print_exc()
            yield {"event": "error", "data": json.dumps({"detail": f"Analysis failed: {exc}"})}

    return EventSourceResponse(event_generator(), ping=5)


@app.patch("/api/v1/session/{session_id}/resolve", response_model=DashboardSpec)
async def resolve_hitl_card(session_id: str, body: ResolveRequest, request: Request):
    """
    Applies a HITL review choice to cached session working tables,
    persists updated Parquet buffers, and returns the updated DashboardSpec.
    """
    session = _get_or_restore_session(session_id, request=request)
    if session.schema_memory is None:
        session.schema_memory = SCHEMA_MEMORY
    applied = session.apply_review_resolution(body.card_id, body.choice_id)
    if not applied:
        raise HTTPException(status_code=404, detail=f"Review card '{body.card_id}' not found.")

    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.post("/api/v1/session/{session_id}/resolve-safe", response_model=DashboardSpec)
async def resolve_safe_formatting(session_id: str, request: Request):
    """
    One-click batch cleanup of low-risk formatting checks (mixed casing, boolean synonyms,
    sentinel nulls) with a single reversible Undo checkpoint.
    """
    session = _get_or_restore_session(session_id, request=request)
    if session.schema_memory is None:
        session.schema_memory = SCHEMA_MEMORY
    session.apply_safe_formatting_repairs()
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.post("/api/v1/session/{session_id}/repair-all", response_model=DashboardSpec)
async def repair_all_session_issues(
    session_id: str,
    request: Request,
    policy: str = "all_recommended",
):
    """
    One-click autonomous self-healing endpoint: resolves all open data sanity checks in
    topological dependency order under one atomic Undo checkpoint and returns the recomputed DashboardSpec.
    """
    session = _get_or_restore_session(session_id, request=request)
    if session.schema_memory is None:
        session.schema_memory = SCHEMA_MEMORY
    session.apply_all_repairs(policy=policy)
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.post("/api/v1/session/{session_id}/preview-repair")
async def preview_hitl_repair(session_id: str, body: ResolveRequest, request: Request):
    """Simulates a supervised HITL repair and returns before/after row, null, and KPI diffs."""
    session = _get_or_restore_session(session_id, request=request)
    preview = session.preview_review_resolution(body.card_id, body.choice_id)
    if preview is None:
        raise HTTPException(status_code=404, detail=f"Review card '{body.card_id}' not found.")
    return preview


@app.post("/api/v1/session/{session_id}/undo", response_model=DashboardSpec)
async def undo_hitl_repair(session_id: str, request: Request):
    """Reverts the most recent supervised HITL repair from version history."""
    session = _get_or_restore_session(session_id, request=request)
    reverted = session.undo_last_repair()
    if not reverted:
        raise HTTPException(status_code=400, detail="No repair history available to undo.")
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.get("/api/v1/session/{session_id}/ledger")
async def get_session_ledger(session_id: str, request: Request):
    """Returns the SYNTRA Analyst Workbench execution plan, provenance ledger, and version count."""
    session = _get_or_restore_session(session_id, request=request)
    return {
        "session_id": session_id,
        "objective": session.objective,
        "autonomy_mode": session.autonomy_mode,
        "plan": session.plan,
        "ledger": session.execution_ledger.to_list(),
        "version_count": len(session.dataset_versions),
    }


@app.post("/api/v1/session/{session_id}/override-schema", response_model=DashboardSpec)
async def override_session_schema(session_id: str, body: SchemaOverrideRequest, request: Request):
    """Applies user edits to a column's role, aggregation rule, or custom KPI and persists them."""
    session = _get_or_restore_session(session_id, request=request)
    if body.table_name not in session.working_tables:
        raise HTTPException(status_code=404, detail=f"Table '{body.table_name}' not found in session.")
    session.schema_memory = session.schema_memory or SchemaMemory()
    Orchestrator.apply_schema_override(
        session=session,
        table_name=body.table_name,
        column_name=body.column_name,
        new_role=body.role,
        new_aggregation=body.aggregation,
        custom_kpi=body.custom_kpi,
    )
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.get("/api/v1/session/{session_id}/report")
async def export_session_report(
    session_id: str,
    request: Request,
    format: str = "json",
    filters_json: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Exports the grounded SYNTRA Executive Report (respecting active filters) as JSON, Markdown, or Excel (.xlsx)."""
    session = _get_or_restore_session(session_id, request=request)
    parsed_filters: Dict[str, List[str]] = {}
    if filters_json:
        try:
            raw_f = json.loads(filters_json)
            if isinstance(raw_f, dict):
                parsed_filters = {str(k): [str(x) for x in v] for k, v in raw_f.items() if v}
        except Exception:
            pass
    has_scope = bool(parsed_filters or start_date or end_date)
    target_session = (
        _build_sliced_session(
            session=session,
            session_id=session_id,
            start_date=start_date,
            end_date=end_date,
            filters=parsed_filters,
        )
        if has_scope
        else session
    )
    fmt = (format or "json").lower().strip()
    if not target_session.report:
        Orchestrator.populate_syntra_deliverables(target_session)

    if fmt in ("md", "markdown"):
        md_text = ReportGenerator.to_markdown(target_session.report)
        return Response(
            content=md_text,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="verified-report-{session_id[:8]}.md"'},
        )
    if fmt == "pdf":
        spec = VisualGrammarEngine.build_dashboard_spec(target_session)
        headless_charts = render_headless_charts_from_specs(spec.charts, limit=4)
        pdf_bytes = ReportGenerator.to_pdf_bytes(
            target_session.report,
            chart_images=headless_charts,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="verified-report-{session_id[:8]}.pdf"'},
        )
    if fmt in ("xlsx", "excel"):
        xlsx_bytes = ReportGenerator.to_excel_bytes(
            working_tables=target_session.working_tables,
            report=target_session.report,
            eda_summary=target_session.eda_summary,
            ledger_entries=target_session.execution_ledger.to_list(),
        )
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="verified-workbook-{session_id[:8]}.xlsx"'},
        )
    return target_session.report


@app.get("/api/v1/session/{session_id}/rows")
async def get_session_rows(
    session_id: str,
    request: Request,
    table_name: Optional[str] = None,
    offset: int = 0,
    limit: int = 100,
):
    """
    Returns paginated raw/working rows from DuckDB for the VirtualizedInspector
    so users can inspect all rows beyond the initial 50-row preview.
    """
    import pandas as pd
    from core.query_engine import _quote_ident

    session = _get_or_restore_session(session_id, request=request)
    if not session.working_tables:
        raise HTTPException(status_code=404, detail="No tables available in session.")

    target_tbl = table_name if (table_name and table_name in session.working_tables) else next(iter(session.working_tables.keys()))
    safe_offset = max(0, offset)
    safe_limit = max(1, min(500, limit))
    total_rows = len(session.working_tables[target_tbl])

    qe = DuckDBQueryEngine({target_tbl: session.working_tables[target_tbl]}, session_id=session_id)
    try:
        qt = _quote_ident(target_tbl)
        page_df = qe.run_sql(
            f"SELECT * FROM {qt} LIMIT ? OFFSET ?",
            params=[safe_limit, safe_offset],
        )
    finally:
        qe.close()

    for col in page_df.columns:
        if pd.api.types.is_datetime64_any_dtype(page_df[col]):
            page_df[col] = page_df[col].dt.strftime("%Y-%m-%d").where(page_df[col].notna(), None)
    page_df = page_df.astype(object).where(pd.notna(page_df), None)

    return {
        "session_id": session_id,
        "table_name": target_tbl,
        "offset": safe_offset,
        "limit": safe_limit,
        "total_rows": total_rows,
        "rows": page_df.to_dict(orient="records"),
    }


def _build_sliced_session(
    session: AnalysisSession,
    session_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    filters: Optional[Dict[str, List[str]]] = None,
    table_name: Optional[str] = None,
) -> AnalysisSession:
    """Slices working tables via DuckDBQueryEngine and recomputes session intelligence on the active slice."""
    qe = DuckDBQueryEngine(session.working_tables, session_id=session_id)
    try:
        sliced_tables = {k: v.copy() for k, v in session.working_tables.items()}
        target_tables = (
            [table_name]
            if (table_name and table_name in sliced_tables)
            else list(sliced_tables.keys())
        )
        for tbl_name in target_tables:
            df = sliced_tables[tbl_name]
            date_col = VisualGrammarEngine._find_date_col(tbl_name, df, session.profiles)
            applicable_filters = {
                col: vals
                for col, vals in (filters or {}).items()
                if col in df.columns and vals
            }
            if (date_col and (start_date or end_date)) or applicable_filters:
                sliced_tables[tbl_name] = qe.slice_table(
                    table_name=tbl_name,
                    date_col=date_col,
                    start_date=start_date,
                    end_date=end_date,
                    filters=applicable_filters,
                )
    finally:
        qe.close()

    sliced_session = AnalysisSession(
        raw_tables=session.raw_tables,
        working_tables=sliced_tables,
        profiles=session.profiles,
        domain=session.domain,
        domain_confidence=session.domain_confidence,
        kpis=session.kpis,
        joins=session.joins,
        confidence_score=session.confidence_score,
        review_cards=session.review_cards,
        ingest_metadata=session.ingest_metadata,
        session_id=session_id,
        objective=session.objective,
        autonomy_mode=session.autonomy_mode,
        owner_user_id=getattr(session, "owner_user_id", None),
    )
    sliced_session.schema_memory = getattr(session, "schema_memory", SCHEMA_MEMORY)
    sliced_session.resolved_reviews = dict(session.resolved_reviews)
    sliced_session.column_overrides = dict(getattr(session, "column_overrides", {}))
    sliced_session.custom_kpis = list(getattr(session, "custom_kpis", []))
    sliced_session.ai_proposals = dict(getattr(session, "ai_proposals", {}) or {})
    sliced_session.applied_filters = {k: v for k, v in (filters or {}).items() if v}
    sliced_session.applied_date_range = {"start_date": start_date, "end_date": end_date}
    Orchestrator.recompute_session(sliced_session)
    return sliced_session


@app.post("/api/v1/session/{session_id}/slice", response_model=DashboardSpec)
async def slice_session_dashboard(session_id: str, body: SliceRequest, request: Request):
    """
    Runs parameterized DuckDB slice queries over cached session tables
    and returns a freshly computed DashboardSpec for the selected slice.
    """
    session = _get_or_restore_session(session_id, request=request)
    sliced_session = _build_sliced_session(
        session=session,
        session_id=session_id,
        start_date=body.start_date,
        end_date=body.end_date,
        filters=body.filters,
        table_name=body.table_name,
    )
    return VisualGrammarEngine.build_dashboard_spec(sliced_session)


@app.post("/api/v1/analyze/schema-only")
async def analyze_schema_only(body: SchemaOnlyRequest):
    """
    Phase 4 Zero-Trust Schema-Only Endpoint: accepts ONLY column profiles
    (zero raw rows) and returns domain classification + KPI contracts.
    """
    from core.type_fingerprinter import ColumnProfile, ColumnRole

    table_profiles: Dict[str, Dict[str, ColumnProfile]] = {}
    all_cols: List[str] = []
    for tbl_name, col_specs in body.tables.items():
        prof_map: Dict[str, ColumnProfile] = {}
        for cs in col_specs:
            all_cols.append(cs.name)
            try:
                role_enum = ColumnRole(cs.role)
            except ValueError:
                role_enum = ColumnRole.DIMENSION
            prof_map[cs.name] = ColumnProfile(
                name=cs.name,
                role=role_enum,
                dtype=cs.dtype,
                uniqueness_ratio=cs.uniqueness_ratio,
                null_ratio=cs.null_ratio,
                summary_stats={},
                is_identifier=role_enum in (ColumnRole.PRIMARY_KEY, ColumnRole.FOREIGN_KEY),
                allowed_aggregations=cs.allowed_aggregations,
            )
        table_profiles[tbl_name] = prof_map

    domain, domain_conf = DomainClassifier.classify_domain(
        table_names=list(table_profiles.keys()),
        column_names=all_cols,
    )
    if body.domain_hint:
        domain = body.domain_hint
    kpis = KPIEngine.discover_kpis(table_profiles, domain=domain)
    return {
        "privacy_mode": "schema_only",
        "raw_rows_transmitted": 0,
        "domain": domain,
        "domain_confidence": domain_conf,
        "kpis": [k.to_dict() for k in kpis],
    }


@app.get("/api/v1/session/{session_id}/conversation")
async def get_session_conversation(session_id: str, request: Request):
    """Returns persisted conversational AI Analyst turns for this session."""
    _get_or_restore_session(session_id, request=request)
    turns = ConversationStore.load_turns(session_id) or STORE.load_conversation_turns(session_id)
    return {"session_id": session_id, "turns": turns}


@app.post("/api/v1/session/{session_id}/feedback")
async def post_conversation_feedback(session_id: str, body: FeedbackRequest, request: Request):
    """Records thumbs up/down feedback on a specific AI Analyst turn."""
    _get_or_restore_session(session_id, request=request)
    try:
        updated_file = ConversationStore.record_feedback(
            session_id=session_id,
            turn_id=body.turn_id,
            rating=body.rating,
            note=body.note,
        )
        updated_db = STORE.record_conversation_feedback(
            session_id=session_id,
            turn_id=body.turn_id,
            rating=body.rating,
            note=body.note,
        )
        updated = updated_file or updated_db
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Turn '{body.turn_id}' not found.")
    return {"status": "recorded", "turn_id": body.turn_id, "rating": body.rating}


@app.post("/api/v1/session/{session_id}/ask")
async def ask_analyst(session_id: str, body: AskRequest, request: Request):
    """
    Answers a natural-language question using report-aware context (active filters, period,
    selected chart/KPI), verified DuckDB execution inside CodeSandbox, 3-state confidence grading,
    and persistent conversation storage.
    """
    session = _get_or_restore_session(session_id, request=request)
    has_slice = bool(
        (body.active_filters and any(v for v in body.active_filters.values()))
        or body.start_date
        or body.end_date
    )
    target_session = (
        _build_sliced_session(
            session=session,
            session_id=session_id,
            start_date=body.start_date,
            end_date=body.end_date,
            filters=body.active_filters,
        )
        if has_slice
        else session
    )
    existing_turns = ConversationStore.load_turns(session_id) or STORE.load_conversation_turns(session_id)
    persisted_history = body.history or [
        {"question": t.get("question", ""), "duckdb_sql": t.get("duckdb_sql", "")}
        for t in existing_turns[-6:]
    ]
    try:
        res = AnalystAgent.ask(
            session=target_session,
            question=body.question,
            role_id=body.role,
            history=persisted_history,
            active_filters=body.active_filters,
            date_range=(body.start_date, body.end_date),
            selected_chart=body.selected_chart,
            selected_kpi=body.selected_kpi,
        )
        ConversationStore.append_turn(session_id, res)
        STORE.append_conversation_turn(session_id, res)
        session.execution_ledger.record(
            step_id="conversational_ask",
            action="ask_analyst",
            engine=f"AnalystAgent ({body.role}) [{res.get('confidence_state', 'Verified')}]",
            sql_or_formula=res.get("duckdb_sql"),
            summary=f"Answered ({res.get('confidence_state', 'Verified')}): {body.question[:80]}",
        )
        return res
    except AnalystQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/session/{session_id}/ai-proposals", response_model=DashboardSpec)
async def decide_ai_proposal(session_id: str, body: AIProposalDecisionRequest, request: Request):
    """
    Supervised gate for Gemini-proposed domain KPIs and business-friendly chart titles.
    Only approved KPIs are computed deterministically by KPIEngine & DuckDB.
    """
    session = _get_or_restore_session(session_id, request=request)
    if session.schema_memory is None:
        session.schema_memory = SCHEMA_MEMORY
    applied = Orchestrator.apply_ai_proposal(
        session=session,
        proposal_type=body.proposal_type,
        proposal_id=body.proposal_id,
        approve=body.approve,
    )
    if not applied:
        raise HTTPException(status_code=404, detail="Matching AI proposal not found for session.")
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.post("/api/v1/session/{session_id}/ai-proposals/refresh", response_model=DashboardSpec)
async def refresh_ai_proposals(session_id: str, request: Request):
    """Generates fresh Gemini analytics enhancement and semantic cleaning proposals on demand."""
    session = _get_or_restore_session(session_id, request=request)
    Orchestrator.populate_ai_proposals(session, force=True)
    Orchestrator.populate_cleaning_proposals(session, force=True)
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


# ── P1: Revocable Read-Only Share Links ──────────────────────────────────────
class CreateShareLinkRequest(BaseModel):
    filters: Dict[str, List[str]] = Field(default_factory=dict)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    allow_raw_rows: bool = False
    expires_hours: Optional[int] = 168


@app.post("/api/v1/session/{session_id}/share")
async def create_share_link(session_id: str, body: CreateShareLinkRequest, request: Request):
    session = _get_or_restore_session(session_id, request=request)
    link = STORE.create_share_link(
        session_id=session_id,
        owner_user_id=getattr(session, "owner_user_id", None),
        filters=body.filters,
        start_date=body.start_date,
        end_date=body.end_date,
        allow_raw_rows=body.allow_raw_rows,
        expires_hours=body.expires_hours,
    )
    return {
        **link,
        "share_path": f"/share/{link['token']}",
    }


@app.get("/api/v1/session/{session_id}/shares")
async def list_session_shares(session_id: str, request: Request):
    _get_or_restore_session(session_id, request=request)
    return {"shares": STORE.list_share_links(session_id)}


@app.get("/api/v1/share/{token}")
async def get_shared_report(token: str):
    """
    Public read-only report endpoint for executives.
    Hides raw preview_rows by default unless allow_raw_rows was explicitly enabled.
    """
    link = STORE.get_share_link(token)
    if not link:
        raise HTTPException(status_code=404, detail="Share link not found.")
    if link.get("revoked_at") is not None:
        raise HTTPException(status_code=410, detail="Share link has been revoked.")
    if link.get("expires_at") is not None and time.time() > float(link["expires_at"]):
        raise HTTPException(status_code=410, detail="Share link has expired.")

    session = _get_or_restore_session(link["session_id"], request=None)
    has_scope = bool(link.get("filters") or link.get("start_date") or link.get("end_date"))
    target_session = (
        _build_sliced_session(
            session=session,
            session_id=session.session_id,
            start_date=link.get("start_date"),
            end_date=link.get("end_date"),
            filters=link.get("filters") or {},
        )
        if has_scope
        else session
    )
    spec_dict = VisualGrammarEngine.build_dashboard_spec(target_session).model_dump()
    if not link.get("allow_raw_rows"):
        spec_dict["preview_rows"] = {}
    spec_dict["raw_rows_hidden"] = not bool(link.get("allow_raw_rows"))
    spec_dict["share_meta"] = {
        "read_only": True,
        "allow_raw_rows": bool(link.get("allow_raw_rows")),
        "created_at": link.get("created_at"),
        "expires_at": link.get("expires_at"),
    }
    return spec_dict


@app.delete("/api/v1/share/{token_or_hash}")
async def revoke_share_link(token_or_hash: str, request: Request):
    link = STORE.get_share_link(token_or_hash)
    if not link:
        raise HTTPException(status_code=404, detail="Share link not found.")
    _get_or_restore_session(link["session_id"], request=request)
    revoked = STORE.revoke_share_link(token_or_hash)
    return {"status": "revoked" if revoked else "already_revoked"}


# ── P1: Scheduled Briefs (Email & Slack) ─────────────────────────────────────
class CreateScheduleRequest(BaseModel):
    cadence: str = "weekly"  # "daily" | "weekly" | "monthly"
    delivery_channel: str = "email"  # "email" | "slack"
    recipient_email: Optional[str] = None
    slack_webhook_url: Optional[str] = None
    source_url: Optional[str] = None
    alert_threshold_pct: Optional[float] = 10.0
    mute_alerts: bool = False


class MuteScheduleRequest(BaseModel):
    mute_alerts: bool = True


@app.get("/api/v1/session/{session_id}/schedules")
async def list_session_schedules(session_id: str, request: Request):
    _get_or_restore_session(session_id, request=request)
    return {"schedules": STORE.list_schedules(session_id)}


@app.post("/api/v1/session/{session_id}/schedules")
async def create_session_schedule(session_id: str, body: CreateScheduleRequest, request: Request):
    session = _get_or_restore_session(session_id, request=request)
    cadence = body.cadence.strip().lower()
    if cadence not in ("daily", "weekly", "monthly"):
        raise HTTPException(status_code=400, detail="Cadence must be daily, weekly, or monthly.")
    channel = body.delivery_channel.strip().lower()
    if channel not in ("email", "slack"):
        raise HTTPException(status_code=400, detail="Delivery channel must be email or slack.")
    if channel == "email":
        if not body.recipient_email or "@" not in body.recipient_email:
            raise HTTPException(status_code=400, detail="Valid recipient_email is required for email briefs.")
    if channel == "slack":
        try:
            validate_slack_webhook_url(body.slack_webhook_url or "")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if body.source_url:
        try:
            SourceResolver.validate_remote_url(body.source_url)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid source_url: {exc}")

    sched = STORE.create_schedule(
        session_id=session_id,
        owner_user_id=getattr(session, "owner_user_id", None),
        cadence=cadence,
        delivery_channel=channel,
        recipient_email=body.recipient_email.strip() if body.recipient_email else None,
        slack_webhook_url=body.slack_webhook_url.strip() if body.slack_webhook_url else None,
        source_url=body.source_url.strip() if body.source_url else None,
        alert_threshold_pct=body.alert_threshold_pct,
        mute_alerts=body.mute_alerts,
    )
    return sched


@app.patch("/api/v1/session/{session_id}/schedules/{schedule_id}/mute")
async def mute_session_schedule(session_id: str, schedule_id: str, body: MuteScheduleRequest, request: Request):
    _get_or_restore_session(session_id, request=request)
    sched = STORE.get_schedule(schedule_id)
    if not sched or sched["session_id"] != session_id:
        raise HTTPException(status_code=404, detail="Schedule not found.")
    STORE.set_schedule_mute(schedule_id, body.mute_alerts)
    return {"schedule_id": schedule_id, "mute_alerts": body.mute_alerts}


@app.delete("/api/v1/session/{session_id}/schedules/{schedule_id}")
async def delete_session_schedule(session_id: str, schedule_id: str, request: Request):
    _get_or_restore_session(session_id, request=request)
    sched = STORE.get_schedule(schedule_id)
    if not sched or sched["session_id"] != session_id:
        raise HTTPException(status_code=404, detail="Schedule not found.")
    STORE.delete_schedule(schedule_id)
    return {"status": "deleted", "schedule_id": schedule_id}


@app.post("/api/v1/session/{session_id}/schedules/{schedule_id}/run-now")
async def run_session_schedule_now(session_id: str, schedule_id: str, request: Request):
    session = _get_or_restore_session(session_id, request=request)
    sched = STORE.get_schedule(schedule_id)
    if not sched or sched["session_id"] != session_id:
        raise HTTPException(status_code=404, detail="Schedule not found.")
    return await BRIEF_MANAGER.run_schedule(schedule_id, session_override=session)


# ── Export Visual PDF Report & Automated Email Integration ───────────────────
class ChartImagePayload(BaseModel):
    chart_id: str = ""
    title: str = "Verified Chart"
    subtitle: str = ""
    data_url: str = ""


class PublishReportRequest(BaseModel):
    filters: Dict[str, List[str]] = Field(default_factory=dict)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    custom_title: Optional[str] = None
    custom_note: Optional[str] = None
    chart_images: List[ChartImagePayload] = Field(default_factory=list)
    attachment_format: Optional[str] = None  # "pdf" | "pdf+xlsx"
    auto_email: Optional[bool] = None


class EmailReportRequest(BaseModel):
    recipients: List[str] = Field(default_factory=list)
    attachment_format: str = "pdf"  # "pdf" | "pdf+xlsx"
    filters: Dict[str, List[str]] = Field(default_factory=dict)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    custom_title: Optional[str] = None
    custom_note: Optional[str] = None
    chart_images: List[ChartImagePayload] = Field(default_factory=list)


class EmailAutomationRuleRequest(BaseModel):
    recipients: List[str] = Field(default_factory=list)
    attachment_format: str = "pdf"
    trigger_on_export: bool = False
    enabled: bool = True


@app.post("/api/v1/session/{session_id}/report/publish")
async def publish_visual_report(session_id: str, body: PublishReportRequest, request: Request):
    """
    Compiles the active dashboard state (including captured client ECharts PNGs or headless fallbacks)
    into a formatted PDF report, saves the artifact, and automatically dispatches email if enabled.
    """
    session = _get_or_restore_session(session_id, request=request)
    has_scope = bool((body.filters and any(v for v in body.filters.values())) or body.start_date or body.end_date)
    target_session = (
        _build_sliced_session(
            session=session,
            session_id=session_id,
            start_date=body.start_date,
            end_date=body.end_date,
            filters=body.filters,
        )
        if has_scope
        else session
    )
    if not target_session.report:
        Orchestrator.populate_syntra_deliverables(target_session)

    validated_charts = decode_validated_chart_images([c.model_dump() for c in body.chart_images])
    if not validated_charts:
        spec = VisualGrammarEngine.build_dashboard_spec(target_session)
        validated_charts = render_headless_charts_from_specs(spec.charts, limit=4)

    custom_title = body.custom_title.strip() if body.custom_title and body.custom_title.strip() else "Verified Executive Report"
    custom_note = body.custom_note.strip() if body.custom_note and body.custom_note.strip() else None

    pdf_bytes = ReportGenerator.to_pdf_bytes(
        report=target_session.report or {},
        chart_images=validated_charts,
        custom_title=custom_title,
        custom_note=custom_note,
    )
    saved = STORE.save_published_report(
        session_id=session_id,
        title=custom_title,
        pdf_bytes=pdf_bytes,
        custom_note=custom_note,
        charts_count=len(validated_charts),
        filters=body.filters,
        start_date=body.start_date,
        end_date=body.end_date,
    )

    email_delivery: Optional[Dict[str, Any]] = None
    rule = STORE.get_email_rule(session_id)
    should_email = (
        body.auto_email
        if body.auto_email is not None
        else (bool(rule.get("enabled")) and bool(rule.get("trigger_on_export")))
    )
    if should_email and rule.get("recipients"):
        fmt = body.attachment_format or rule.get("attachment_format") or "pdf"
        try:
            email_delivery = await BRIEF_MANAGER.send_report_email(
                session=target_session,
                recipients=rule["recipients"],
                attachment_format=fmt,
                report_override=target_session.report,
                pdf_bytes=pdf_bytes,
                custom_title=custom_title,
                custom_note=custom_note,
            )
        except Exception as exc:
            email_delivery = {"status": "failed", "error": str(exc), "recipients": rule["recipients"]}

    return {
        **saved,
        "pdf_url": f"/api/v1/session/{session_id}/report/published/{saved['report_id']}",
        "email_delivery": email_delivery,
    }


@app.get("/api/v1/session/{session_id}/report/published/{report_id}")
async def download_published_report(session_id: str, report_id: str, request: Request):
    _get_or_restore_session(session_id, request=request)
    pdf_bytes = STORE.get_published_report_bytes(session_id, report_id)
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Published report PDF not found.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="verified-report-{session_id[:8]}.pdf"'},
    )


@app.post("/api/v1/session/{session_id}/report/email")
async def email_session_report(session_id: str, body: EmailReportRequest, request: Request):
    """Generates a visual PDF report (+ optional Excel workbook) and emails it to recipients immediately."""
    session = _get_or_restore_session(session_id, request=request)
    has_scope = bool((body.filters and any(v for v in body.filters.values())) or body.start_date or body.end_date)
    target_session = (
        _build_sliced_session(
            session=session,
            session_id=session_id,
            start_date=body.start_date,
            end_date=body.end_date,
            filters=body.filters,
        )
        if has_scope
        else session
    )
    if not target_session.report:
        Orchestrator.populate_syntra_deliverables(target_session)

    validated_charts = decode_validated_chart_images([c.model_dump() for c in body.chart_images])
    if not validated_charts:
        spec = VisualGrammarEngine.build_dashboard_spec(target_session)
        validated_charts = render_headless_charts_from_specs(spec.charts, limit=4)

    custom_title = body.custom_title.strip() if body.custom_title and body.custom_title.strip() else "Verified Executive Report"
    custom_note = body.custom_note.strip() if body.custom_note and body.custom_note.strip() else None
    pdf_bytes = ReportGenerator.to_pdf_bytes(
        report=target_session.report or {},
        chart_images=validated_charts,
        custom_title=custom_title,
        custom_note=custom_note,
    )
    try:
        return await BRIEF_MANAGER.send_report_email(
            session=target_session,
            recipients=body.recipients,
            attachment_format=body.attachment_format,
            report_override=target_session.report,
            pdf_bytes=pdf_bytes,
            custom_title=custom_title,
            custom_note=custom_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Email delivery failed: {exc}")


@app.get("/api/v1/session/{session_id}/email-automation")
async def get_session_email_automation(session_id: str, request: Request):
    _get_or_restore_session(session_id, request=request)
    return {
        "rule": STORE.get_email_rule(session_id),
        "email_provider": BRIEF_MANAGER.get_email_provider_status(),
    }


@app.put("/api/v1/session/{session_id}/email-automation")
async def update_session_email_automation(session_id: str, body: EmailAutomationRuleRequest, request: Request):
    _get_or_restore_session(session_id, request=request)
    rule = STORE.upsert_email_rule(
        session_id=session_id,
        recipients=body.recipients,
        attachment_format=body.attachment_format,
        trigger_on_export=body.trigger_on_export,
        enabled=body.enabled,
    )
    return {
        "rule": rule,
        "email_provider": BRIEF_MANAGER.get_email_provider_status(),
    }


@app.get("/api/v1/session/{session_id}/deliveries")
async def list_session_deliveries(session_id: str, request: Request, limit: int = 25):
    _get_or_restore_session(session_id, request=request)
    return {"deliveries": STORE.list_delivery_logs(session_id, limit=limit)}


# ── P2: dbt / Semantic-Model Export & Gated Database Connectors ──────────────
@app.get("/api/v1/session/{session_id}/contracts/export")
async def export_session_contracts(session_id: str, request: Request, format: str = "dbt"):
    session = _get_or_restore_session(session_id, request=request)
    fmt = (format or "dbt").strip().lower()
    if fmt == "semantic":
        yaml_text = ContractExporter.to_semantic_model_yaml(session)
        filename = f"verified-semantic-model-{session_id[:8]}.yml"
    else:
        yaml_text = ContractExporter.to_dbt_schema_yaml(session)
        filename = f"verified-dbt-schema-{session_id[:8]}.yml"
    return Response(
        content=yaml_text,
        media_type="application/x-yaml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class ConnectorQueryRequest(BaseModel):
    dsn: str
    sql: str
    max_rows: Optional[int] = 10000


@app.get("/api/v1/connectors/status")
async def connectors_status():
    return get_connector_status()


@app.post("/api/v1/connectors/preview")
async def connector_query_preview(body: ConnectorQueryRequest, request: Request):
    if _require_auth_enabled():
        require_authenticated_user(request, STORE)
    try:
        df, meta = ReadOnlyDBConnector.fetch_dataframe(
            dsn=body.dsn,
            sql=body.sql,
            max_rows=body.max_rows,
        )
        return {
            **meta,
            "columns": list(df.columns),
            "preview_rows": df.head(50).to_dict(orient="records"),
        }
    except ConnectorDisabledError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except UnsafeConnectorQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connector query failed: {exc}")
