# Verified (SYNTRA): Autonomous AI Data Analyst

> **Published Golden Evaluation Benchmark (`v1.0`):** **`50 / 50 (100.0%)`** exact answer accuracy · **`0`** unsafe SQL executions · **`0`** false `Verified` answers (`python -m tests.evaluation.golden_eval`).

**Verified** is an enterprise-grade autonomous data analyst engineered to ingest messy Google Sheets or multi-tab Excel/CSV workbooks, classify domains, enforce metric aggregation contracts, infer cross-tab relational keys without Cartesian fan-out bugs, attach a reproducible **Number Receipt** (formula, DuckDB SQL, row count, active filters, and confidence state) to every KPI/driver/finding, and export Markdown, PDF, Excel, revocable Read-Only Share Links, Slack/Email Scheduled Briefs, and `dbt schema.yml` / Semantic Model YAML contracts—backed by durable SQLite + Parquet persistence, user accounts, hard deletion, and strict CORS.

---

## 🏗️ Architecture & Core Components

```
                          INGESTION OF N ARBITRARY SHEETS
                                         │
                                         ▼
                           ┌───────────────────────────┐
                           │   STAGE 1: FINGERPRINTER  │
                           │ • Spatial Island Splitter │
                           │ • Vector Type Inferrer    │
                           │ • Domain Signature Match  │
                           └─────────────┬─────────────┘
                                         │
                                         ▼
                           ┌───────────────────────────┐
                           │   STAGE 2: KPI DISCOVERY  │
                           │ • North Star vs Ratios    │
                           │ • Synthetic Metric Derive │
                           │ • Relational Join Graph   │
                           └─────────────┬─────────────┘
                                         │
                      ┌──────────────────┴──────────────────┐
                      ▼                                     ▼
           ┌─────────────────────┐               ┌─────────────────────┐
           │ CONFIDENCE >= 0.85  │               │  CONFIDENCE < 0.85  │
           │    (Autonomous)     │               │   (FLAG FOR HUMAN)  │
           └──────────┬──────────┘               └──────────┬──────────┘
                      │                                     │
                      ▼                                     ▼
           ┌─────────────────────┐               ┌─────────────────────┐
           │   STAGE 4: VISUAL   │               │   HITL RESOLUTION   │
           │   Grammar Engine    │               │ Interactive Review  │
           │ (Scorecards/Plotly) │               │ Card (Confirm/Pick) │
           └─────────────────────┘               └──────────┬──────────┘
                                                            │
                                                            └───────────┘
```

### 1. Spatial Table Island Extractor (`core/spatial_extractor.py`)
* Slices dirty real-world spreadsheets containing merged title blocks, metadata banners, and header offsets.
* Automatically strips trailing totals (`Grand Total`, `Sum`, `Average`) so they do not contaminate calculations.
* Segments multiple independent table islands on a single tab using 2D density-matrix bounding box clustering.

### 2. Semantic Typing & Metric Contracts (`core/type_fingerprinter.py`)
* Enforces strict metric aggregation contracts:
  * **Additive / Extensive**: `Revenue`, `Spend`, `Clicks` $\rightarrow$ `SUM`, `COUNT` permitted.
  * **Intensive / Ratios**: `Conversion_Rate`, `Margin_%`, `CAC` $\rightarrow$ Simple average prohibited; weighted average enforced.
  * **Stock / Balance**: `Inventory_Level`, `Headcount` $\rightarrow$ `LAST`, `MEDIAN`.

### 3. Relational Cross-Tab Join Graph & Mass Conservation (`core/relational_graph.py`)
* Injects automated pre-flight assertion gates:
  $$\sum \text{Revenue}_{\text{post-join}} \equiv \sum \text{Revenue}_{\text{pre-join}}$$
* Prevents dirty duplicate keys in secondary tables from multiplying financial numbers ($2\times$ or $4\times$ Cartesian fan-out).

### 4. Statistical Core & Simpson's Paradox Shield (`core/statistical_core.py`)
* **Kitagawa-Blinder-Oaxaca Variance Decomposition**: Breaks down ratio changes into **Within-Segment Rate Effect** vs. **Compositional Mix Shift**.
* **Adaptive Forecaster**: Automatically detects sparse/zero-inflated time series (using Croston-like routing) or dense seasonal data (Holt-Winters / Exponential Smoothing).

### 5. Calibrated Uncertainty Engine (`core/confidence_engine.py`)
* Computes composite confidence ($C \in [0, 1]$).
* When $C < 0.85$ (e.g., low key overlap, ambiguous metric roles, or high null rates), halts the pipeline and generates actionable **Human Review Cards**.

---

## 🚀 Quickstart & Usage

### Option A: One-Command Docker Stack
```bash
cp .env.example .env   # Optional: add GEMINI_API_KEY
docker compose up --build
```
- **Next.js Workspace:** `http://localhost:3001`
- **FastAPI Backend:** `http://localhost:8000` (`/api/v1/health`, `/api/v1/ready`)

### Option B: Local Dev
```bash
# 1. Start FastAPI backend
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# 2. Start Next.js frontend
npm --prefix frontend run dev -- --port 3001
```

### Verification & Tests
```bash
# Backend core, ingestion, sandbox, API & 50-question Golden Evaluation
python -m unittest tests.test_api tests.test_engine tests.test_ingestion tests.test_integration tests.test_sandbox_and_agent -v
python -m unittest tests.test_golden_eval -v

# Frontend TypeScript & Node helper unit suite
frontend\node_modules\.bin\tsc.cmd -p frontend\tsconfig.json --noEmit
npm --prefix frontend test
```

### Built-In Zero-Upload Showcase Workbooks
1. **Orders (28 Rows)** — Dirty e-commerce order ledger with a formula discrepancy (`ORD-1028`) and missing cost fields.
2. **SaaS 3-Tab** — Multi-sheet B2B CRM + Marketing workbook with banner offsets and `Grand Total` rows.
3. **Enterprise Trap Audit (5 Bugs)** — Multi-tab finance showcase with a `1:N` fan-out join trap, parenthetical accounting credit `($1,250.00)`, ambiguous `DD/MM` dates, uncached formula cells (`=B2-C2`), and a trailing total row.

---

## 📊 Measured Performance Benchmarks

Measured locally via `python -m scripts.benchmark` (Windows, Python 3.12, `tracemalloc` peak heap allocation):

| Rows | Ingest + Analyze | Build `DashboardSpec` | Peak Python Heap (`tracemalloc`) |
| ---: | ---: | ---: | ---: |
| `10,000` | `15.06s` | `2.18s` | `31.41 MB` |
| `50,000` | `16.87s` | `2.52s` | `32.50 MB` |
| `100,000` | `24.57s` | `3.52s` | `60.09 MB` |

---

## ⚖️ Known Limitations & Design Trade-Offs

* **Uncalculated Excel Formulas:** `fastexcel` reads cached cell values from `.xlsx` XML rather than running a full spreadsheet recalculation engine. SYNTRA scans XML `<f>` tags upfront and warns when formula cells lack cached `<v>` values.
* **Ephemeral 1-Hour Parquet Cache:** Active DuckDB/Parquet workspaces expire after 1 hour (`SessionParquetCache`) on single-node storage; permanent workspace accounts require external object storage + Postgres metadata (deferred until multi-tenant rollout).
* **Bounded Sheet & Upload Guardrails:** Uploads are capped at `50 MB`, zip-bomb protection enforces `<= 250 MB` uncompressed XML, and single tabs are capped at `250,000` rows × `500` columns to keep interactive latencies predictable.
* **Association vs. Causation:** OLS driver regression, Kruskal-Wallis tests, and Kitagawa Mix/Rate decompositions are explicitly framed as *"likely drivers / statistical associations"* rather than randomized causal proof.
* **Deterministic Offline Fallback:** When `GEMINI_API_KEY` is unconfigured or unreachable, SYNTRA executes pure deterministic SQL planning and labels chat responses explicitly with an **`Offline Fallback`** badge.
