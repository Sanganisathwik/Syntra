"""
FastAPI Progressive SSE Streaming, HITL Override, and DuckDB Slice API.
"""

import json
import os
import secrets
from typing import Dict, List, Any, Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse
import asyncio

from core.analyst_agent import AnalystAgent, AnalystQueryError
from core.confidence_engine import ConfidenceEngine
from core.conversation_store import ConversationStore
from core.prompts import PROMPT_ROLES
from core.dashboard_spec import ColumnProfileSpec, DashboardSpec
from core.kpi_engine import KPIEngine
from core.orchestrator import AnalysisSession, Orchestrator
from core.query_engine import DuckDBQueryEngine, SessionParquetCache
from core.relational_graph import RelationalGraph
from core.report_generator import ReportGenerator
from core.schema_memory import SchemaMemory
from core.semantic_domain import DomainClassifier
from core.spatial_extractor import SpatialExtractor
from core.type_fingerprinter import TypeFingerprinter
from core.visual_grammar import VisualGrammarEngine
from ingestion.sheet_loader import SheetLoader
from ingestion.source_resolver import SourceResolver, SourceResolutionError


app = FastAPI(
    title="SYNTRA API",
    version="2.0.0",
    description="Autonomous AI Data Analyst with progressive SSE, HITL repairs, and DuckDB slicing.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory session store backed by ephemeral Parquet cache
SESSIONS: Dict[str, AnalysisSession] = {}
SCHEMA_MEMORY = SchemaMemory()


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


def _get_or_restore_session(session_id: str) -> AnalysisSession:
    if session_id in SESSIONS:
        return SESSIONS[session_id]

    cached = SessionParquetCache.load_session(session_id)
    if cached is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found or expired.")

    meta = cached.get("metadata", {})
    session = AnalysisSession(
        raw_tables=cached["raw_tables"],
        working_tables=cached["working_tables"],
        profiles={},
        domain="GENERAL_ANALYTICS",
        domain_confidence=0.5,
        kpis=[],
        joins=[],
        confidence_score=0.5,
        review_cards=[],
        ingest_metadata=meta.get("ingest_metadata", {}),
        session_id=session_id,
        objective=meta.get("objective"),
        autonomy_mode=meta.get("autonomy_mode", "autonomous_supervised"),
    )
    session.resolved_reviews = dict(meta.get("resolved_reviews", {}))
    session.column_overrides = dict(meta.get("column_overrides", {}))
    session.custom_kpis = list(meta.get("custom_kpis", []))
    session.ai_proposals = dict(meta.get("ai_proposals", {}))
    session.last_repair_diff = meta.get("last_repair_diff")
    Orchestrator.recompute_session(session)
    SESSIONS[session_id] = session
    return session


def _persist_session(session: AnalysisSession) -> None:
    SESSIONS[session.session_id] = session
    SessionParquetCache.save_session(
        session_id=session.session_id,
        raw_tables=session.raw_tables,
        working_tables=session.working_tables,
        metadata={
            "resolved_reviews": session.resolved_reviews,
            "column_overrides": session.column_overrides,
            "custom_kpis": session.custom_kpis,
            "ai_proposals": getattr(session, "ai_proposals", {}) or {},
            "last_repair_diff": getattr(session, "last_repair_diff", None),
            "ingest_metadata": session.ingest_metadata,
            "objective": session.objective,
            "autonomy_mode": session.autonomy_mode,
        },
    )


@app.get("/api/v1/health")
async def health_check():
    return {"status": "ok", "active_sessions": len(SESSIONS)}


@app.get("/api/v1/ready")
async def readiness_check():
    """Verifies DuckDB execution and SQLite SchemaMemory persistence are ready."""
    try:
        SCHEMA_MEMORY.list_all_contracts(limit=1)
        import duckdb
        con = duckdb.connect(":memory:")
        val = con.execute("SELECT 1").fetchone()[0]
        con.close()
        return {"status": "ready", "duckdb": val == 1, "schema_memory": True, "active_sessions": len(SESSIONS)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Service not ready: {exc}")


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
async def get_session_spec(session_id: str):
    session = _get_or_restore_session(session_id)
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
    session_id = secrets.token_urlsafe(24)
    form = await request.form()
    objective_raw = form.get("objective")
    objective = objective_raw.strip() if isinstance(objective_raw, str) and objective_raw.strip() else None
    autonomy_raw = form.get("autonomy_mode")
    autonomy_mode = autonomy_raw.strip() if isinstance(autonomy_raw, str) and autonomy_raw.strip() else "autonomous_supervised"
    auto_apply_raw = form.get("auto_apply_learned")
    auto_apply_learned = isinstance(auto_apply_raw, str) and auto_apply_raw.strip().lower() in ("true", "1", "yes")

    raw_tabs, ingest_metadata = await _load_raw_tabs_from_form(form)

    async def event_generator():
        try:

            # Stage 1: Spatial Extraction
            extracted_tables = {}
            island_counts: Dict[str, int] = {}
            for tab_name, grid in raw_tabs.items():
                islands = SpatialExtractor.parse_raw_sheet_grid(grid, tab_name=tab_name)
                island_counts[tab_name] = len(islands)
                for island in islands:
                    extracted_tables[island.name] = island.df

            yield {
                "event": "stage_ingestion",
                "data": json.dumps({
                    "session_id": session_id,
                    "tabs": list(raw_tabs.keys()),
                    "island_counts": island_counts,
                    "tables": {k: len(v) for k, v in extracted_tables.items()},
                    "total_rows": sum(len(v) for v in extracted_tables.values()),
                }),
            }
            await asyncio.sleep(0)

            # Stage 2: Schema Profiling, Safe Auto-Joins, & Domain Detection
            raw_copy = {k: v.copy(deep=True) for k, v in extracted_tables.items()}
            working_tables = {k: v.copy(deep=True) for k, v in extracted_tables.items()}
            initial_profiles = {
                tbl: TypeFingerprinter.profile_dataframe(df, table_name=tbl)
                for tbl, df in working_tables.items()
            }
            joins = RelationalGraph.discover_joins(working_tables, initial_profiles)
            Orchestrator._execute_safe_auto_joins(working_tables, initial_profiles, joins)

            all_profiles = {
                tbl: TypeFingerprinter.profile_dataframe(df, table_name=tbl)
                for tbl, df in working_tables.items()
            }
            all_col_names = [c for df in working_tables.values() for c in df.columns]
            domain, domain_conf = DomainClassifier.classify_domain(
                table_names=list(working_tables.keys()),
                column_names=all_col_names,
            )

            yield {
                "event": "stage_schema",
                "data": json.dumps({
                    "session_id": session_id,
                    "domain": domain,
                    "domain_confidence": domain_conf,
                    "join_topology": [j.to_dict() for j in joins],
                    "table_schemas": {
                        tbl: [p.to_dict() for p in col_dict.values()]
                        for tbl, col_dict in all_profiles.items()
                    },
                }),
            }
            await asyncio.sleep(0)

            # Stage 3: KPI Discovery & HITL Confidence Evaluation
            kpis = KPIEngine.discover_kpis(all_profiles, domain=domain)
            conf_score, review_cards = ConfidenceEngine.evaluate(
                tables_count=len(working_tables),
                profiles=all_profiles,
                joins=joins,
                kpis=kpis,
                domain_confidence=domain_conf,
                tables=working_tables,
                ingest_metadata=ingest_metadata,
            )
            hero_kpis = VisualGrammarEngine.build_scorecards(working_tables, kpis, all_profiles)

            yield {
                "event": "stage_kpis",
                "data": json.dumps({
                    "session_id": session_id,
                    "confidence_score": conf_score,
                    "hero_kpis": hero_kpis,
                    "hitl_cards": [c.to_dict() for c in review_cards],
                }),
            }
            await asyncio.sleep(0)

            # Stage 4: Kitagawa Drivers, Anomaly Detection, Forecasts, & Parquet Cache
            kitagawa_drivers, anomalies = Orchestrator._compute_statistical_drivers(
                working_tables, all_profiles, kpis
            )
            session = AnalysisSession(
                raw_tables=raw_copy,
                working_tables=working_tables,
                profiles=all_profiles,
                domain=domain,
                domain_confidence=domain_conf,
                kpis=kpis,
                joins=joins,
                confidence_score=conf_score,
                review_cards=review_cards,
                kitagawa_drivers=kitagawa_drivers,
                anomalies=anomalies,
                ingest_metadata=ingest_metadata,
                session_id=session_id,
                schema_memory=SCHEMA_MEMORY,
                objective=objective,
                autonomy_mode=autonomy_mode,
            )
            Orchestrator.populate_syntra_deliverables(session)
            Orchestrator.apply_learned_contracts(session, auto_apply=auto_apply_learned)
            Orchestrator.populate_ai_proposals(session)
            Orchestrator.populate_cleaning_proposals(session)
            _persist_session(session)
            spec = VisualGrammarEngine.build_dashboard_spec(session)

            yield {
                "event": "stage_complete",
                "data": spec.model_dump_json(),
            }
        except SourceResolutionError as exc:
            yield {"event": "error", "data": json.dumps({"detail": str(exc)})}
        except Exception as exc:
            yield {"event": "error", "data": json.dumps({"detail": f"Analysis failed: {exc}"})}

    return EventSourceResponse(event_generator())


@app.patch("/api/v1/session/{session_id}/resolve", response_model=DashboardSpec)
async def resolve_hitl_card(session_id: str, body: ResolveRequest):
    """
    Applies a HITL review choice to cached session working tables,
    persists updated Parquet buffers, and returns the updated DashboardSpec.
    """
    session = _get_or_restore_session(session_id)
    if session.schema_memory is None:
        session.schema_memory = SCHEMA_MEMORY
    applied = session.apply_review_resolution(body.card_id, body.choice_id)
    if not applied:
        raise HTTPException(status_code=404, detail=f"Review card '{body.card_id}' not found.")

    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.post("/api/v1/session/{session_id}/preview-repair")
async def preview_hitl_repair(session_id: str, body: ResolveRequest):
    """Simulates a supervised HITL repair and returns before/after row, null, and KPI diffs."""
    session = _get_or_restore_session(session_id)
    preview = session.preview_review_resolution(body.card_id, body.choice_id)
    if preview is None:
        raise HTTPException(status_code=404, detail=f"Review card '{body.card_id}' not found.")
    return preview


@app.post("/api/v1/session/{session_id}/undo", response_model=DashboardSpec)
async def undo_hitl_repair(session_id: str):
    """Reverts the most recent supervised HITL repair from version history."""
    session = _get_or_restore_session(session_id)
    reverted = session.undo_last_repair()
    if not reverted:
        raise HTTPException(status_code=400, detail="No repair history available to undo.")
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)


@app.get("/api/v1/session/{session_id}/ledger")
async def get_session_ledger(session_id: str):
    """Returns the SYNTRA Analyst Workbench execution plan, provenance ledger, and version count."""
    session = _get_or_restore_session(session_id)
    return {
        "session_id": session_id,
        "objective": session.objective,
        "autonomy_mode": session.autonomy_mode,
        "plan": session.plan,
        "ledger": session.execution_ledger.to_list(),
        "version_count": len(session.dataset_versions),
    }


@app.post("/api/v1/session/{session_id}/override-schema", response_model=DashboardSpec)
async def override_session_schema(session_id: str, body: SchemaOverrideRequest):
    """Applies user edits to a column's role, aggregation rule, or custom KPI and persists them."""
    session = _get_or_restore_session(session_id)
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
    format: str = "json",
    filters_json: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Exports the grounded SYNTRA Executive Report (respecting active filters) as JSON, Markdown, or Excel (.xlsx)."""
    session = _get_or_restore_session(session_id)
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
            headers={"Content-Disposition": f'attachment; filename="syntra-report-{session_id[:8]}.md"'},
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
            headers={"Content-Disposition": f'attachment; filename="syntra-workbook-{session_id[:8]}.xlsx"'},
        )
    return target_session.report


@app.get("/api/v1/session/{session_id}/rows")
async def get_session_rows(
    session_id: str,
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

    session = _get_or_restore_session(session_id)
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
    )
    sliced_session.resolved_reviews = dict(session.resolved_reviews)
    sliced_session.column_overrides = dict(getattr(session, "column_overrides", {}))
    sliced_session.custom_kpis = list(getattr(session, "custom_kpis", []))
    sliced_session.ai_proposals = dict(getattr(session, "ai_proposals", {}) or {})
    sliced_session.applied_filters = {k: v for k, v in (filters or {}).items() if v}
    sliced_session.applied_date_range = {"start_date": start_date, "end_date": end_date}
    Orchestrator.recompute_session(sliced_session)
    return sliced_session


@app.post("/api/v1/session/{session_id}/slice", response_model=DashboardSpec)
async def slice_session_dashboard(session_id: str, body: SliceRequest):
    """
    Runs parameterized DuckDB slice queries over cached session tables
    and returns a freshly computed DashboardSpec for the selected slice.
    """
    session = _get_or_restore_session(session_id)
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
async def get_session_conversation(session_id: str):
    """Returns persisted conversational AI Analyst turns for this session."""
    _get_or_restore_session(session_id)
    return {"session_id": session_id, "turns": ConversationStore.load_turns(session_id)}


@app.post("/api/v1/session/{session_id}/feedback")
async def post_conversation_feedback(session_id: str, body: FeedbackRequest):
    """Records thumbs up/down feedback on a specific AI Analyst turn."""
    _get_or_restore_session(session_id)
    try:
        updated = ConversationStore.record_feedback(
            session_id=session_id,
            turn_id=body.turn_id,
            rating=body.rating,
            note=body.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Turn '{body.turn_id}' not found.")
    return {"status": "recorded", "turn_id": body.turn_id, "rating": body.rating}


@app.post("/api/v1/session/{session_id}/ask")
async def ask_analyst(session_id: str, body: AskRequest):
    """
    Answers a natural-language question using report-aware context (active filters, period,
    selected chart/KPI), verified DuckDB execution inside CodeSandbox, 3-state confidence grading,
    and persistent conversation storage.
    """
    session = _get_or_restore_session(session_id)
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
    persisted_history = body.history or [
        {"question": t.get("question", ""), "duckdb_sql": t.get("duckdb_sql", "")}
        for t in ConversationStore.load_turns(session_id)[-6:]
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
async def decide_ai_proposal(session_id: str, body: AIProposalDecisionRequest):
    """
    Supervised gate for Gemini-proposed domain KPIs and business-friendly chart titles.
    Only approved KPIs are computed deterministically by KPIEngine & DuckDB.
    """
    session = _get_or_restore_session(session_id)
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
async def refresh_ai_proposals(session_id: str):
    """Generates fresh Gemini analytics enhancement and semantic cleaning proposals on demand."""
    session = _get_or_restore_session(session_id)
    Orchestrator.populate_ai_proposals(session, force=True)
    Orchestrator.populate_cleaning_proposals(session, force=True)
    _persist_session(session)
    return VisualGrammarEngine.build_dashboard_spec(session)
