# Verified (SYNTRA) — Autonomous AI Data Analyst: Complete Implementation Report

**Prepared for Engineering & Product Leadership**  
**Repository / Workspace:** `analysis` (`main` branch)  
**Published Golden Evaluation (`tests.evaluation.golden_eval`):** **`50 / 50 (100.0%)`** · **`0` unsafe SQL** · **`0` wrong `Verified` claims**  
**Architecture Stack:** Python 3.12 · FastAPI · Polars · DuckDB · SciPy / Statsmodels / Scikit-Learn · ReportLab PDF · PyYAML (`dbt` / Semantic Model export) · Google Gemini Two-Tier Routing · Next.js 16 (TypeScript + Tailwind CSS) · Apache ECharts · Durable SQLite + Parquet (`SYNTRA_DATA_DIR`) · Docker & GitHub Actions CI

---

## 1. Executive Summary

**SYNTRA** is an end-to-end **Autonomous AI Data Analyst** platform. A user uploads raw, messy CSV/TSV/Excel workbooks or connects Google Sheets and optionally specifies a business goal. SYNTRA autonomously extracts tables, profiles schemas, detects quality and relational hazards, runs statistical & root-cause analysis, builds interactive dashboards, generates verified Markdown/Excel executive reports, and powers a report-aware conversational AI Analyst.

Unlike generic "chat with your CSV" tools, SYNTRA is built on one core safety and credibility principle:

> **AI reasons & proposes. Python + DuckDB calculates deterministically. Verification gates check every claim. Humans approve destructive or semantic repairs.**

### Key Outcomes Delivered
- **Verified Brand & Universal Number Receipts (`50/50 · 100.0%` Golden Eval):** Every KPI card, Kitagawa decomposition, statistical finding, executive brief, and Copilot reply carries an inspectable **Receipt** (`receipt_id`, formula, DuckDB SQL, row count, active filters, applied repairs, and `Verified`/`Qualified`/`Insufficient` state), alongside the live published Golden Eval badge in the header.
- **Zero-trust numerical credibility:** LLMs never compute business KPIs in prose. Every metric, slice, repair diff, and Q&A answer runs deterministically in DuckDB/Pandas inside a restricted sandbox, returning SQL + row-level citations (`MathProvenance`, `EvidenceBuilder`).
- **Real-world messy spreadsheet resilience:** Extracts floating multi-table islands, stitches headerless sub-blocks, strips mixed-FX subtotal banners, parses mixed US/EU/INR currencies and multi-format dates, detects uncached Excel formulas, and prevents many-to-many join row explosions.
- **Durable Workspaces, Accounts, Hard Deletion & Enterprise Delivery:** Stores state off `/tmp` in `SYNTRA_DATA_DIR` (`syntra.db` + durable Parquet artifacts), enforces account ownership + locked CORS + permanent workspace/account deletion (`DELETE /api/v1/session/{id}`, `DELETE /api/v1/account`), exports formatted **PDF**, **Markdown**, **Excel**, **`dbt schema.yml`**, and **Semantic Model YAML**, and delivers **Read-Only Share Links** (raw rows hidden by default) and **Email/Slack Scheduled Briefs**.
- **Supervised AI Assistance (Two-Tier Gemini + PII Guardrail):** Automatically scrubs PII columns/values before external LLM calls while routing complex SQL/cleaning rules to `gemini-3.5-flash` and fast UI/narrative synthesis to `gemini-3.5-flash-lite`.
- **Full Auditability & Reversibility:** Every automated step is recorded in `ExecutionLedger`, every repair offers a dry-run **Preview Impact** (`before -> after` row and KPI diff) plus **1-click Undo**, and learned rules persist per owner scope across uploads in SQLite `SchemaMemory`.

---

## 2. End-to-End Architecture

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ 1. OMNI-SOURCE INGESTION & PRE-FLIGHT GUARDRAILS                        │
│    • CSV / TSV / Multi-tab Excel (.xlsx, .xls, .xlsm, .ods via FastExcel)│
│    • SSRF-protected HTTP URLs & Public / OAuth Private Google Sheets     │
│    • Zip-bomb checks, uncached formula alerts, encoding fallback alerts  │
│    • Optional "Preview Tables First" pre-run inspection                  │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ 2. SPATIAL PARSING, TYPING & RELATIONAL SAFETY                           │
│    • SpatialExtractor: 2D table-island splitting, headerless block       │
│      stitching, subtotal/DO-NOT-SUM banner filtering, US/EU/INR money,   │
│      mixed %, unit suffixes ('37 sent'), mixed dates + DD/MM detection   │
│    • TypeFingerprinter: Role + confidence scoring, 0/1 binary rates,     │
│      FX rate isolation, & user Schema/Custom KPI Overrides               │
│    • RelationalGraph: Auto 1:1/N:1 joins with mass-conservation audit,   │
│      DEPRECATED/README filtering, & many-to-many fan-out ReviewCards     │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ 3. SUPERVISED AI CLEANING, PII GUARDRAIL & GOVERNANCE (HITL)             │
│    • pii_scrubber: Masks email/phone/SSN/address/personal names before   │
│      any LLM payload leaves the server                                   │
│    • GeminiCleaningAdvisor (tier="complex"): Category alias merges,      │
│      FX -> USD normalization, wide-matrix unpivot, & sandboxed SQL rules │
│    • ConfidenceEngine: Sets autonomy gate (<85% -> review required)      │
│    • Dry-Run Preview Impact + Apply + Snapshot Undo + SchemaMemory       │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ 4. POLARS / DUCKDB ANALYTICAL ENGINE & 5-LAYER VERIFICATION              │
│    • EDAEngine: Grain, duplicates, skewness, IQR outliers, correlations  │
│    • StatisticalCore & AutonomousInvestigator: Mann-Whitney/Kruskal +    │
│      Benjamini-Hochberg FDR, OLS driver regression, Kitagawa Mix/Rate,   │
│      adaptive forecast (Croston / Holt-Winters / Linear), MAD anomalies  │
│    • ResultValidator + UncertaintyManager: Verified / Qualified /        │
│      Insufficient confidence grading, causal & directional checks        │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ 5. UNIFIED WORKSPACE UI, REPORTING & COPILOT                             │
│    • Next.js 16 unified Slate/Pine-Teal UI (#F8FAFC / #FFFFFF / #0F766E) │
│    • 6 views: Command Center, Trends & Drivers, Visual Analytics,        │
│      Integrity & Data, Executive Report, Advanced & Editor               │
│    • "Show the Math" SQL modal, Executive vs Technical mode, Goal Pacing │
│    • Floating Ask SYNTRA Copilot + Filter-scoped Markdown / .xlsx Export │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Complete Implemented Feature Inventory

### 3.1 Multi-Source Ingestion & Pre-Flight Inspection
- **File & Cloud Loaders (`ingestion/sheet_loader.py`, `ingestion/source_resolver.py`):**
  - Multi-tab Excel parsing (`.xlsx`, `.xls`, `.xlsm`, `.ods`) via Rust Calamine (`fastexcel`) with row/column guardrail bounds (`MAX_TAB_ROWS`, `MAX_TAB_COLS`).
  - CSV/TSV delimiter sniffing, `utf-8-sig` -> `latin1` encoding fallback, skipped malformed-line reporting, and mojibake `garbled_text_detected` alerts.
  - `.xlsx` zip-safety checks (`_inspect_xlsx_zip_safety`) and explicit pre-flight warnings when Excel formula cells lack cached values (`sheet3.xml` / `sheet5.xml`).
  - Direct URLs and Google Sheets links protected by an **SSRF firewall** (`validate_remote_url` blocking `localhost`, `.local`/`.internal`, RFC1918 private IPs, `169.254.169.254` metadata, and unsafe redirects), 50 MB stream limit, plus OAuth support for private Google Sheets.
- **Pre-Flight Import Preview (`POST /api/v1/ingest/preview`):** Inspects detected sheets, header indices, column types, skipped lines, encoding warnings, and ambiguous date columns before running full analysis.

### 3.2 Messy-Data Spatial Parsing & Normalization (`core/spatial_extractor.py`)
- **2D Spatial Table-Island Detection & Block Stitching:** Uses 2D occupancy bounding boxes (`_find_bounding_boxes`) to separate disjoint tables on a single tab while automatically **stitching headerless or repeated-header stacked blocks** so data rows (e.g., `ACC-1583`, `Pulse Works LLC`, `India`) are preserved as records rather than promoted into corrupted column headers.
- **Banner & Summary Stripping:** Removes leading title banners and mid-table / trailing summary lines (`Total`, `Grand Total`, `Subtotal`, `SUBTOTAL BLOCK ... DO NOT SUM`, `MIXED FX`).
- **Row-Wise Financial & Type Normalization (`_parse_messy_number`, `_coerce_column_types`):**
  - Parses US currency (`$82,631.35`, `£11,488.38`), Indian lakh formatting (`₹19,49,731.84`), European dot-thousands/comma-decimal numbers (`22.938,30 €`, `28.840,60 €`), accounting parentheses (`($1,250.00)` -> `-1250.0`), and trailing unit labels (`37 sent` -> `37.0`) inside the same column.
  - Normalizes mixed percentage columns (`'64.1%'` + `'0.7832'`, `'11.4%'` + `'13.8'` + `'0.128'`) consistently to decimals.
  - Coerces mixed date formats (`2025-11-11`, `14/04/2026`, `12-20-2025`, `03-Jun-2025`, `01.01.2025`) using `format="mixed"`, strips timezone offsets consistently, and flags ambiguous numeric dates (`<= 12` in both fields) for human confirmation.

### 3.3 Semantic Understanding, KPI Discovery & Relational Safety
- **`TypeFingerprinter` (`core/type_fingerprinter.py`):** Classifies columns into `PRIMARY_KEY`, `FOREIGN_KEY`, `TIMESTAMP`, `DIMENSION`, `ADDITIVE_METRIC`, `INTENSIVE_METRIC`, `STOCK_METRIC`, or `TEXT_NOTE` with confidence % + rationale; detects `0/1` binary indicators (`is_binary_rate=True` averaged as `%`) and isolates FX ratios (`Units_Per_USD_*`, `fx_rate`, `icp_score`) as intensive rates so they are never summed.
- **`KPIEngine` & `AlgebraicDiscovery` (`core/kpi_engine.py`, `core/algebraic_discovery.py`):** Ranks domain KPIs, formats acronyms cleanly (`USD`, `KM`, `AOV`, `CAC`), builds synthetic ratios (`AOV`, `Gross Margin %`, `Blended CAC`, `Cost per km`, `Cost per Shipment`, entity counts for CRM/contact tables), and uncovers algebraic line-item identities (`A * B = C`, `A + B = C`) to flag arithmetic discrepancies (`ORD-1028`).
- **`RelationalGraph` (`core/relational_graph.py`):**
  - Excludes documentation sheets (`README_Dump`) and purely `DEPRECATED` side tables from relational joins, strips deprecated historical FX rate columns (`*_FY25`) when active FX rates (`*_Dec2026`) exist, and prevents false many-to-many join alerts on shared grouping attributes (`Market`, `Currency`) between large fact tables.
  - Executes safe `1:1` / `N:1` auto-joins with **sum mass-conservation checks** and raises `JOIN_AMBIGUITY` HITL cards for risky key overlaps (`pre_aggregate_join` / `inner_join` / `ignore_join`).

### 3.4 Human-in-the-Loop Governance & Two-Tier Gemini Assistance
- **PII Auto-Masking Guardrail (`core/pii_scrubber.py`):** Automatically detects PII columns (`email`, `phone`, `mobile`, `ssn`, `street_address`, `first_name`, `last_name`, `customer_name`, `dob`, `credit_card`, `iban`, plus value-level email/SSN patterns) and scrubs samples, top values, segment extremes, Kitagawa segments, and prose findings to `[REDACTED_PII]` before prompts reach Gemini or OpenAI.
- **Two-Tier Gemini Model Routing (`core/analyst_agent.py`):**
  - **`complex` tier (`GEMINI_COMPLEX_MODEL`, default `gemini-3.5-flash` -> fallback `gemini-3.5-flash-lite`):** SQL drafting (`AnalystAgent`) and semantic data-cleaning proposals (`GeminiCleaningAdvisor`).
  - **`lite` tier (`GEMINI_MODEL`, default `gemini-3.5-flash-lite` -> fallback `gemini-3.5-flash`):** Custom KPI / business chart-title suggestions (`GeminiAnalyticsAdvisor`) and executive brief synthesis (`ReportGenerator`).
- **Supervised Gemini Semantic Cleaning (`core/gemini_cleaning_advisor.py`):**
  1. **Category / Entity / Rep Alias Merging (`merge_aliases`):** Maps distinct variants (`'SG-Hub' -> 'Singapore'`, `'india' -> 'India'`, `'ROHAN' -> 'Rohan Mehta'`) verified deterministically in Pandas.
  2. **FX Currency Normalization (`normalize_fx`):** Creates `*_USD` columns from mixed local currencies using active non-deprecated FX rate tables (`amount / fx_rate`).
  3. **Wide-to-Long Matrix Unpivoting (`unpivot_wide`):** Melts horizontal period matrices (`Jan-25..Nov-26`) into tidy time-series rows for forecasting.
  4. **Sandboxed DuckDB Sanity Rules (`drop_rows` / `keep_raw`):** Validates read-only `WHERE` predicates and executes them inside the multiprocessing `CodeSandbox`.
- **Dry-Run Preview, Versioned Undo & Persistent Memory (`core/orchestrator.py`, `core/schema_memory.py`):**
  - `POST /preview-repair` simulates exact row-count, null-count, and KPI deltas before applying.
  - `PATCH /resolve` snapshots working tables (`dataset_versions`) and logs `last_repair_diff` for the reactive UI diff banner; `POST /undo` restores prior state in 1 click; `SchemaMemory` remembers approved choices across matching uploads in SQLite.

### 3.5 Statistical Engine, Root-Cause Investigation & Grounded Verification
- **`StatisticalCore` & `AutonomousInvestigator` (`core/statistical_core.py`, `core/investigator.py`):**
  - Non-parametric significance testing (Mann-Whitney U / Kruskal-Wallis) with **Benjamini-Hochberg FDR** (`adjusted_p_value`), sample size `n`, and suppression of underpowered findings.
  - Standardized OLS driver regression labeled accurately as *likely drivers / associations*.
  - Kitagawa-Blinder-Oaxaca variance decomposition separating Rate, Mix, and Interaction effects around signed zero baselines.
  - Adaptive time-series forecasting (`CROSTON_INTERMITTENT`, damped `ExponentialSmoothing`, `LINEAR_TREND` with 95% bands), Median/MAD anomaly detection, and partial trailing-period exclusion on pacing run-rates.
- **Hardened Sandbox & 5-Layer Verification (`core/code_sandbox.py`, `core/verification.py`):**
  - Runs agent DuckDB SQL in a separate OS process with AST allowlisting, read-only keyword blocks, and `SET enable_external_access = false`.
  - `ResultValidator` and `UncertaintyManager` validate schema/totals, catch causal overclaims or directional mismatches, and stamp every answer `Verified`, `Qualified`, or `Insufficient` with expandable SQL + cited row provenance (`EvidenceBuilder`).

### 3.6 Unified Frontend Workspace, Exports & Deployment Tooling
- **Unified Design System (`frontend/`):** Next.js 16 + TypeScript + ECharts interface built on a single crisp Slate/Pine-Teal palette (`#F8FAFC` canvas, `#FFFFFF` solid cards, `#E2E8F0` borders, `#0F172A` primary ink, `#0F766E` accent, plus clean Dark Mode `#09090B`), full-viewport landing launcher, responsive `VirtualizedInspector` (paginated DuckDB row explorer), **"Show the Math"** KPI inspection modals, Executive/Technical mode toggle, Editable Target Goal Pace tracker, and a compact floating **Ask SYNTRA** Copilot (`AIChatCard`).
- **Filter-Scoped & Sanitized Exports (`core/report_generator.py`):** Generates JSON, Markdown (`Active Filters & Scope`), and multi-tab `.xlsx` reports containing an automated `_SYNTRA_Audit_Log` sheet and CSV/Excel formula-injection escaping (`=`, `+`, `-`, `@` prefixed cleanly with `'`).
- **Containerization, CI & Benchmarks:** Root [Dockerfile](Dockerfile), [frontend/Dockerfile](frontend/Dockerfile), [docker-compose.yml](docker-compose.yml), [ci.yml](.github/workflows/ci.yml), readiness endpoint `GET /api/v1/ready`, and [benchmark.py](scripts/benchmark.py).

---

## 4. API Surface (`api/main.py`)

| Method | Endpoint | Capability |
|---|---|---|
| `GET` | `/api/v1/health`, `/api/v1/ready` | Liveness + DuckDB / `SchemaMemory` readiness probe |
| `GET` | `/api/v1/roles`, `/api/v1/contracts` | Analyst personas & persisted `SchemaMemory` contracts |
| `POST` | `/api/v1/ingest/preview` | Pre-run table, header, skipped-line & date ambiguity preview |
| `POST` | `/api/v1/analyze/stream` | 4-stage progressive SSE analysis stream |
| `POST` | `/api/v1/analyze/schema-only` | Zero-raw-row schema-only pipeline |
| `GET` | `/api/v1/session/{id}`, `/rows` | Restore `DashboardSpec` from Parquet cache + paginated DuckDB rows |
| `POST` / `PATCH` | `.../preview-repair`, `.../resolve`, `.../undo` | Supervised HITL dry-run diff, apply, and versioned rollback |
| `POST` | `/api/v1/session/{id}/override-schema` | User overrides for column role, aggregation & custom KPIs |
| `POST` | `/api/v1/session/{id}/ai-proposals`, `.../refresh` | Approve/reject/refresh Gemini analytics & cleaning proposals |
| `POST` | `/api/v1/session/{id}/slice` | Parameterized multi-dimension & date-window DuckDB slicing |
| `GET` | `/api/v1/session/{id}/report` | Filter-scoped Markdown, JSON, and audited `.xlsx` exports |
| `GET` / `POST` | `.../conversation`, `.../ask`, `.../feedback` | Conversational DuckDB Copilot, evidence citations & ratings |

---

## 5. Verification & Quality Evidence

Observed test results verified directly in this workspace after latest backend and frontend changes:

| Suite | Scope Verified | Latest Result |
|---|---|---|
| `tests.test_engine` | Spatial island stitching, messy EU/INR/US parsing, type contracts, joins, Kitagawa, BH FDR, PII redaction, two-tier Gemini routing, supervised Gemini cleaning (`merge_aliases`, `normalize_fx`, `unpivot_wide`, `drop_rows`) & undo | **24 / 24 passed (`OK`)** |
| `tests.test_api`, `tests.test_ingestion`, `tests.test_integration`, `tests.test_sandbox_and_agent` | FastAPI SSE streaming, preview, HITL preview/resolve/undo HTTP routes, AI proposal approval/refresh, SSRF guardrails, `CodeSandbox` isolation, SQL self-healing | **14 / 14 passed (`OK`)** *(total **38 / 38** backend suite pass)* |
| `tsc --noEmit` & `npm --prefix frontend test` | Strict TypeScript type-checking + pacing, date shift, filtered export URL, persona/theme, math provenance, CSV injection escaping & expired-session helpers | **0 TypeScript errors, 7 / 7 unit tests passed** |
| `tests.test_golden_eval` | 50-question golden evaluation benchmark (`>= 90%` accuracy target, `0` unsafe SQL, `0` wrong Verified answers) | Wired in [ci.yml](.github/workflows/ci.yml) *(benchmark suite resides in `tests/test_golden_eval.py`)* |

---

## 6. Deployment & Production Readiness Notes

1. **Recommended Hosting:** Frontend (`frontend/`) on **Vercel** (or [frontend/Dockerfile](frontend/Dockerfile) with `NEXT_PUBLIC_API_URL` passed at build time) paired with FastAPI backend ([Dockerfile](Dockerfile), `>= 2 GB` RAM recommended for DuckDB + multiprocessing sandbox) on **Render / Railway / Fly.io** behind HTTPS.
2. **Pre-Public Hardening Checklist:**
   - Lock `CORSMiddleware` `allow_origins` in [api/main.py](api/main.py) to the production frontend origin via environment config.
   - Pass `NEXT_PUBLIC_API_URL` as a Docker build argument if deploying the frontend via container instead of Vercel.
   - Keep backend scaled at `--workers 1` with a persistent cache volume (or migrate `SESSIONS`, `/tmp` Parquet cache, and SQLite `SchemaMemory` to Redis + Object Storage + Postgres prior to horizontal multi-worker scaling).
   - Add user authentication and workspace-scoped deletion controls before multi-tenant external beta release.
