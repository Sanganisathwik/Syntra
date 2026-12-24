# Verified (SYNTRA) — Technical Documentation & Feature Reference

**Verified** (powered by the SYNTRA engine) is an **Autonomous AI Data Analyst** platform engineered to turn messy Excel workbooks, CSV/TSV files, and Google Sheets into verified, auditable executive intelligence — featuring a **`50 / 50 (100.0%)`** Golden Evaluation score, universal **Number Receipts** on every KPI, Kitagawa driver, and statistical finding, durable off-`/tmp` SQLite + Parquet storage, multi-tenant user accounts + hard deletion (`DELETE /session/{id}`, `DELETE /account`), PDF/Markdown/Excel exports, revocable Read-Only Share Links, Slack/Email Scheduled Briefs, and `dbt schema.yml` / Semantic YAML contract exports.

---

## 1. Guiding Principle & 5-Layer Architecture

> **Gemini reasons & communicates. Python + DuckDB calculates. Verification checks.**

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ 01. CONNECTED SOURCES & PRE-FLIGHT IMPORT PREVIEW                       │
│     • CSV / TSV / Excel (.xlsx, .xls, .xlsm, .ods) via FastExcel         │
│     • SSRF-guarded direct URLs & Public / OAuth Private Google Sheets   │
│     • Pre-run Import Preview (tabs, headers, skipped rows, encoding,    │
│       ambiguous DD/MM vs MM/DD dates)                                   │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 02. SPATIAL CLEANING, SEMANTIC TYPING & RELATIONAL GRAPH                │
│     • 2D Spatial Island splitting (banners, header offsets, totals)     │
│     • Column Role & Aggregation Contracts + Detection Confidence        │
│     • Interactive Column Role & Custom KPI Editor + SchemaMemory        │
│     • Algebraic identity discovery & Join Mass Conservation gates       │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 03. POLARS + DUCKDB EXECUTION & VERIFIED ANALYTICS CORE                 │
│     • Arrow-backed Polars -> In-memory DuckDB + 1-hour Parquet cache    │
│     • EDA Engine (grain, distributions, IQR outliers, correlations)     │
│     • Hypothesis Testing (Mann-Whitney/Kruskal + Benjamini-Hochberg)    │
│     • OLS Driver Regression, Kitagawa Decomposition & Adaptive Forecast │
│     • Pacing, Weakest/Strongest Segments & Highest-Sold Item Analytics  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 04. TRUST, GOVERNANCE, VERIFICATION & SUPERVISED GEMINI ENHANCEMENT     │
│     • 5-Layer Verification (SQL safety, null/total math, causal &       │
│       directional claim checks, Verified/Qualified/Insufficient grading) │
│     • HITL ReviewCards + Dry-Run Diff Preview + Versioned Undo Restore  │
│     • Supervised GeminiAnalyticsAdvisor (KPI & Business Chart Titles)   │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 05. PERSONALIZED BENTO WORKSPACE & COMPACT AI COPILOT                   │
│     • Progressive 4-stage FastAPI SSE Streaming                         │
│     • Dataset-Personalized Executive Bento Dashboard (5 Curated Themes) │
│     • "Show the Math" SQL Provenance, User-Set Goal Pace, Plain Mode    │
│     • Floating Mini SYNTRA Copilot + Grounded Markdown/Excel Exports    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Directory Structure

```text
analysis/
├── api/
│   └── main.py                         # FastAPI SSE streaming, preview, HITL resolve/undo, schema override, AI proposals, slice, report, & ask APIs
├── core/
│   ├── algebraic_discovery.py          # Language-agnostic numeric equation invariant discovery (MUL/ADD/DIV)
│   ├── analyst_agent.py                # Prompt-injection-hardened Gemini/OpenAI/offline DuckDB SQL Copilot + self-healing retry
│   ├── code_sandbox.py                 # AST verifier + multiprocessing isolation + DuckDB enable_external_access=false
│   ├── confidence_engine.py            # Row-level quality, formula discrepancies, garbled encoding, ambiguous dates & HITL ReviewCards
│   ├── conversation_store.py           # Persistent JSONL conversation & thumbs up/down feedback per session
│   ├── dashboard_spec.py               # Pydantic v2 DashboardSpec, MathProvenance, HeroKPI & ChartSpec contracts
│   ├── eda_engine.py                   # Table grain, data dictionary, quartile/skew/IQR distributions & Pearson correlations
│   ├── gemini_analytics_advisor.py     # Supervised schema-only Gemini custom KPI & business-friendly chart/brand title proposals
│   ├── investigator.py                 # Benjamini-Hochberg FDR testing, partial-period-safe pacing, segment extremes & plain-language findings
│   ├── kpi_engine.py                   # Domain-ranked KPI discovery, acronym formatting & synthetic efficiency ratios
│   ├── orchestrator.py                 # AnalysisSession lifecycle, HITL preview/apply/undo, schema overrides & AI proposal approvals
│   ├── planner.py                      # ExecutionLedger provenance log & 3-tier Autonomy Execution Plan builder
│   ├── prompts.py                      # 3 analyst personas (Executive Advisor, Revenue Analyst, BI Guide/Instructor)
│   ├── query_engine.py                 # Polars + in-memory DuckDB SQL engine, parameterized slicer & Parquet TTL cache
│   ├── relational_graph.py             # Cross-tab join discovery & sum mass-conservation guard
│   ├── report_generator.py             # Gemini-synthesized or deterministic Executive Reports + Markdown & multi-tab Excel (.xlsx) exports
│   ├── schema_memory.py                # SQLite persistence for learned HITL repair contracts & column overrides
│   ├── semantic_domain.py              # 6-domain taxonomy & classifier
│   ├── spatial_extractor.py            # 2D density-matrix table island extraction & ambiguous DD/MM vs MM/DD detection
│   ├── statistical_core.py             # Kitagawa Mix/Rate decomposition, Holt-Winters/Croston/Linear forecast, MAD anomalies & OLS regression
│   ├── type_fingerprinter.py           # ColumnRole classification, binary 0/1 rate detection, confidence scoring & aggregation contracts
│   ├── verification.py                 # 5-layer ResultValidator, causal/directional checks, UncertaintyManager & EvidenceBuilder
│   └── visual_grammar.py               # Scorecards with MathProvenance, ECharts specs & approved Gemini chart-title mapping
├── dashboard/
│   └── app.py                          # Staging Streamlit harness
├── demo_data/
│   ├── generate_sample_data.py         # Multi-tab SaaS demo workbook generator
│   ├── saas_growth_dirty.xlsx          # 3-tab dirty SaaS sample workbook
│   └── user_pasted_orders.csv          # 28-row dirty retail orders sample (ORD-1028 anomaly)
├── frontend/
│   ├── app/
│   │   ├── layout.tsx                  # SYNTRA root Next.js layout
│   │   ├── page.tsx                    # Landing page (CoreHero + OmniSourceLauncher with Pre-Run Preview)
│   │   └── results/[sessionId]/page.tsx# Session analytics workspace with dynamic Home/filter header
│   ├── components/
│   │   ├── EChartsCanvas.tsx           # Leader-highlighted bars, donuts, trajectories, scatter & geo drill-downs (SingleEChart & EChartsCanvas)
│   │   ├── OmniSourceLauncher.tsx      # Drag-drop uploader, Google Sheets/URL input, sample launchers & Import Preview drawer
│   │   ├── VirtualizedInspector.tsx    # Paginated DuckDB + TanStack Virtual raw data & contract explorer
│   │   └── ui/
│   │       ├── ai-chat-card.tsx        # Animated compact mini copilot + full report chat UI
│   │       ├── glassy-dashboard.tsx    # 6-view Executive Bento workspace, Personalize themes, "Show the Math", Goal Tracker & Copilot
│   │       ├── primitives.tsx          # Base UI primitives
│   │       └── syntra-hero.tsx         # Interactive 3D isometric SYNTRA landing hero
│   ├── hooks/
│   │   └── useAnalysisStream.ts        # SSE streaming, /ingest/preview, HITL preview/resolve/undo, overrideSchema, aiProposals & filtered exports
│   ├── lib/
│   │   ├── brand-themes.ts             # Dataset-aware industry branding, 5 color palettes, Top 5 Spotlight extractor & chart picker
│   │   ├── dashboard-helpers.ts        # Tested pure pacing, date shift, export URL & math-provenance formatters
│   │   ├── localPrivacyProfiler.ts     # Client-side schema profiler support
│   │   └── types.ts                    # Complete TypeScript contracts mirroring DashboardSpec
│   └── tests/
│       └── dashboard-helpers.test.ts   # Frontend Node TypeScript unit test suite
├── ingestion/
│   ├── sheet_loader.py                 # FastExcel + CSV encoding fallback with garbled-text & skipped-line warnings
│   └── source_resolver.py              # SSRF-blocked URL streaming, public Google Sheets export & OAuth private Sheets
└── tests/
    ├── evaluation/
    │   └── golden_eval.py              # 50-question golden accuracy & safety benchmark across Orders, SaaS & Logistics
    ├── test_api.py                     # End-to-end FastAPI endpoint tests
    ├── test_engine.py                  # Core analytical, statistical, verification & Gemini proposal tests
    ├── test_golden_eval.py             # Automated unittest gate (>=90% accuracy, 0 unsafe SQL, 0 wrong Verified)
    ├── test_ingestion.py               # Ingestion, garbled CSV & SSRF blocking tests
    ├── test_integration.py             # Multi-tab SaaS & Orders HITL workflow tests
    └── test_sandbox_and_agent.py       # CodeSandbox security & AnalystAgent self-healing tests
```

---

## 3. Complete Implemented Capabilities

### 3.1 Multi-Source Ingestion & Pre-Run Preview
- **Multi-Format Upload & Connectivity (`ingestion/sheet_loader.py`, `ingestion/source_resolver.py`):**
  - `.xlsx`, `.xls`, `.xlsm`, `.ods` multi-tab extraction via Rust Calamine (`fastexcel`).
  - CSV/TSV delimiter sniffing, `utf-8-sig` → `latin1` encoding fallback, skipped malformed-line tracking, and **`garbled_text_detected`** mojibake detection.
  - Direct HTTP/HTTPS URLs, Google Sheets URLs, and OAuth private Google Sheets guarded by an SSRF firewall (blocking `localhost`, RFC1918 private networks, link-local metadata `169.254.169.254`, and unsafe redirects), 50 MB limit, and timeout caps.
- **Pre-Flight Import Preview (`POST /api/v1/ingest/preview` & `OmniSourceLauncher.tsx`):**
  - **`Preview Tables First`** mode inspects detected tables, header row indices, column names, sample rows, skipped lines, encoding warnings, and ambiguous `DD/MM` vs `MM/DD` numeric date columns before starting full analysis.

### 3.2 Data Understanding, Contracts & Schema Editing
- **`SpatialExtractor`:** Segments multi-table spreadsheet islands using 2D density matrices, removes offset banners and trailing summary totals (`Grand Total`, `Subtotal`), and preserves `ambiguous_dates` metadata.
- **`TypeFingerprinter`:** Assigns `ColumnRole` (`PRIMARY_KEY`, `FOREIGN_KEY`, `TIMESTAMP`, `DIMENSION`, `ADDITIVE_METRIC`, `INTENSIVE_METRIC`, `STOCK_METRIC`), flags `0/1` binary indicators (`is_binary_rate=True`, mean-aggregated as percentages), and attaches heuristic **confidence % + rationale** to every column.
- **Column Role & KPI Formula Editor (`POST /api/v1/session/{id}/override-schema`):**
  - Live UI editor in **Advanced & Editor** allowing overrides to any column's role or aggregation (`SUM`, `MEAN`, `LAST`, `MEDIAN`, `COUNT_DISTINCT`, `GROUP_BY`), plus custom arithmetic KPI formulas (`SUM(A) / SUM(B)`, `-`, `+`, `*`, `(A - B)/A`), persisted via `SchemaMemory`.
- **`KPIEngine` & `AlgebraicDiscovery`:** Auto-discovers North Star/Efficiency KPIs, derives domain ratios (`Gross Margin %`, `Blended CAC`, `AOV`, `Cost per km`, `Cost per Shipment`), preserves uppercase acronyms (`USD`, `KM`, `AOV`, `CAC`), and detects `A * B = C` / `A + B = C` violations.
- **`RelationalGraph`:** Auto-joins safe `1:1` / `N:1` tables (`>= 0.85` match rate) after pre-aggregation and checks **mass conservation** to prevent Cartesian fan-out inflation.

### 3.3 EDA, Statistical Engine & Root-Cause Investigation
- **`EDAEngine`:** Dataset grain summary, duplicate detection, automated data dictionary, quartile/skewness/IQR outlier tables, and Pearson correlations.
- **`StatisticalCore` & `AutonomousInvestigator`:**
  - Non-parametric group comparisons (Mann-Whitney U / Kruskal-Wallis) with **Benjamini-Hochberg FDR** (`adjusted_p_value`), sample-size reporting (`n`), and suppression of weak/underpowered findings.
  - **Standardized OLS Driver Regression** labeled clearly as *"likely drivers / associations"* (never unproven causal proof).
  - **Kitagawa-Blinder-Oaxaca Variance Decomposition** separating Rate, Mix, and Interaction effects with Welch's *t*-test significance and sample balance checks.
  - **Adaptive Forecasting** (`CROSTON_INTERMITTENT`, damped `ExponentialSmoothing`, `LINEAR_TREND` with 95% bands) & **Median/MAD Anomaly Detection**.
  - **Daily Pacing & Extremes:** Automatically excludes partial incomplete trailing days (`< 25%` median volume) from run-rate math, computes strongest/weakest segments, and finds highest-sold products/items.

### 3.4 Trust, Governance, HITL Repair & Undo
- **`ConfidenceEngine`:** Audits incomplete metrics, formula invariants, algebraic violations, skipped CSV lines, garbled encoding, and ambiguous `DD/MM` vs `MM/DD` dates; sets `is_autonomous = False` below `0.85` confidence and displays persistent **Unreconciled Data Notices** across tabs.
- **Repair Preview & Undo (`POST /preview-repair`, `PATCH /resolve`, `POST /undo`):**
  - Simulates exact row-count, null-count, and KPI before/after diffs before applying fixes (`drop_rows`, `recompute_formula`, `recompute_algebraic`, `impute_zero`, `day_first`, `month_first`), snapshots working tables for instant rollback, and remembers approved contracts in SQLite `SchemaMemory`.

### 3.5 Supervised Gemini Analytics & Conversational AI Copilot
- **Supervised Gemini Analytics Stage Advisor (`core/gemini_analytics_advisor.py`, `POST /ai-proposals`, `POST /ai-proposals/refresh`):**
  - Inspects schema-only metadata (`<untrusted_dataset_metadata>`) to propose up to 3 validated domain-specific custom KPIs and business-friendly chart/brand titles.
  - Nothing executes until the user clicks **Approve & Compute** or **Apply Business Labels**.
- **Compact Floating Mini SYNTRA Copilot (`AIChatCard`, `AnalystAgent`, `CodeSandbox`, `ResultValidator`):**
  - Minimizable cute floating **Ask SYNTRA** bubble at bottom-right expanding into a `335px` dark/light-aware mini chat card (with full embedded advisor inside **Executive Report**).
  - Executes read-only DuckDB SQL inside an AST-checked multiprocessing sandbox (`SET enable_external_access = false`) scoped deterministically to active dashboard slicers & date ranges.
  - 5-layer `ResultValidator` checks null ratios, prose-vs-SQL numeric consistency, causal overclaims, and directional velocity mismatches; `UncertaintyManager` enforces **`Verified` / `Qualified` / `Insufficient`** abstention; deterministic fallback replies carry an explicit **`Offline Fallback`** badge.
  - Supports 3 personas (**Executive Advisor**, **Revenue Analyst**, **BI Guide/Instructor**), session memory (`ConversationStore`), thumbs up/down feedback, and expandable SQL/column/filter provenance drawers.

### 3.6 Personalized Executive Bento Workspace & Filtered Exports
- **Dataset-Personalized Executive Command Center (`brand-themes.ts`, `glassy-dashboard.tsx`, `EChartsCanvas.tsx`):**
  - Auto-tailors dashboard title, tagline, crest icon, and coordinated color palette (`Botanical Emerald`, `Executive Indigo`, `Ocean Teal`, `Warm Espresso`, `Royal Cobalt`) with a live **Personalize** customizer.
  - **Command Center:** Branded masthead with inline dimension slicers, expandable **"3 Things to Know" & Custom Target Goal Tracker** (`On Track` / `Off Track` + required daily rate), 4 equal KPI medallion cards with **"Show the Math"** SQL modals, 3-column visual row (Trajectory + #1-highlighted Leader Bar + Share Donut), signed Kitagawa/driver panel, and clickable **Top 5 Spotlight** showcase tiles.
  - **6 Workspace Views:** `Command Center`, `Trends & Drivers`, `Visual Analytics`, `Integrity & Data` (with `VirtualizedInspector`), `Executive Report` (with **Plain Language: ON / Technical Stats** toggle), and `Advanced & Editor`.
  - **Filter-Scoped Exports:** `GET /api/v1/session/{id}/report` exports JSON, Markdown, and multi-tab Excel workbooks printing active filters & date scope (`Active Filters & Scope`).

---

## 4. API Reference (`api/main.py`)

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Service health and active in-memory session count |
| `GET` | `/api/v1/roles` | Lists analyst personas (`executive_advisor`, `loader_one`, `loader_two`) |
| `GET` | `/api/v1/contracts` | Lists learned repair & schema contracts from `SchemaMemory` |
| `POST` | `/api/v1/ingest/preview` | Pre-analysis inspection of sheets, headers, skipped rows, encoding & ambiguous dates |
| `POST` | `/api/v1/analyze/stream` | 4-stage SSE pipeline (`stage_ingestion` → `stage_schema` → `stage_kpis` → `stage_complete`) |
| `POST` | `/api/v1/analyze/schema-only` | Zero-trust metadata-only analysis endpoint |
| `GET` | `/api/v1/session/{id}` | Retrieves or restores `DashboardSpec` from memory or Parquet TTL cache |
| `POST` | `/api/v1/session/{id}/preview-repair` | Dry-run diff preview for a HITL `ReviewCard` option |
| `PATCH` | `/api/v1/session/{id}/resolve` | Applies HITL repair, snapshots version history, recomputes `DashboardSpec` |
| `POST` | `/api/v1/session/{id}/undo` | Restores previous `working_tables` snapshot from version history |
| `POST` | `/api/v1/session/{id}/override-schema` | Saves user column role/aggregation edits & custom KPI formulas |
| `POST` | `/api/v1/session/{id}/ai-proposals` | Approves or rejects Gemini-proposed custom KPIs or chart titles |
| `POST` | `/api/v1/session/{id}/ai-proposals/refresh` | Requests fresh Gemini KPI & chart-title proposals on demand |
| `POST` | `/api/v1/session/{id}/slice` | Parameterized DuckDB multi-dimension & date-range slicing |
| `GET` | `/api/v1/session/{id}/rows` | Paginated DuckDB rows for `VirtualizedInspector` |
| `GET` | `/api/v1/session/{id}/report` | Exports Executive Report (`json`, `markdown`, `xlsx`) scoped to active filters |
| `GET` | `/api/v1/session/{id}/conversation` | Retrieves persisted AI Copilot conversation turns |
| `POST` | `/api/v1/session/{id}/feedback` | Logs thumbs-up/down rating for an AI answer |
| `POST` | `/api/v1/session/{id}/ask` | Context-aware DuckDB SQL Q&A with 5-layer validation & `EvidenceRecord` provenance |

---

## 5. Running & Verification

```bash
# 1. Start FastAPI backend (port 8000)
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# 2. Start Next.js frontend (port 3001)
npm --prefix frontend run dev -- --port 3001

# 3. Verify backend tests + 50-question golden evaluation benchmark
python -m unittest discover tests -v
python -m tests.evaluation.golden_eval

# 4. Verify frontend TypeScript & Node tests
frontend\node_modules\.bin\tsc.cmd -p frontend\tsconfig.json --noEmit
npm --prefix frontend test
```
