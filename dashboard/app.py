"""
Enterprise Autonomous AI Data Analyst - Staging & Internal Verification Harness.
Patched for deterministic session state hashing, live session bindings, and clean Streamlit containers.
"""

import hashlib
import os
import streamlit as st
import pandas as pd
from core.orchestrator import Orchestrator, AnalysisSession
from core.visual_grammar import VisualGrammarEngine
from core.prompts import PROMPT_ROLES
from ingestion.sheet_loader import SheetLoader


st.set_page_config(
    page_title="SYNTRA — Autonomous AI Data Analyst",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="expanded",
)


def render_html(html_str: str):
    """Renders HTML without triggering Markdown's 4-space code block parser."""
    lines = [
        line.strip()
        for line in html_str.strip().splitlines()
        if not line.strip().startswith("<!--") and line.strip() != ""
    ]
    st.markdown("".join(lines), unsafe_allow_html=True)


render_html("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
    }

    .airlume-hero-wrapper {
        background: radial-gradient(130% 120% at 50% 0%, #1E3A8A 0%, #0F172A 45%, #050814 100%);
        border: 1px solid rgba(59, 130, 246, 0.25);
        border-radius: 20px;
        padding: 36px 32px;
        margin-bottom: 24px;
        color: #FFFFFF;
    }
    .hero-nav {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 24px;
    }
    .hero-brand {
        font-size: 1.35rem;
        font-weight: 800;
        color: #FFFFFF;
    }
    .hero-badge-pill {
        background: rgba(37, 99, 235, 0.25);
        border: 1px solid rgba(96, 165, 250, 0.4);
        padding: 5px 14px;
        border-radius: 9999px;
        font-size: 0.78rem;
        font-weight: 700;
        color: #93C5FD;
    }
    .hero-headline {
        font-size: 2.2rem;
        font-weight: 800;
        color: #FFFFFF;
        text-align: center;
        margin-bottom: 10px;
    }
    .hero-subhead {
        font-size: 0.95rem;
        color: #94A3B8;
        text-align: center;
        margin-bottom: 28px;
    }
    .glass-cards-grid {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 16px;
    }
    .floating-glass-card {
        background: rgba(15, 23, 42, 0.75);
        border: 1px solid rgba(255, 255, 255, 0.14);
        border-radius: 14px;
        padding: 18px;
        color: #FFFFFF;
    }
    .glass-card-center {
        background: rgba(255, 255, 255, 0.96);
        color: #0F172A;
    }
    .bento-card {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 18px;
    }
    .bento-card-primary {
        background: linear-gradient(135deg, #1E40AF 0%, #2563EB 100%);
        border: 1px solid #1D4ED8;
        color: #FFFFFF;
    }
    .bento-kpi-title {
        font-size: 0.75rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748B;
        margin-bottom: 4px;
    }
    .bento-card-primary .bento-kpi-title { color: #BFDBFE; }
    .bento-kpi-value {
        font-size: 1.75rem;
        font-weight: 800;
        color: #0F172A;
        margin-bottom: 4px;
    }
    .bento-card-primary .bento-kpi-value { color: #FFFFFF; }
    .bento-kpi-sub {
        font-size: 0.78rem;
        color: #64748B;
    }
    .bento-card-primary .bento-kpi-sub { color: #DBEAFE; }
    .hitl-toast {
        background: #FFFBEB;
        border: 1px solid #FCD34D;
        border-radius: 12px;
        padding: 16px 20px;
        margin-bottom: 16px;
    }
</style>
""")


def init_session_state():
    if "session" not in st.session_state:
        st.session_state.session = None
    if "file_hash" not in st.session_state:
        st.session_state.file_hash = None


init_session_state()


def _ingest_with_hash(payload_bytes: bytes, content_hash: str, loader_fn):
    if st.session_state.file_hash == content_hash and st.session_state.session is not None:
        return
    raw_tabs, ingest_meta = loader_fn(payload_bytes)
    st.session_state.session = Orchestrator.ingest_and_analyze(raw_tabs, ingest_metadata=ingest_meta)
    st.session_state.file_hash = content_hash


# ----------------- SIDEBAR CONTROLS -----------------
with st.sidebar:
    st.markdown("### ✦ SYNTRA")
    st.caption("Staging Harness — Verified Numbers")
    st.markdown("---")

    st.subheader("Data Ingestion")
    load_user_data = st.button("📥 Load Pasted Orders Dataset", use_container_width=True)
    use_demo = st.button("🚀 Load Dirty SaaS Demo (3 Tabs)", use_container_width=True)

    uploaded_files = st.file_uploader(
        "Upload Spreadsheets (.xlsx, .csv)",
        type=["xlsx", "xls", "csv"],
        accept_multiple_files=True,
    )

    if load_user_data:
        pasted_path = "demo_data/user_pasted_orders.csv"
        with open(pasted_path, "rb") as f:
            b = f.read()
        h = hashlib.sha256(b"demo_pasted:" + b).hexdigest()
        st.session_state.file_hash = None  # Explicit reload
        _ingest_with_hash(
            b,
            h,
            lambda data: SheetLoader.load_from_csv_bytes_with_meta(data, filename="Pasted_Orders.csv"),
        )
        st.success("Loaded Pasted Orders Dataset!")

    elif use_demo:
        demo_path = "demo_data/saas_growth_dirty.xlsx"
        if not os.path.exists(demo_path):
            from demo_data.generate_sample_data import generate_saas_multi_tab_excel
            generate_saas_multi_tab_excel(demo_path)

        with open(demo_path, "rb") as f:
            b = f.read()
        h = hashlib.sha256(b"demo_saas:" + b).hexdigest()
        st.session_state.file_hash = None  # Explicit reload
        _ingest_with_hash(b, h, SheetLoader.load_from_excel_bytes_with_meta)
        st.success("Loaded & Profiled Dirty SaaS Multi-Tab Sheet!")

    elif uploaded_files:
        hasher = hashlib.sha256()
        file_payloads = []
        for uploaded_file in uploaded_files:
            content = uploaded_file.getvalue()
            hasher.update(uploaded_file.name.encode("utf-8"))
            hasher.update(content)
            file_payloads.append((uploaded_file.name, content))
        combined_hash = hasher.hexdigest()

        if st.session_state.file_hash != combined_hash:
            raw_tabs = {}
            combined_meta = {"skipped_lines": {}, "warnings": []}
            for fname, content in file_payloads:
                if fname.endswith((".xlsx", ".xls")):
                    tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(content)
                else:
                    tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(content, filename=fname)
                raw_tabs.update(tabs)
                combined_meta["skipped_lines"].update(meta.get("skipped_lines", {}))
                combined_meta["warnings"].extend(meta.get("warnings", []))

            with st.spinner("Auditing Schemas, Inferring Joins & Extracting KPIs..."):
                st.session_state.session = Orchestrator.ingest_and_analyze(
                    raw_tabs, ingest_metadata=combined_meta
                )
                st.session_state.file_hash = combined_hash

    st.markdown("---")
    with st.expander("🧠 Active Reasoning Roles (Loaders)", expanded=False):
        role_keys = list(PROMPT_ROLES.keys())
        selected_role = st.selectbox(
            "Active Persona",
            options=role_keys,
            format_func=lambda k: PROMPT_ROLES[k]["short_label"],
        )
        st.text_area(
            f"{PROMPT_ROLES[selected_role]['name']} Prompt",
            value=PROMPT_ROLES[selected_role]["prompt"],
            height=180,
            disabled=True,
        )

    if st.session_state.session:
        sess: AnalysisSession = st.session_state.session
        st.subheader("Active Topology")
        st.write(f"**Archetype:** `{sess.domain}`")
        st.write(f"**Confidence:** `{sess.confidence_score:.0%}`")
        st.write(f"**Discovered Tables:** `{len(sess.tables)}`")
        st.write(f"**Discovered Relational Joins:** `{len(sess.joins)}`")


# Auto-load Pasted Orders dataset by default only once if no session exists
if st.session_state.session is None:
    pasted_path = "demo_data/user_pasted_orders.csv"
    if os.path.exists(pasted_path):
        with open(pasted_path, "rb") as f:
            b = f.read()
        _ingest_with_hash(
            b,
            hashlib.sha256(b"default_pasted:" + b).hexdigest(),
            lambda data: SheetLoader.load_from_csv_bytes_with_meta(data, filename="Pasted_Orders.csv"),
        )


session: AnalysisSession = st.session_state.session
if not session:
    st.info("Upload a spreadsheet in the sidebar to begin autonomous analysis.")
else:
    conf = session.confidence_score
    total_rows = sum(len(df) for df in session.tables.values())
    unresolved_cards = [c for c in session.review_cards if c.card_id not in session.resolved_reviews]
    health_status = "Autonomous" if session.is_autonomous() else f"{len(unresolved_cards)} Flag(s) Pending"
    health_color = "#34D399" if session.is_autonomous() else "#FBBF24"
    radar_headline = f"{len(unresolved_cards)} Flagged" if unresolved_cards else "All Clear"
    radar_detail = (
        unresolved_cards[0].title
        if unresolved_cards
        else f"{len(session.resolved_reviews)} repair(s) applied • Invariants verified"
    )
    domain_display = session.domain.replace("_", " ").title()

    # ==============================================================================
    # SECTION 1: LIVE HERO SECTION (NO HARDCODED METRICS)
    # ==============================================================================
    hero_html = f"""
    <div class="airlume-hero-wrapper">
        <div class="hero-nav">
            <div class="hero-brand">
                <span style="color:#60A5FA;">✦</span> SYNTRA
            </div>
            <div class="hero-badge-pill">
                <span>●</span> {domain_display} Intelligence
            </div>
            <div style="color:#94A3B8; font-size:0.85rem; font-weight:600;">
                System Confidence: <span style="color:#60A5FA;">{conf:.0%}</span>
            </div>
        </div>
        <div class="hero-headline">Autonomous Revenue &amp; Integrity Audit</div>
        <div class="hero-subhead">
            Profiled {len(session.tables)} table(s) and {total_rows:,} rows under strict metric aggregation contracts.
        </div>
        <div class="glass-cards-grid">
            <div class="floating-glass-card">
                <div style="font-size:0.72rem; color:#94A3B8; text-transform:uppercase; font-weight:700;">System Confidence</div>
                <div style="font-size:1.6rem; font-weight:800; margin:6px 0;">{conf:.0%} <span style="font-size:0.82rem; color:{health_color};">● {health_status}</span></div>
                <div style="font-size:0.78rem; color:#94A3B8;">Domain Match: {session.domain_confidence:.0%} ({domain_display})</div>
            </div>
            <div class="floating-glass-card glass-card-center">
                <div style="font-size:0.72rem; font-weight:800; color:#2563EB; text-transform:uppercase;">Live Ingestion State</div>
                <div style="font-size:1.15rem; font-weight:800; color:#0F172A; margin:6px 0;">{total_rows:,} Rows Across {len(session.tables)} Table(s)</div>
                <div style="font-size:0.78rem; color:#64748B;">Cross-Tab Edges: <b>{len(session.joins)}</b> | Tracked KPIs: <b>{len(session.kpis)}</b></div>
            </div>
            <div class="floating-glass-card">
                <div style="font-size:0.72rem; color:#94A3B8; text-transform:uppercase; font-weight:700;">Integrity Radar</div>
                <div style="font-size:1.6rem; font-weight:800; color:#F59E0B; margin:6px 0;">{radar_headline}</div>
                <div style="font-size:0.78rem; color:#94A3B8;">{radar_detail}</div>
            </div>
        </div>
    </div>
    """
    render_html(hero_html)

    # ==============================================================================
    # SECTION 2: HUMAN IN THE LOOP (HITL) NOTIFICATION TOAST
    # ==============================================================================
    if unresolved_cards:
        lead_card = unresolved_cards[0]
        toast_html = f"""
        <div class="hitl-toast">
            <div style="font-size:0.95rem; font-weight:800; color:#B45309;">
                ⚠️ Action Required: {len(unresolved_cards)} Data Integrity Issue(s) Detected
            </div>
            <div style="font-size:0.84rem; color:#92400E; margin-top:4px;">
                <b>{lead_card.title}:</b> {lead_card.description}
            </div>
        </div>
        """
        render_html(toast_html)

        with st.expander("🛠️ Review & Confirm Data Integrity Actions", expanded=True):
            for card in unresolved_cards:
                st.markdown(f"**{card.title}**")
                st.caption(card.description)
                option_labels = [opt["label"] for opt in card.options]
                choice = st.radio(
                    f"Resolution for: {card.title}",
                    options=option_labels,
                    key=f"radio_{card.card_id}",
                    label_visibility="collapsed",
                )

                if st.button(f"Apply Resolution for {card.title}", key=f"btn_{card.card_id}"):
                    selected_opt = next(opt["id"] for opt in card.options if opt["label"] == choice)
                    session.apply_review_resolution(card.card_id, selected_opt)
                    st.rerun()
                st.markdown("---")

    # ==============================================================================
    # SECTION 3: MULTI-ROW BENTO KPI GRID (ALL DISCOVERED VERIFIED METRICS)
    # ==============================================================================
    scorecards = VisualGrammarEngine.build_scorecards(session.tables, session.kpis, session.profiles)
    for row_start in range(0, len(scorecards), 4):
        row_cards = scorecards[row_start : row_start + 4]
        cols_bento = st.columns(max(1, len(row_cards)))
        for j, sc in enumerate(row_cards):
            with cols_bento[j]:
                is_primary = (row_start == 0 and j == 0)
                card_class = "bento-card bento-card-primary" if is_primary else "bento-card"
                card_html = f"""
                <div class="{card_class}">
                    <div class="bento-kpi-title">{sc['display_name']} · {sc['contract_badge']}</div>
                    <div class="bento-kpi-value">{sc['value_formatted']}</div>
                    <div class="bento-kpi-sub">
                        <span>{sc['pct_formatted']}</span> • <span>Prev: {sc['prev_formatted']}</span> • <b>{sc['role']}</b>
                    </div>
                </div>
                """
                render_html(card_html)
        st.markdown("<br>", unsafe_allow_html=True)

    # ==============================================================================
    # SECTION 4: MULTI-DIMENSIONAL POWER BI VISUALIZATION DECK
    # ==============================================================================
    import plotly.graph_objects as go

    dash_spec = VisualGrammarEngine.build_dashboard_spec(session)
    traj_specs = [c for c in dash_spec.charts if c.chart_type == "trajectory_forecast"]
    cat_specs = [c for c in dash_spec.charts if c.chart_type != "trajectory_forecast"]

    for idx in range(0, len(cat_specs), 2):
        pair = cat_specs[idx : idx + 2]
        cols_pair = st.columns(len(pair))
        for col_widget, cspec in zip(cols_pair, pair):
            with col_widget:
                with st.container(border=True):
                    st.subheader(cspec.title)
                    st.caption(cspec.subtitle)
                    fig = go.Figure()
                    if cspec.chart_type == "donut" and cspec.series:
                        items = cspec.series[0].data
                        fig.add_trace(
                            go.Pie(
                                labels=[d["name"] for d in items],
                                values=[d["value"] for d in items],
                                hole=0.65,
                                textinfo="percent",
                            )
                        )
                    elif cspec.chart_type == "pareto_bar" and cspec.series:
                        for s in cspec.series:
                            fig.add_trace(go.Bar(y=cspec.categories[::-1], x=s.data[::-1], orientation="h", name=s.name))
                    elif cspec.chart_type == "scatter" and cspec.series:
                        pts = cspec.series[0].data
                        fig.add_trace(
                            go.Scatter(
                                x=[p["value"][0] for p in pts],
                                y=[p["value"][1] for p in pts],
                                text=[p["name"] for p in pts],
                                mode="markers+text",
                                textposition="top center",
                                marker=dict(size=12),
                                name=cspec.series[0].name,
                            )
                        )
                        fig.update_layout(xaxis_title=cspec.x_label, yaxis_title=cspec.y_label)
                    elif cspec.chart_type == "hourly_bar" and cspec.series:
                        fig.add_trace(go.Bar(x=cspec.categories, y=cspec.series[0].data, name=cspec.series[0].name))
                        if len(cspec.series) > 1:
                            fig.add_trace(
                                go.Scatter(
                                    x=cspec.categories,
                                    y=cspec.series[1].data,
                                    name=cspec.series[1].name,
                                    yaxis="y2",
                                    mode="lines+markers",
                                )
                            )
                            fig.update_layout(yaxis2=dict(overlaying="y", side="right", title=cspec.series[1].name))
                    else:
                        for s in cspec.series:
                            fig.add_trace(go.Bar(x=cspec.categories, y=s.data, name=s.name))
                        if len(cspec.series) > 1:
                            fig.update_layout(barmode="group")
                    fig.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=20, b=30), height=320)
                    st.plotly_chart(fig, use_container_width=True)

    for traj in traj_specs:
        with st.container(border=True):
            st.subheader(traj.title)
            st.caption(traj.subtitle)
            fig_traj = go.Figure()
            for s in traj.series:
                if s.type == "line":
                    dash = "dash" if "Forecast" in s.name else "solid"
                    fig_traj.add_trace(
                        go.Scatter(x=traj.categories, y=s.data, mode="lines+markers", name=s.name, line=dict(dash=dash))
                    )
            fig_traj.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=20, b=30), height=340)
            st.plotly_chart(fig_traj, use_container_width=True)

    # ==============================================================================
    # SECTION 5: KITAGAWA DRIVERS & RELATIONAL AUDIT DRAWER
    # ==============================================================================
    if session.kitagawa_drivers:
        with st.expander("📊 Root-Cause Variance Decomposition (Kitagawa Mix vs. Rate)", expanded=False):
            kd = session.kitagawa_drivers
            st.write(
                f"**Dimension:** `{kd.get('dimension')}` | **Primary Driver:** `{kd.get('primary_driver')}` | "
                f"**Total Variance:** `{kd.get('total_variance')}` "
                f"(Rate Effect: `{kd.get('total_rate_effect')}`, Mix Effect: `{kd.get('total_mix_effect')}`)"
            )
            if kd.get("top_drivers"):
                st.dataframe(pd.DataFrame(kd["top_drivers"]), use_container_width=True, hide_index=True)

    with st.expander("🔍 Ingestion Audit, Invariants & Relational Topology"):
        if session.joins:
            join_records = [
                {
                    "Left Table": j.from_table,
                    "Left Key": j.from_col,
                    "Right Table": j.to_table,
                    "Right Key": j.to_col,
                    "Overlap": f"{j.match_rate:.0%}",
                    "Cardinality": j.cardinality,
                    "Conservation Check": "✅ Invariant Passed" if j.is_safe else "⚠️ Risk (Aggregated)",
                }
                for j in session.joins
            ]
            st.dataframe(pd.DataFrame(join_records), use_container_width=True, hide_index=True)
        else:
            st.info("Single-table analysis: All metrics verified against table invariants.")
