"""
Comprehensive Test Suite for Autonomous AI Data Analyst Engine.
Tests:
- Spatial Island Extraction & Header Offset Resolution
- Metric Contract & Role Fingerprinting
- Domain Discovery & Autonomous KPI Derivation
- Relational Join Graph & Fan-Out Invariant Prevention
- Kitagawa Mix/Rate Variance Decomposition (Simpson's Paradox Shield)
- Adaptive Time-Series Forecaster
- Calibrated Uncertainty & Review Card Generation
"""

import os
import unittest
import numpy as np
import pandas as pd
from core.spatial_extractor import SpatialExtractor
from core.type_fingerprinter import TypeFingerprinter, ColumnRole
from core.semantic_domain import DomainClassifier, BusinessDomain
from core.kpi_engine import KPIEngine
from core.relational_graph import RelationalGraph
from core.statistical_core import StatisticalCore
from core.confidence_engine import ConfidenceEngine
from core.eda_engine import EDAEngine
from core.investigator import AutonomousInvestigator
from core.report_generator import ReportGenerator
from core.orchestrator import Orchestrator
from ingestion.sheet_loader import SheetLoader


class TestEnginePipeline(unittest.TestCase):
    def test_spatial_extractor_dirty_banner_and_totals(self):
        # Grid with 3 rows of banner metadata, table, and a trailing total
        raw_grid = [
            ["EXECUTIVE CONFIDENTIAL REPORT", None, None],
            ["Generated on 2024-01-01", None, None],
            [None, None, None],
            ["user_id", "revenue", "country"],
            ["U101", "$1,200.50", "US"],
            ["U102", "$3,400.00", "UK"],
            ["Grand Total", "$4,600.50", None],
        ]
        islands = SpatialExtractor.parse_raw_sheet_grid(raw_grid, tab_name="Finance")
        self.assertEqual(len(islands), 1)
        df = islands[0].df
        self.assertEqual(len(df), 2)  # Trailing total stripped
        self.assertIn("user_id", df.columns)
        self.assertIn("revenue", df.columns)
        self.assertTrue(pd.api.types.is_numeric_dtype(df["revenue"]))
        self.assertAlmostEqual(df["revenue"].sum(), 4600.50, places=2)

    def test_type_fingerprinter_metric_contracts(self):
        df = pd.DataFrame({
            "order_id": ["ORD_1", "ORD_2", "ORD_3"],
            "created_at": ["2024-01-01", "2024-01-02", "2024-01-03"],
            "gross_revenue": [500.0, 1200.0, 300.0],
            "conversion_rate": [0.03, 0.05, 0.02],
            "status": ["shipped", "delivered", "pending"],
        })
        profiles = TypeFingerprinter.profile_dataframe(df)

        self.assertEqual(profiles["order_id"].role, ColumnRole.PRIMARY_KEY)
        self.assertEqual(profiles["created_at"].role, ColumnRole.TIMESTAMP)
        self.assertEqual(profiles["gross_revenue"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(profiles["conversion_rate"].role, ColumnRole.INTENSIVE_METRIC)
        self.assertIn("WEIGHTED_AVG", profiles["conversion_rate"].allowed_aggregations)
        self.assertEqual(profiles["status"].role, ColumnRole.DIMENSION)

    def test_small_unit_fee_not_misclassified_as_intensive(self):
        # Small fees in [0.0, 1.0] with >10 unique values should stay ADDITIVE_METRIC
        df = pd.DataFrame({
            "tx_id": [f"T{i}" for i in range(15)],
            "processing_fee": [round(0.05 * i + 0.1, 2) for i in range(15)],
            "ctr_pct": [round(0.01 * i + 0.01, 3) for i in range(15)],
        })
        profiles = TypeFingerprinter.profile_dataframe(df)
        self.assertEqual(profiles["processing_fee"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(profiles["ctr_pct"].role, ColumnRole.INTENSIVE_METRIC)

    def test_full_table_completeness_scan_mid_table_and_repair_metadata(self):
        df = pd.DataFrame({
            "order_id": ["O1", "O2", "O3", "O4"],
            "revenue": [100.0, None, 300.0, 400.0],
            "cost": [40.0, 50.0, 120.0, 160.0],
            "optional_bonus": [None, None, 10.0, None],  # 75% null -> optional, should NOT trigger
        })
        profiles = {"Orders": TypeFingerprinter.profile_dataframe(df)}
        conf, cards = ConfidenceEngine.evaluate(
            tables_count=1,
            profiles=profiles,
            joins=[],
            kpis=[],
            domain_confidence=0.9,
            tables={"Orders": df},
        )
        incomplete_card = next((c for c in cards if c.card_id == "incomplete_rows_Orders"), None)
        self.assertIsNotNone(incomplete_card)
        self.assertEqual(incomplete_card.target_table, "Orders")
        self.assertEqual(incomplete_card.flagged_row_ids, ["O2"])
        self.assertEqual(incomplete_card.repair_action, "drop_rows")

    def test_domain_and_kpi_discovery(self):
        tables = ["deals_pipeline", "accounts_master", "marketing_spend"]
        cols = ["deal_id", "deal_amount", "mrr", "churn_rate", "stage", "ad_spend", "conversions"]

        domain, conf = DomainClassifier.classify_domain(tables, cols)
        self.assertEqual(domain, BusinessDomain.B2B_SAAS)
        self.assertGreaterEqual(conf, 0.70)

        # Build mock profiles
        df_deals = pd.DataFrame({
            "deal_id": [f"D{i}" for i in range(10)],
            "deal_amount": [1000.0 * i for i in range(10)],
            "stage": ["Won"] * 10
        })
        df_spend = pd.DataFrame({
            "ad_spend": [5000.0],
            "conversions": [25]
        })
        profiles = {
            "deals": TypeFingerprinter.profile_dataframe(df_deals),
            "spend": TypeFingerprinter.profile_dataframe(df_spend),
        }

        kpis = KPIEngine.discover_kpis(profiles, domain=domain)
        self.assertTrue(len(kpis) > 0)
        north_stars = [k for k in kpis if k.role == "NORTH_STAR"]
        self.assertTrue(len(north_stars) >= 1)

        # Check synthetic CAC
        cac_kpi = next((k for k in kpis if k.name == "derived_cac"), None)
        self.assertIsNotNone(cac_kpi)

    def test_relational_join_and_mass_conservation(self):
        df_orders = pd.DataFrame({
            "order_id": [1, 2, 3],
            "customer_id": ["C1", "C2", "C3"],
            "amount": [100.0, 200.0, 300.0],
        })
        # Customer table with duplicate IDs (causing fan-out)
        df_customers_duplicate = pd.DataFrame({
            "customer_id": ["C1", "C1", "C2", "C3"],
            "name": ["Alice_1", "Alice_2", "Bob", "Charlie"],
        })

        merged, passed, msg = RelationalGraph.execute_safe_join(
            df_left=df_orders,
            df_right=df_customers_duplicate,
            left_on="customer_id",
            right_on="customer_id",
            invariant_metrics=["amount"]
        )

        # Invariant should catch that order total inflated from $600 to $700
        self.assertFalse(passed)
        self.assertIn("Invariant Violated", msg)

    def test_kitagawa_variance_decomposition(self):
        # Test case: Overall rate changes, decompose into rate vs mix
        df_t0 = pd.DataFrame({
            "region": ["US", "US", "EU", "EU"],
            "conversions": [10, 10, 5, 5],
            "visitors": [100, 100, 100, 100],
        })
        df_t1 = pd.DataFrame({
            "region": ["US", "US", "EU", "EU"],
            "conversions": [12, 12, 4, 4],
            "visitors": [120, 120, 80, 80],
        })

        res = StatisticalCore.decompose_variance_rvm(
            df_t0=df_t0,
            df_t1=df_t1,
            dimension_col="region",
            numerator_col="conversions",
            denominator_col="visitors"
        )

        self.assertIn("total_variance", res)
        self.assertIn("total_rate_effect", res)
        self.assertIn("total_mix_effect", res)
        self.assertIn("primary_driver", res)
        self.assertEqual(res["sample_size_t0"], 4)
        self.assertEqual(res["sample_size_t1"], 4)
        self.assertIn("power_warning", res)
        self.assertIsNotNone(res["power_warning"])

    def test_adaptive_forecasting(self):
        # 12-period trend
        series = pd.Series([100, 110, 125, 140, 155, 170, 190, 210, 230, 255, 280, 310])
        forecast_res = StatisticalCore.adaptive_forecast(series, horizon=4)
        self.assertEqual(len(forecast_res["forecast"]), 4)
        self.assertTrue(forecast_res["forecast"][0] > 0)
        self.assertIn("EXPONENTIAL_SMOOTHING", forecast_res["model_used"])

    def test_kpi_contracts_and_no_fake_deltas(self):
        from core.visual_grammar import VisualGrammarEngine

        # Integer order_id must use nunique() for AOV, not sum(order_id)
        df = pd.DataFrame({
            "order_id": [101, 102, 103, 104],
            "revenue": [100.0, 200.0, 300.0, 400.0],
            "inventory_balance": [50, 45, 42, 38],
        })
        profiles = {"Sales": TypeFingerprinter.profile_dataframe(df)}
        kpis = KPIEngine.discover_kpis(profiles, domain=BusinessDomain.ECOMMERCE_RETAIL)
        scorecards = VisualGrammarEngine.build_scorecards({"Sales": df}, kpis, profiles)

        aov_card = next((s for s in scorecards if s["kpi_name"] == "derived_aov"), None)
        self.assertIsNotNone(aov_card)
        self.assertAlmostEqual(aov_card["value_raw"], 250.0, places=2)  # 1000 / 4 unique orders

        inv_card = next((s for s in scorecards if s["kpi_name"] == "inventory_balance"), None)
        self.assertIsNotNone(inv_card)
        self.assertEqual(inv_card["value_raw"], 38.0)  # LAST contract
        self.assertEqual(inv_card["contract_badge"], "LAST")

        # No timestamp column -> Baseline / NEUTRAL, never +12.4%
        for s in scorecards:
            self.assertEqual(s["pct_formatted"], "Baseline")
            self.assertEqual(s["trend_dir"], "NEUTRAL")

    def test_multi_metric_supermarket_22_fields_understanding(self):
        from core.orchestrator import Orchestrator
        from core.visual_grammar import VisualGrammarEngine
        from core.analyst_agent import AnalystAgent

        rows = [
            ["Invoice ID", "Market", "Country", "City", "Branch", "Sales Channel", "Customer type", "Gender",
             "Product line", "Unit price", "Quantity", "Tax 5%", "Total", "Date", "Quarter", "Month", "Time",
             "Payment", "cogs", "gross margin percentage", "gross income", "Rating"],
            ["INV-001", "APAC", "Myanmar", "Yangon", "A", "In-Store", "Member", "Female",
             "Health and beauty", 74.69, 7, 26.1415, 548.9715, "2019-01-05", "Q1", "January", "13:08",
             "Ewallet", 522.83, 4.761905, 26.1415, 9.1],
            ["INV-002", "APAC", "Myanmar", "Naypyitaw", "C", "Online", "Normal", "Female",
             "Electronic accessories", 15.28, 5, 3.82, 80.22, "2019-01-08", "Q1", "January", "10:29",
             "Cash", 76.40, 4.761905, 3.82, 9.6],
            ["INV-003", "APAC", "Myanmar", "Yangon", "A", "In-Store", "Normal", "Male",
             "Home and lifestyle", 46.33, 7, 16.2155, 340.5255, "2019-02-03", "Q1", "February", "13:23",
             "Credit card", 324.31, 4.761905, 16.2155, 7.4],
            ["INV-004", "EMEA", "Germany", "Berlin", "B", "Online", "Member", "Male",
             "Health and beauty", 58.22, 8, 23.288, 489.048, "2019-02-17", "Q1", "February", "20:33",
             "Ewallet", 465.76, 4.761905, 23.288, 8.4],
            ["INV-005", "EMEA", "France", "Paris", "B", "In-Store", "Normal", "Male",
             "Sports and travel", 86.31, 7, 30.2085, 634.3785, "2019-03-08", "Q1", "March", "10:37",
             "Ewallet", 604.17, 4.761905, 30.2085, 5.3],
            ["INV-006", "LATAM", "Brazil", "Sao Paulo", "C", "Online", "Member", "Female",
             "Electronic accessories", 85.39, 7, 29.8865, 627.6165, "2019-03-25", "Q1", "March", "18:30",
             "Credit card", 597.73, 4.761905, 29.8865, 4.1],
        ]

        session = Orchestrator.ingest_and_analyze({"Supermarket_Sales": rows})
        prof = session.profiles["Supermarket_Sales"]

        # 1. Verify every field role is understood accurately
        self.assertEqual(prof["Invoice ID"].role, ColumnRole.PRIMARY_KEY)
        self.assertEqual(prof["Date"].role, ColumnRole.TIMESTAMP)
        self.assertEqual(prof["Quarter"].role, ColumnRole.DIMENSION)
        self.assertEqual(prof["Month"].role, ColumnRole.DIMENSION)
        self.assertEqual(prof["Time"].role, ColumnRole.DIMENSION)
        self.assertEqual(prof["Product line"].role, ColumnRole.DIMENSION)
        self.assertEqual(prof["Tax 5%"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(prof["Total"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(prof["cogs"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(prof["gross income"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(prof["Quantity"].role, ColumnRole.ADDITIVE_METRIC)
        self.assertEqual(prof["Unit price"].role, ColumnRole.INTENSIVE_METRIC)
        self.assertEqual(prof["gross margin percentage"].role, ColumnRole.INTENSIVE_METRIC)
        self.assertEqual(prof["Rating"].role, ColumnRole.INTENSIVE_METRIC)

        # 2. Domain & North Star
        self.assertEqual(session.domain, BusinessDomain.ECOMMERCE_RETAIL)
        self.assertGreaterEqual(session.domain_confidence, 0.85)
        north_star = next(k for k in session.kpis if k.role == "NORTH_STAR")
        self.assertEqual(north_star.name, "Total")
        self.assertEqual(north_star.format_type, "CURRENCY")

        # 3. Synthetic KPIs & full scorecard coverage (> 8 KPIs, no false math discrepancy)
        kpi_names = [k.name for k in session.kpis]
        self.assertIn("derived_aov", kpi_names)
        self.assertIn("derived_unique_transactions", kpi_names)
        self.assertIn("derived_avg_units_per_tx", kpi_names)
        self.assertIsNone(next((c for c in session.review_cards if "math_discrepancy" in c.card_id), None))

        spec = VisualGrammarEngine.build_dashboard_spec(session)
        self.assertGreaterEqual(len(spec.hero_kpis), 8)
        self.assertGreaterEqual(len(spec.charts), 8)
        for geo_dim in ("Market", "Country", "City", "Branch"):
            self.assertIn(geo_dim, spec.dimension_values)
            self.assertTrue(any(c.dimension_col == geo_dim for c in spec.charts), f"Missing chart for {geo_dim}")
        self.assertIn("Product line", spec.dimension_values)

        # Verify Power BI Retail Core Visuals (Hourly Traffic, Geo Drill-Down, Scatter Quadrant)
        chart_types = {c.chart_type for c in spec.charts}
        self.assertIn("hourly_bar", chart_types)
        self.assertIn("geo_hierarchy", chart_types)
        self.assertIn("scatter", chart_types)
        geo_drill = next(c for c in spec.charts if c.chart_type == "geo_hierarchy")
        self.assertGreaterEqual(len(geo_drill.hierarchy_levels or []), 4)

        # 4. Verify AnalystAgent answers multi-word metric/dimension query with WEIGHTED_AVG contract
        ans = AnalystAgent.ask(session, "What is Total sales and Rating by Product line?")
        self.assertGreater(len(ans["rows"]), 0)
        self.assertIn("Product line", ans["rows"][0])
        self.assertIn("weighted_avg_Rating", ans["rows"][0])

    def test_phase2_schema_memory_and_phase3_algebraic_discovery(self):
        import tempfile
        from pathlib import Path
        from core.orchestrator import Orchestrator
        from core.schema_memory import SchemaMemory

        # Cryptic non-English ERP column names: BELNR (PK), COL_A * COL_B = COL_C, COL_C + COL_D = COL_E
        # Row 5 intentionally violates COL_A * COL_B = COL_C (10 * 5 = 50, recorded as 5)
        rows = [
            ["BELNR", "COL_A", "COL_B", "COL_C", "COL_D", "COL_E"],
            ["DOC-1001", 10.0, 2.0, 20.0, 2.0, 22.0],
            ["DOC-1002", 15.0, 4.0, 60.0, 6.0, 66.0],
            ["DOC-1003", 20.0, 3.0, 60.0, 6.0, 66.0],
            ["DOC-1004", 12.0, 5.0, 60.0, 6.0, 66.0],
            ["DOC-1005", 10.0, 5.0, 5.0, 5.0, 55.0],
            ["DOC-1006", 8.0, 4.0, 32.0, 3.2, 35.2],
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            mem = SchemaMemory(db_path=Path(tmpdir) / "mem.db")
            session1 = Orchestrator.ingest_and_analyze({"ERP_Export": rows}, schema_memory=mem)

            # Distributional PK detected despite cryptic header "BELNR"
            self.assertEqual(session1.profiles["ERP_Export"]["BELNR"].role, ColumnRole.PRIMARY_KEY)

            # Algebraic discovery found COL_A * COL_B = COL_C and flagged DOC-1005
            alg_card = next((c for c in session1.review_cards if "algebraic_discrepancy" in c.card_id), None)
            self.assertIsNotNone(alg_card)
            self.assertIn("DOC-1005", alg_card.flagged_row_ids)

            # Apply repair -> COL_C on row 5 becomes 50.0, and resolution persists to SchemaMemory
            self.assertTrue(session1.apply_review_resolution(alg_card.card_id, "recompute_algebraic"))
            self.assertAlmostEqual(float(session1.tables["ERP_Export"]["COL_C"].sum()), 282.0, places=2)

            # Second upload with same schema and auto_apply_learned=True auto-repairs without manual action
            session2 = Orchestrator.ingest_and_analyze(
                {"ERP_Export": rows},
                schema_memory=mem,
                auto_apply_learned=True,
            )
            self.assertAlmostEqual(float(session2.tables["ERP_Export"]["COL_C"].sum()), 282.0, places=2)
            self.assertIn("learned_contracts_applied", session2.ingest_metadata)

    def test_logistics_binary_rate_unit_cost_and_mad_anomalies(self):
        from core.visual_grammar import VisualGrammarEngine

        df = pd.DataFrame({
            "shipment_id": [f"S{i}" for i in range(1, 7)],
            "carrier": ["FastX", "FastX", "FastX", "QuickGo", "QuickGo", "QuickGo"],
            "distance_km": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
            "on_time": [1, 1, 0, 1, 1, 1],
            "cost": [1000.0, 1000.0, 1000.0, 100.0, 100.0, 100.0],
        })
        profiles = {"Logistics": TypeFingerprinter.profile_dataframe(df, table_name="Logistics")}
        self.assertEqual(profiles["Logistics"]["on_time"].role, ColumnRole.INTENSIVE_METRIC)
        self.assertTrue(profiles["Logistics"]["on_time"].summary_stats.get("is_binary_rate"))

        kpis = KPIEngine.discover_kpis(profiles, domain=BusinessDomain.OPERATIONS_LOGISTICS)
        kpi_names = [k.name for k in kpis]
        self.assertIn("derived_cost_per_distance", kpi_names)
        self.assertIn("derived_cost_per_shipment", kpi_names)

        scorecards = VisualGrammarEngine.build_scorecards({"Logistics": df}, kpis, profiles)
        on_time_card = next(s for s in scorecards if s["kpi_name"] == "on_time")
        self.assertEqual(on_time_card["format_type"], "PERCENTAGE")
        self.assertAlmostEqual(on_time_card["value_raw"], 5 / 6, places=3)

        cost_km_card = next(s for s in scorecards if s["kpi_name"] == "derived_cost_per_distance")
        self.assertAlmostEqual(cost_km_card["value_raw"], 5.5, places=2)

        # Robust MAD anomaly detection catches moderate spike masked by huge outlier
        series = pd.Series([100, 102, 99, 101, 98, 103, 100, 150, 10000])
        anomalies = StatisticalCore.detect_anomalies(series, threshold_z=2.5)
        flagged_vals = {a["value"] for a in anomalies}
        self.assertIn(10000.0, flagged_vals)
        self.assertIn(150.0, flagged_vals)

    def test_syntra_eda_stats_investigator_preview_undo_and_reports(self):
        """Release 1: EDA grain/dictionary, hypothesis testing, OLS driver regression, preview/undo, Markdown/Excel exports."""
        rng = np.random.default_rng(42)
        rows = []
        regions = [("North", 300.0), ("South", 140.0), ("West", 210.0)]
        for i in range(60):
            region, base_rev = regions[i % 3]
            units = int(rng.integers(1, 10))
            rev = round(base_rev + units * 25.0 + float(rng.normal(0, 8)), 2)
            rows.append({
                "order_id": f"ORD-{1000 + i}",
                "order_date": f"2026-01-{(i % 28) + 1:02d}",
                "region": region,
                "revenue": rev if i != 5 else np.nan,
                "units": units,
            })
        df = pd.DataFrame(rows)

        raw_grid = [df.columns.tolist()] + df.where(pd.notna(df), None).values.tolist()
        session = Orchestrator.ingest_and_analyze(
            raw_tabs={"Orders": raw_grid},
            objective="Identify why revenue differs across regions and what drives order value",
            autonomy_mode="autonomous_supervised",
        )
        Orchestrator.populate_syntra_deliverables(session)

        # 1. EDA grain & data dictionary
        self.assertIn("table_grains", session.eda_summary)
        self.assertEqual(session.eda_summary["table_grains"][0]["entity_key"], "order_id")
        self.assertGreaterEqual(len(session.eda_summary["data_dictionary"]), 5)

        # 2. Hypothesis testing & OLS driver regression
        hyp = StatisticalCore.run_group_comparison(df.dropna(), "region", "revenue")
        self.assertIsNotNone(hyp)
        self.assertTrue(hyp["is_significant"])
        self.assertLess(hyp["p_value"], 0.01)

        reg = StatisticalCore.run_driver_regression(df.dropna(), "revenue", ["units"])
        self.assertIsNotNone(reg)
        self.assertGreater(reg["r_squared"], 0.25)
        self.assertEqual(reg["drivers"][0]["feature"], "units")

        # 3. Autonomous Investigator & Report Generator
        inv = session.investigation
        self.assertGreaterEqual(len(inv.get("findings", [])), 1)
        self.assertGreaterEqual(len(inv.get("recommendations", [])), 1)

        md = ReportGenerator.to_markdown(session.report)
        self.assertIn("Executive Analytical Report", md)
        xlsx = ReportGenerator.to_excel_bytes(
            session.working_tables,
            session.report,
            session.eda_summary,
            session.execution_ledger.to_list(),
        )
        self.assertGreater(len(xlsx), 1000)

        # 4. Supervised Preview + Apply + Undo restores original row count
        unresolved = [c for c in session.review_cards if c.card_id not in session.resolved_reviews]
        self.assertGreaterEqual(len(unresolved), 1)
        card = next((c for c in unresolved if c.category == "DATA_QUALITY"), unresolved[0])
        drop_choice = next((o for o in card.options if "drop" in o["id"]), card.options[0])
        preview = session.preview_review_resolution(card.card_id, drop_choice["id"])
        self.assertIsNotNone(preview)
        self.assertIn("rows_before", preview)
        self.assertIn("rows_after", preview)

        tbl_name = card.target_table or "Orders"
        before_len = len(session.working_tables[tbl_name])
        session.apply_review_resolution(card.card_id, drop_choice["id"])
        Orchestrator.recompute_session(session)
        Orchestrator.populate_syntra_deliverables(session)
        self.assertGreaterEqual(len(session.dataset_versions), 1)

        undone = session.undo_last_repair()
        self.assertTrue(undone)
        self.assertEqual(len(session.working_tables[tbl_name]), before_len)

    def test_env_loader_and_gemini_integration(self):
        """Verifies .env loading and Gemini REST payload parsing without network calls."""
        import json
        import pathlib
        import tempfile
        from unittest.mock import MagicMock, patch
        from core.analyst_agent import AnalystAgent, load_env_file

        self.assertFalse(AnalystAgent._is_configured_key(""))
        self.assertFalse(AnalystAgent._is_configured_key("your-gemini-api-key-here"))
        self.assertTrue(AnalystAgent._is_configured_key("AIzaSyDummyKey123"))

        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = pathlib.Path(tmpdir) / ".env"
            env_file.write_text('TEST_GEMINI_VAR="gemini-test-secret"\n', encoding="utf-8")
            os.environ.pop("TEST_GEMINI_VAR", None)
            load_env_file(env_file)
            self.assertEqual(os.environ.get("TEST_GEMINI_VAR"), "gemini-test-secret")
            os.environ.pop("TEST_GEMINI_VAR", None)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "duckdb_sql": "SELECT COUNT(*) AS row_count FROM \"Orders\"",
                            "narrative": "Here is what jumps out from your Orders data.",
                        })
                    }]
                }
            }]
        }
        with patch("core.analyst_agent.httpx.post", return_value=mock_resp):
            parsed = AnalystAgent._call_gemini("AIzaSyDummyKey123", "system", "user")
            self.assertIsNotNone(parsed)
            self.assertEqual(parsed["narrative"], "Here is what jumps out from your Orders data.")

    def test_garbled_encoding_and_ambiguous_dates_warnings(self):
        # 1. Garbled latin1 bytes trigger encoding warning & ReviewCard
        bad_csv = b"order_id,region,amount\nO1,Caf\xe9 Nord,100\nO2,Sao\xffPaulo,200\n"
        tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(bad_csv, filename="dirty.csv")
        self.assertTrue(meta.get("garbled_text_detected"))
        self.assertGreater(len(meta.get("warnings", [])), 0)

        # 2. Ambiguous numeric DD/MM vs MM/DD dates (both parts <= 12)
        ambig_grid = [
            ["order_id", "order_date", "amount"],
            ["O1", "01/02/2026", 100],
            ["O2", "03/04/2026", 200],
            ["O3", "05/06/2026", 300],
            ["O4", "07/08/2026", 400],
            ["O5", "09/10/2026", 500],
        ]
        islands = SpatialExtractor.parse_raw_sheet_grid(ambig_grid, tab_name="Orders")
        df = islands[0].df
        self.assertIn("order_date", df.attrs.get("ambiguous_dates", {}))
        profiles = {"Orders": TypeFingerprinter.profile_dataframe(df)}
        _, cards = ConfidenceEngine.evaluate(
            tables_count=1,
            profiles=profiles,
            joins=[],
            kpis=[],
            domain_confidence=0.9,
            tables={"Orders": df},
            ingest_metadata=meta,
        )
        card_ids = {c.card_id for c in cards}
        self.assertIn("ambiguous_date_Orders_order_date", card_ids)
        self.assertIn("encoding_garbled_Orders", card_ids)

    def test_bh_adjustment_and_incomplete_trailing_day_exclusion(self):
        # Build 10 daily rows with 100 orders/rows per day for first 9 days, and only 1 row on trailing 10th day
        rows = []
        dates = pd.date_range("2026-01-01", periods=10, freq="D")
        for day_idx, dt in enumerate(dates):
            count_for_day = 1 if day_idx == 9 else 8
            for j in range(count_for_day):
                rows.append({
                    "order_id": f"O-{day_idx}-{j}",
                    "order_date": dt.strftime("%Y-%m-%d"),
                    "region": "North" if j % 2 == 0 else "South",
                    "revenue": (1200.0 + (j % 5) * 40.0 + day_idx * 5.0) if (j % 2 == 0) else (250.0 + (j % 5) * 15.0),
                })
        df = pd.DataFrame(rows)
        df["order_date"] = pd.to_datetime(df["order_date"])
        profiles = {"Orders": TypeFingerprinter.profile_dataframe(df)}
        pacing = AutonomousInvestigator._compute_trend_pacing(
            df, profiles["Orders"], metric_col="revenue", kpi_name="Revenue"
        )
        self.assertIsNotNone(pacing)
        self.assertEqual(pacing["excluded_incomplete_trailing_date"], "2026-01-10")
        self.assertEqual(pacing["complete_days_used"], 9)

        kpis = KPIEngine.discover_kpis(profiles, BusinessDomain.ECOMMERCE_RETAIL)
        inv = AutonomousInvestigator.investigate({"Orders": df}, profiles, kpis)
        self.assertGreater(len(inv.get("findings", [])), 0)
        self.assertGreater(len(inv.get("hypothesis_tests", [])), 0)
        for f in inv["findings"]:
            self.assertIn("plain_summary", f)
            self.assertIn("next_action", f)
            self.assertNotIn("caused by", f["plain_summary"].lower())
        for ht in inv.get("hypothesis_tests", []):
            self.assertIn("adjusted_p_value", ht)

    def test_causal_overclaim_and_directional_mismatch_validation(self):
        from core.verification import ResultValidator

        schema_ctx = {
            "tables": {"Orders": {"columns": [{"name": "Gross_Revenue_USD"}]}},
            "kpis": [{"name": "gross_rev", "display_name": "Gross Revenue USD", "formula": "SUM(Gross_Revenue_USD)"}],
            "trend_pacing": {"velocity_pct": -12.5},
        }
        v_causal = ResultValidator.validate(
            rows=[{"total": 500.0}],
            sql='SELECT SUM("Gross_Revenue_USD") AS total FROM "Orders"',
            schema_ctx=schema_ctx,
            narrative="Discounts proved causal and directly caused pricing shifts.",
            is_llm_narrative=True,
        )
        self.assertFalse(v_causal["passed"])
        self.assertTrue(any("causal" in w.lower() for w in v_causal["warnings"]))

        v_dir = ResultValidator.validate(
            rows=[{"total": 500.0}],
            sql='SELECT SUM("Gross_Revenue_USD") AS total FROM "Orders"',
            schema_ctx=schema_ctx,
            narrative="Overall revenue trend is up strongly this week.",
            is_llm_narrative=True,
        )
        self.assertFalse(v_dir["passed"])
        self.assertTrue(any("velocity" in w.lower() or "direction" in w.lower() for w in v_dir["warnings"]))

    def test_supervised_gemini_analytics_proposals(self):
        import json
        from core.visual_grammar import VisualGrammarEngine

        df = pd.DataFrame({
            "Order_ID": ["O1", "O2", "O3", "O4", "O5", "O6"],
            "Region": ["North", "North", "South", "South", "West", "West"],
            "Revenue_USD": [1000.0, 1200.0, 800.0, 600.0, 1500.0, 900.0],
            "Shipping_Cost": [100.0, 120.0, 90.0, 70.0, 150.0, 90.0],
        })
        tabs = SheetLoader.load_from_dataframe_dict({"Orders": df})
        session = Orchestrator.ingest_and_analyze(tabs)

        # Fake Gemini response containing 1 valid KPI, 1 hallucinated-column KPI (must be rejected), and 1 chart title rewrite
        first_chart_id = VisualGrammarEngine.build_dashboard_spec(session).charts[0].chart_id

        def mock_llm(_sys_prompt, user_prompt):
            # Privacy: raw cell IDs like O1/O2 should never be in schema prompt
            self.assertNotIn("O1", user_prompt)
            return json.dumps({
                "brand_title": "Regional Commerce Telemetry",
                "brand_tagline": "Reconciling Net Revenue & Logistics Overhead",
                "kpi_proposals": [
                    {
                        "display_name": "Freight Share %",
                        "table_name": "Orders",
                        "source_columns": ["Shipping_Cost", "Revenue_USD"],
                        "operator": "/",
                        "format_type": "PERCENTAGE",
                        "rationale": "Tracks shipping overhead relative to gross sales.",
                    },
                    {
                        "display_name": "Bogus Fake Metric",
                        "table_name": "Orders",
                        "source_columns": ["Nonexistent_Col", "Revenue_USD"],
                        "operator": "/",
                        "format_type": "NUMBER",
                        "rationale": "Should be discarded by deterministic column validator.",
                    },
                ],
                "chart_title_proposals": {
                    first_chart_id: {
                        "title": "Revenue Mix by Market Territory",
                        "subtitle": "Approved executive naming",
                    }
                },
            })

        proposals = Orchestrator.populate_ai_proposals(session, llm_callable=mock_llm, force=True)
        self.assertIsNotNone(proposals)
        self.assertEqual(len(proposals["kpi_proposals"]), 1)
        self.assertEqual(proposals["kpi_proposals"][0]["display_name"], "Freight Share %")
        self.assertEqual(proposals["titles_status"], "pending")

        # Before user approval: proposed KPI and chart titles must NOT appear yet
        pre_spec = VisualGrammarEngine.build_dashboard_spec(session)
        self.assertFalse(any(k.display_name == "Freight Share %" for k in pre_spec.hero_kpis))
        self.assertNotEqual(pre_spec.charts[0].title, "Revenue Mix by Market Territory")

        # Supervised approval: KPI + business chart titles apply cleanly & compute in DuckDB/KPIEngine
        pid = proposals["kpi_proposals"][0]["proposal_id"]
        self.assertTrue(Orchestrator.apply_ai_proposal(session, "kpi", proposal_id=pid, approve=True))
        self.assertTrue(Orchestrator.apply_ai_proposal(session, "chart_titles", approve=True))

        post_spec = VisualGrammarEngine.build_dashboard_spec(session)
        freight_kpi = next((k for k in post_spec.hero_kpis if k.display_name == "Freight Share %"), None)
        self.assertIsNotNone(freight_kpi)
        self.assertAlmostEqual(freight_kpi.value_raw, 620.0 / 6000.0, places=3)
        self.assertEqual(post_spec.charts[0].title, "Revenue Mix by Market Territory")

    def test_evidence_citations_and_repair_diff_tracking(self):
        from core.verification import EvidenceBuilder

        schema_ctx = {
            "tables": {"Orders": {"columns": [{"name": "Region"}, {"name": "Revenue_USD"}]}},
            "kpis": [{"name": "Revenue_USD", "display_name": "Revenue USD"}],
        }
        ev = EvidenceBuilder.build(
            sql='SELECT "Region", SUM("Revenue_USD") AS total_rev FROM "Orders" GROUP BY 1',
            rows=[
                {"Region": "North", "total_rev": 1500.0},
                {"Region": "South", "total_rev": 900.0},
            ],
            schema_ctx=schema_ctx,
            confidence_state="Verified",
            limitations=[],
        )
        self.assertTrue(ev["query_id"].startswith("qry_"))
        self.assertEqual(ev["cited_tables"], ["Orders"])
        self.assertEqual(len(ev["cited_rows_preview"]), 2)
        self.assertIn("Row 1:", ev["cited_rows_preview"][0])
        self.assertIn("Region=North", ev["cited_rows_preview"][0])

    def test_non_numeric_directory_entity_dashboard_building(self):
        from core.analyst_agent import AnalystAgent
        from core.visual_grammar import VisualGrammarEngine

        df = pd.DataFrame({
            "id": [f"CON-{i}" for i in range(1, 25)],
            "account_id": [f"ACC-{(i % 6) + 1}" for i in range(1, 25)],
            "owner_id": [f"OWN-{(i % 3) + 1}" for i in range(1, 25)],
            "first_name": [f"User{i}" for i in range(1, 25)],
            "last_name": [f"Test{i}" for i in range(1, 25)],
            "email": [f"user{i}@example.com" for i in range(1, 25)],
            "phone": [f"555-01{i:02d}" for i in range(1, 25)],
            "title": (["VP Sales", "Director", "Manager", "Analyst"] * 6),
            "department": (["Sales", "Marketing", "Engineering"] * 8),
            "lead_source": (["Web", "Partner", "Referral", "Event"] * 6),
            "created_date": pd.date_range("2025-01-01", periods=24, freq="D").strftime("%Y-%m-%d").tolist(),
            "is_primary": (["True", "False"] * 12),
        })
        tabs = SheetLoader.load_from_dataframe_dict({"contact": df})
        session = Orchestrator.ingest_and_analyze(tabs)
        spec = VisualGrammarEngine.build_dashboard_spec(session)

        self.assertGreaterEqual(len(spec.hero_kpis), 4)
        self.assertEqual(spec.hero_kpis[0].display_name, "Total Contacts")
        self.assertEqual(spec.hero_kpis[0].value_raw, 24.0)
        self.assertGreaterEqual(len(spec.charts), 4)
        self.assertIn("lead_source", spec.dimension_values)
        self.assertIn("department", spec.dimension_values)

        ans = AnalystAgent.ask(session, "Contacts by lead_source", llm_callable=None)
        self.assertEqual(len(ans["rows"]), 4)
        self.assertIn("lead_source", ans["rows"][0])

    def test_single_dimension_with_foreign_keys_fallback(self):
        from core.visual_grammar import VisualGrammarEngine

        df = pd.DataFrame({
            "id": [f"ORD-{i}" for i in range(1, 25)],
            "owner_id": [f"OWN-{(i % 6) + 1}" for i in range(1, 25)],
            "account_id": [f"ACC-{(i % 8) + 1}" for i in range(1, 25)],
            "status": ["Fulfilled"] * 24,  # Single-value slice
            "contract_term_months": ([12, 24, 36] * 8),
            "total_amount": [10000 + i * 500 for i in range(24)],
            "created_date": pd.date_range("2025-12-01", periods=24, freq="D").strftime("%Y-%m-%d").tolist(),
        })
        tabs = SheetLoader.load_from_dataframe_dict({"order": df})
        session = Orchestrator.ingest_and_analyze(tabs)
        spec = VisualGrammarEngine.build_dashboard_spec(session)

        dim_charts = [c for c in spec.charts if c.chart_type in ("donut", "pareto_bar", "comparative_bar")]
        self.assertGreaterEqual(len(dim_charts), 2)
        self.assertTrue(any(c.dimension_col in ("owner_id", "contract_term_months", "account_id") for c in dim_charts))

    def test_pii_redaction_and_two_tier_gemini_routing(self):
        from core.analyst_agent import AnalystAgent
        from core.pii_scrubber import REDACTED_PLACEHOLDER, is_pii_column

        self.assertTrue(is_pii_column("customer_email"))
        self.assertTrue(is_pii_column("phone_number"))
        self.assertTrue(is_pii_column("first_name"))
        self.assertTrue(is_pii_column("street_address"))
        self.assertFalse(is_pii_column("Product_Name"))
        self.assertFalse(is_pii_column("Account_Name"))
        self.assertFalse(is_pii_column("Region"))

        complex_models = AnalystAgent._gemini_models_for_tier("complex")
        lite_models = AnalystAgent._gemini_models_for_tier("lite")
        self.assertEqual(complex_models[0], os.environ.get("GEMINI_COMPLEX_MODEL", "gemini-3.5-flash"))
        self.assertEqual(lite_models[0], os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
        self.assertNotIn("gemini-2.5-flash", complex_models)
        self.assertNotIn("gemini-2.5-flash", lite_models)

        df = pd.DataFrame({
            "order_id": ["O1", "O2", "O3", "O4"],
            "customer_email": ["alice@secret.io", "bob@secret.io", "carol@secret.io", "dave@secret.io"],
            "phone_number": ["555-0101", "555-0102", "555-0103", "555-0104"],
            "Region": ["North", "North", "South", "West"],
            "Revenue_USD": [100.0, 200.0, 150.0, 300.0],
        })
        tabs = SheetLoader.load_from_dataframe_dict({"Orders": df})
        session = Orchestrator.ingest_and_analyze(tabs)
        schema_ctx = AnalystAgent.build_schema_context(session)
        prompt = AnalystAgent._build_llm_user_prompt("Total revenue by Region", schema_ctx)

        self.assertNotIn("alice@secret.io", prompt)
        self.assertNotIn("555-0101", prompt)
        self.assertIn(REDACTED_PLACEHOLDER, prompt)
        self.assertIn("Region", prompt)

    def test_supervised_gemini_cleaning_aliases_and_sanity_hitl(self):
        import json

        df = pd.DataFrame({
            "order_id": ["O1", "O2", "O3", "O4", "O5", "O6"],
            "customer_email": [
                "a@corp.com", "b@corp.com", "c@corp.com",
                "d@corp.com", "e@corp.com", "f@corp.com",
            ],
            "Region": ["North America", "N. America", "NA", "EMEA", "EMEA", "APAC"],
            "order_date": [
                "2026-03-01", "2026-03-02", "2026-03-03",
                "2026-03-04", "2026-03-10", "2026-03-06",
            ],
            "ship_date": [
                "2026-03-03", "2026-03-04", "2026-03-05",
                "2026-03-06", "2026-03-01", "2026-03-08",  # Row O5 has ship_date < order_date
            ],
            "Revenue_USD": [1000.0, 1200.0, 800.0, 900.0, 500.0, 1100.0],
        })
        tabs = SheetLoader.load_from_dataframe_dict({"Orders": df})
        session = Orchestrator.ingest_and_analyze(tabs)

        def mock_clean_llm(_sys_prompt, user_msg):
            # PII emails must never appear in the cleaning prompt payload
            self.assertNotIn("a@corp.com", user_msg)
            self.assertNotIn("b@corp.com", user_msg)
            self.assertIn("N. America", user_msg)
            return json.dumps({
                "alias_merges": [
                    {
                        "table_name": "Orders",
                        "column": "Region",
                        "canonical_value": "North America",
                        "variants": ["N. America", "NA"],
                        "rationale": "Abbreviation and period variant of North America.",
                    }
                ],
                "sanity_rules": [
                    {
                        "table_name": "Orders",
                        "rule_name": "Ship Date Precedes Order Date",
                        "where_sql": "CAST(ship_date AS DATE) < CAST(order_date AS DATE)",
                        "description": "Fulfillment timestamp cannot occur before order placement.",
                    },
                    {
                        "table_name": "Orders",
                        "rule_name": "Blocked SQL Injection Rule",
                        "where_sql": "1=1; DROP TABLE Orders",
                        "description": "Must be rejected by SQL validator.",
                    },
                ],
            })

        res = Orchestrator.populate_cleaning_proposals(session, llm_callable=mock_clean_llm, force=True)
        self.assertIsNotNone(res)
        self.assertEqual(res["alias_cards_count"], 1)
        self.assertEqual(res["sanity_cards_count"], 1)
        self.assertFalse(session.is_autonomous())

        alias_card = next((c for c in session.review_cards if c.repair_action == "merge_aliases"), None)
        sanity_card = next(
            (c for c in session.review_cards if c.repair_action == "drop_rows" and (c.repair_params or {}).get("rule_sql")),
            None,
        )
        self.assertIsNotNone(alias_card)
        self.assertIsNotNone(sanity_card)
        self.assertEqual(len(sanity_card.repair_params["row_indices"]), 1)

        # Preview + Apply Category Alias Merge
        preview = session.preview_review_resolution(alias_card.card_id, "merge_aliases")
        self.assertIsNotNone(preview)
        self.assertEqual(preview["rows_after"], 6)

        session.apply_review_resolution(alias_card.card_id, "merge_aliases")
        Orchestrator.recompute_session(session)
        self.assertEqual(
            int((session.working_tables["Orders"]["Region"] == "North America").sum()),
            3,
        )
        self.assertIsNotNone(session.last_repair_diff)

        # Apply SQL Sanity Drop + verify undo restores row cleanly
        session.apply_review_resolution(sanity_card.card_id, "drop_rows")
        Orchestrator.recompute_session(session)
        self.assertEqual(len(session.working_tables["Orders"]), 5)

        self.assertTrue(session.undo_last_repair())
        self.assertEqual(len(session.working_tables["Orders"]), 6)

    def test_dirty_enterprise_workbook_stitching_fx_and_unpivot(self):
        """
        Tests messy real-world SaaS/ERP spreadsheets end-to-end:
        - Headerless stacked blocks on the same sheet stitched instead of promoting data rows as column headers
        - Mid-table SUBTOTAL BLOCK (MIXED FX! DO NOT SUM!) removal
        - Mixed US/EU/INR currencies, accounting negatives, '37 sent' units, mixed %/decimals, and mixed date formats
        - Skipping README_Dump / DEPRECATED FX rate joins
        - Supervised Gemini + deterministic FX normalization (normalize_fx) & wide matrix unpivot (unpivot_wide) + Undo
        """
        import json

        crm_grid = [
            ["Account_ID", "Company", "Domain", "Market", "ICP Score", "Created"],
            ["ACC-1101", "ZenithLabs", "zenith.co.uk", "UK", "74", "2025-11-11"],
            ["ACC-1598", "Crest Flow", "crestflow.com", "United States", "97", "14/04/2026"],
            [],  # Blank divider separating stacked headerless block
            ["ACC-1583", "Pulse Works LLC", "pulseworks582.in", "India", "52", "03-Jun-2025"],
            ["ACC-1589", "Strata Labs", "stratalabs.de", "Germany/EU", "98", "12-20-2025"],
        ]
        deals_grid = [
            ["Deal_ID", "Market", "Currency_Code", "List_ACV_Local", "Discount_Pct", "Emails_Sent"],
            ["DL-3113", "UK", "GBP", "£11,488.38", "13.8", "37 sent"],
            ["DL-3122", "EU", "EUR", "28.840,60 €", "0.128", "34"],
            ["DL-3473", "india", "INR", "₹19,49,731.84", "11.4%", "40 sent"],
            ["DL-3095", "US", "USD", "($1,250.00)", "0.05", "18"],
        ]
        ad_spend_grid = [
            ["Cost_Type", "Market", "Currency", "Jan-25", "Feb-25", "Mar-25", "Apr-25"],
            ["Program Spend", "Singapore", "SGD", 2656.82, 2845.14, 2562.20, 2603.39],
            ["SUBTOTAL BLOCK 1 (AD SPEND ONLY — MIXED FX! DO NOT SUM!)", None, None, 2656.82, None, None, None],
            [],
            ["Cost_Type", "Market", "Currency", "Jan-25", "Feb-25", "Mar-25", "Apr-25"],
            ["Sales Comp", "US", "USD", 11400.0, 11400.0, 11400.0, 11400.0],
        ]
        fx_grid = [
            ["Currency", "Units_Per_USD_Dec2026", "Status"],
            ["USD", 1.0, "ACTIVE"],
            ["GBP", 0.80, "ACTIVE"],
            ["EUR", 0.90, "ACTIVE"],
            ["INR", 85.0, "ACTIVE"],
            ["SGD", 1.30, "ACTIVE"],
        ]
        fx_deprecated_grid = [
            ["Currency", "Units_Per_USD_FY25", "Status"],
            ["USD", 1.0, "DEPRECATED"],
            ["GBP", 0.75, "DEPRECATED"],
        ]
        readme_grid = [
            ["Section", "Notes"],
            ["Overview", "Internal documentation dump only."],
        ]

        raw_tabs = {
            "1_CRM_Accounts": crm_grid,
            "2_Deals": deals_grid,
            "4_Ad_Spend_WIDE_MATRIX": ad_spend_grid,
            "6_FX_Rates_Dec2026": fx_grid,
            "6_FX_Rates_FY25_Old": fx_deprecated_grid,
            "README_Dump": readme_grid,
        }
        session = Orchestrator.ingest_and_analyze(raw_tabs)

        # 1. Stacked blocks stitched cleanly -> NO bogus 1_CRM_Accounts_island_2 with 'ACC-1583' header!
        self.assertIn("1_CRM_Accounts", session.working_tables)
        self.assertNotIn("1_CRM_Accounts_island_2", session.working_tables)
        self.assertEqual(len(session.working_tables["1_CRM_Accounts"]), 4)
        self.assertIn("ACC-1583", session.working_tables["1_CRM_Accounts"]["Account_ID"].tolist())

        # 2. Mixed currencies, EU decimals, INR lakh commas, accounting parens, mixed %, '37 sent', mixed dates coerced
        deals = session.working_tables["2_Deals"]
        self.assertAlmostEqual(float(deals.loc[0, "List_ACV_Local"]), 11488.38, places=2)
        self.assertAlmostEqual(float(deals.loc[1, "List_ACV_Local"]), 28840.60, places=2)
        self.assertAlmostEqual(float(deals.loc[2, "List_ACV_Local"]), 1949731.84, places=2)
        self.assertAlmostEqual(float(deals.loc[3, "List_ACV_Local"]), -1250.00, places=2)
        self.assertAlmostEqual(float(deals.loc[0, "Discount_Pct"]), 0.138, places=3)
        self.assertAlmostEqual(float(deals.loc[2, "Discount_Pct"]), 0.114, places=3)
        self.assertEqual(float(deals.loc[0, "Emails_Sent"]), 37.0)
        self.assertEqual(int(session.working_tables["1_CRM_Accounts"]["Created"].isna().sum()), 0)

        # 3. Subtotal banner stripped & stacked ad spend unified without deprecated FX / README false joins
        ad_df = session.working_tables["4_Ad_Spend_WIDE_MATRIX"]
        self.assertEqual(len(ad_df), 2)
        self.assertFalse(any(j.from_table == "README_Dump" or j.to_table == "README_Dump" for j in session.joins))
        self.assertFalse(any(j.from_table == "6_FX_Rates_FY25_Old" or j.to_table == "6_FX_Rates_FY25_Old" for j in session.joins))
        self.assertFalse(any(not j.is_safe and j.from_col in ("Market", "Currency") for j in session.joins))

        # 4. Gemini semantic cleaning + FX normalize + wide matrix unpivot HITL apply & undo
        def mock_clean_llm(_sys, user_msg):
            self.assertIn("4_Ad_Spend_WIDE_MATRIX", user_msg)
            return json.dumps({
                "alias_merges": [
                    {
                        "table_name": "2_Deals",
                        "column": "Market",
                        "canonical_value": "India",
                        "variants": ["india"],
                        "rationale": "Normalize lowercase market name.",
                    }
                ]
            })

        res = Orchestrator.populate_cleaning_proposals(session, llm_callable=mock_clean_llm, force=True)
        self.assertIsNotNone(res)
        self.assertGreaterEqual(res["alias_cards_count"], 1)
        self.assertGreaterEqual(res["fx_cards_count"], 1)
        self.assertGreaterEqual(res["unpivot_cards_count"], 1)

        fx_card = next(c for c in session.review_cards if c.repair_action == "normalize_fx" and c.target_table == "2_Deals")
        session.apply_review_resolution(fx_card.card_id, "normalize_fx")
        Orchestrator.recompute_session(session)
        self.assertIn("List_ACV_USD", session.working_tables["2_Deals"].columns)
        # EUR 28840.60 / 0.90 = 32045.11
        self.assertAlmostEqual(float(session.working_tables["2_Deals"].loc[1, "List_ACV_USD"]), 32045.11, places=1)

        unpivot_card = next(c for c in session.review_cards if c.repair_action == "unpivot_wide")
        session.apply_review_resolution(unpivot_card.card_id, "unpivot_wide")
        Orchestrator.recompute_session(session)
        self.assertEqual(len(session.working_tables["4_Ad_Spend_WIDE_MATRIX"]), 8)  # 2 rows * 4 month columns

        self.assertTrue(session.undo_last_repair())
        self.assertEqual(len(session.working_tables["4_Ad_Spend_WIDE_MATRIX"]), 2)

    def test_contract_exporter_and_gated_readonly_db_connector(self):
        """Verifies P2 dbt/semantic YAML contract exports and read-only DB connector safety."""
        import os
        import sqlite3
        import tempfile
        from unittest.mock import patch
        import yaml
        from core.contract_exporter import ContractExporter
        from ingestion.db_connector import (
            ConnectorDisabledError,
            ReadOnlyDBConnector,
            UnsafeConnectorQueryError,
        )

        df = pd.DataFrame({
            "order_id": ["O1", "O2", "O3"],
            "order_date": ["2026-01-01", "2026-01-02", "2026-01-03"],
            "region": ["North", "South", "North"],
            "revenue": [100.0, 200.0, 150.0],
        })
        grid = [df.columns.tolist()] + df.values.tolist()
        session = Orchestrator.ingest_and_analyze({"Orders": grid})
        Orchestrator.populate_syntra_deliverables(session)

        dbt_yaml = yaml.safe_load(ContractExporter.to_dbt_schema_yaml(session))
        self.assertEqual(dbt_yaml["version"], 2)
        self.assertEqual(dbt_yaml["models"][0]["meta"]["source_table_name"], "Orders")
        col_map = {c["name"]: c for c in dbt_yaml["models"][0]["columns"]}
        self.assertIn("unique", col_map["order_id"]["data_tests"])
        self.assertIn("not_null", col_map["order_id"]["data_tests"])

        sem_yaml = yaml.safe_load(ContractExporter.to_semantic_model_yaml(session))
        self.assertGreaterEqual(len(sem_yaml["metrics"]), 1)

        mem_target, mem_uri = ReadOnlyDBConnector._build_sqlite_connect_target("sqlite:///:memory:")
        self.assertEqual(mem_target, ":memory:")
        self.assertFalse(mem_uri)
        posix_target, posix_uri = ReadOnlyDBConnector._build_sqlite_connect_target("sqlite:////tmp/syntra_test.db")
        self.assertTrue(posix_target.startswith("file:///"))
        self.assertFalse(posix_target.startswith("file://tmp"))
        self.assertTrue(posix_target.endswith("syntra_test.db?mode=ro"))
        self.assertTrue(posix_uri)

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tmp_db = tf.name
        try:
            con = sqlite3.connect(tmp_db)
            con.execute("CREATE TABLE sales (id INTEGER, amount REAL)")
            con.execute("INSERT INTO sales VALUES (1, 99.5), (2, 120.0)")
            con.commit()
            con.close()

            with patch.dict(os.environ, {"ENABLE_DB_CONNECTORS": "false"}):
                with self.assertRaises(ConnectorDisabledError):
                    ReadOnlyDBConnector.fetch_dataframe(f"sqlite:///{tmp_db}", "SELECT * FROM sales")

            with patch.dict(os.environ, {"ENABLE_DB_CONNECTORS": "true"}):
                with self.assertRaises(UnsafeConnectorQueryError):
                    ReadOnlyDBConnector.fetch_dataframe(f"sqlite:///{tmp_db}", "DELETE FROM sales")
                with self.assertRaises(UnsafeConnectorQueryError):
                    ReadOnlyDBConnector.fetch_dataframe(f"sqlite:///{tmp_db}", "SELECT * FROM sales; DROP TABLE sales")
                res_df, meta = ReadOnlyDBConnector.fetch_dataframe(
                    f"sqlite:///{tmp_db}", "SELECT id, amount FROM sales ORDER BY id"
                )
                self.assertEqual(len(res_df), 2)
                self.assertEqual(meta["driver"], "sqlite")
        finally:
            if os.path.exists(tmp_db):
                os.remove(tmp_db)

    def test_messy_sales_manufacturing_gtm_gate(self):
        """
        Regression gate mirroring real-world messy_sales_manufacturing_data:
        catches missing COGS (no fake 99% margin), Price*Qty mismatch, boolean explosion,
        mixed-case categories, sentinel nulls, duplicate IDs, free-text Notes exclusion,
        2029 future dates, DRAFT PDF branding, no 'Evaluated 50/50', and clean post-repair recovery.
        """
        import re
        import zlib
        from core.chart_snapshot import render_headless_charts_from_specs
        from core.visual_grammar import VisualGrammarEngine

        rows = [
            ["Order_ID", "Order_Date", "Product_Category", "Return_Flag", "Quantity", "Unit_Price", "Shipping_Cost", "Total_Revenue", "Notes"],
            ["ORD-1001", "2024-02-15", "Machinery Parts", "No", 10, 1250.0, 120.0, 100.0, "Duplicate entry re-submitted by portal"],
            ["ORD-1001", "2024-03-15", "Machinery Parts", "no", 10, 1250.0, 120.0, 100.0, "Duplicate entry re-submitted by portal"],
            ["ORD-1002", "2024-04-10", "machinery parts", "NO", 15, 1250.0, 140.0, 150.0, "Repeat bulk order"],
            ["ORD-1003", "2024-05-12", "Industrial Parts", "n", 12, 1250.0, 110.0, 120.0, "None"],
            ["ORD-1004", "2024-06-18", "Industrial Parts", "N", 20, 1250.0, 150.0, 200.0, "--"],
            ["ORD-1005", "2024-07-20", "Electronics", "False", 18, 1250.0, 130.0, 180.0, "Standard delivery confirmed"],
            ["ORD-1006", "2024-08-14", "electronics", "Yes", 25, 1250.0, 160.0, 250.0, "Customer requested return label"],
            ["ORD-1007", "2024-09-22", "Machinery Parts", "True", 30, 1250.0, 175.0, 300.0, "Damaged packaging reported"],
            ["ORD-1008", "2024-10-15", "Industrial Parts", "No", 22, 1250.0, 135.0, 220.0, "None"],
            ["ORD-1009", "2024-11-19", "None", "No", 16, 1250.0, 125.0, 160.0, "Manual adjustment"],
            ["ORD-1010", "2024-12-08", "--", "False", 14, 1250.0, 115.0, 140.0, "Follow up required"],
            ["ORD-1011", "2025-01-12", "Electronics", "No", None, 1250.0, 95.0, 145.0, "Quantity omitted by ERP sync"],
            ["ORD-1012", "2029-07-31", "Machinery Parts", "No", 5, 1250.0, 50.0, 50.0, "Future placeholder record"],
        ]

        session = Orchestrator.ingest_and_analyze({"messy_sales_manufacturing_data": rows})

        # 1. Domain & KPI safety: NEVER fabricate Gross Margin % from Shipping_Cost
        kpi_names = {k.name for k in session.kpis}
        self.assertNotIn("derived_gross_margin_pct", kpi_names)
        self.assertIn("derived_shipping_pct_revenue", kpi_names)

        # 2. All 5 dirty-data blockers must be detected & score held strictly below 0.85
        actions = {c.repair_action for c in session.review_cards}
        self.assertLess(session.confidence_score, 0.85)
        self.assertFalse(session.is_autonomous())
        self.assertIn("normalize_booleans", actions)
        self.assertIn("normalize_casing", actions)
        self.assertIn("clean_sentinels", actions)
        self.assertIn("deduplicate_keep_first", actions)
        self.assertIn("quarantine_future_dates", actions)
        card_ids = " ".join(c.card_id for c in session.review_cards)
        self.assertTrue("agg_invariant_" in card_ids or "math_discrepancy_" in card_ids)

        # 3. Free-text 'Notes' & sentinel labels excluded from automated driver modeling & pacing dates <= 2026
        for f in session.investigation.get("findings", []):
            self.assertNotIn("Notes", str(f.get("title", "")))
            self.assertNotIn("Duplicate entry re-submitted", str(f.get("plain_summary", "")))
            self.assertNotIn("'None'", str(f.get("plain_summary", "")))
        pacing = session.investigation.get("trend_pacing") or {}
        if pacing.get("date_max"):
            self.assertLessEqual(str(pacing["date_max"])[:4], "2026")

        # 4. Headless charts render trajectory forecast & strip future dates cleanly
        dash = VisualGrammarEngine.build_dashboard_spec(session)
        chart_snaps = render_headless_charts_from_specs(dash.charts, limit=4)
        self.assertGreaterEqual(len(chart_snaps), 1)
        self.assertGreater(len(chart_snaps[0]["png_bytes"]), 1000)

        # 5. Unreconciled PDF MUST NOT claim Verified Brief or leak 'Evaluated 50/50 (100%)'
        import base64

        pdf_bytes = ReportGenerator.to_pdf_bytes(session.report, chart_images=chart_snaps)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        stream_chunks: list[str] = []
        for match in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.DOTALL):
            raw = match.group(1).strip()
            for candidate in (
                lambda r: zlib.decompress(base64.a85decode(r if r.startswith(b"<~") else b"<~" + r, adobe=True)),
                lambda r: zlib.decompress(r),
                lambda r: r,
            ):
                try:
                    stream_chunks.append(candidate(raw).decode("latin-1", errors="ignore"))
                    break
                except Exception:
                    continue
        decoded_pdf_text = "\n".join(stream_chunks)
        self.assertIn("DRAFT", decoded_pdf_text)
        self.assertNotIn("Verified Brief", decoded_pdf_text)
        self.assertNotIn("Evaluated 50/50", decoded_pdf_text)
        self.assertNotIn("$val=", decoded_pdf_text)

        # 6. Apply dirty-data HITL repairs and confirm variants collapse cleanly
        for action_target in (
            "normalize_booleans",
            "normalize_casing",
            "clean_sentinels",
            "deduplicate_keep_first",
            "quarantine_future_dates",
        ):
            card = next(c for c in session.review_cards if c.repair_action == action_target)
            session.apply_review_resolution(card.card_id, action_target)
        Orchestrator.recompute_session(session)

        repaired = session.working_tables["messy_sales_manufacturing_data"]
        self.assertEqual(int(repaired["Order_ID"].duplicated().sum()), 0)
        self.assertNotIn("2029", " ".join(repaired["Order_Date"].dropna().astype(str).tolist()))
        ret_vals = set(repaired["Return_Flag"].dropna().astype(str).tolist())
        self.assertTrue(ret_vals.issubset({"Yes", "No"}))

    def test_auto_clean_safe_formatting_and_batch_undo(self):
        """Auto-cleaning safe formatting mutates only casing/booleans/sentinels and reverts cleanly in one Undo."""
        rows = [
            ["Order_ID", "Order_Date", "Category", "Return_Flag", "Revenue"],
            ["O1", "2025-01-01", "Parts", "No", 100.0],
            ["O1", "2025-01-02", "parts", "no", 200.0],
            ["O2", "2025-01-03", "Parts", "n", 150.0],
            ["O3", "2025-01-04", "--", "Yes", 120.0],
            ["O4", "2025-01-05", "Electronics", "True", 180.0],
            ["O5", "2025-01-06", "Electronics", "False", 190.0],
        ]
        session = Orchestrator.ingest_and_analyze({"tbl": rows})
        applied = session.apply_safe_formatting_repairs()
        self.assertGreaterEqual(len(applied), 2)
        cleaned = session.working_tables["tbl"]
        # High-stakes duplicate Order_ID O1 MUST remain untouched (still 6 rows)
        self.assertEqual(len(cleaned), 6)
        self.assertTrue(set(cleaned["Return_Flag"].dropna().astype(str)).issubset({"Yes", "No"}))
        self.assertIn("apply_safe_formatting_batch", [e.get("action") for e in session.execution_ledger.to_list()])

        # Atomic Undo reverts the whole batch cleanly
        self.assertTrue(session.undo_last_repair())
        reverted = session.working_tables["tbl"]
        self.assertIn("no", set(reverted["Return_Flag"].dropna().astype(str)))

    def test_universal_data_sanity_checks_and_repair_all(self):
        """
        Adversarial 10-trap sanity benchmark: verifies detection of temporal inversions,
        negative quantities, >100% discounts, >25x decimal-shift price typos, future dates,
        duplicates, boolean/casing/sentinel dirt, AND 1-click Repair All + atomic Undo.
        """
        rows = [
            ["Order_ID", "Order_Date", "Ship_Date", "Category", "Return_Flag", "Quantity", "Unit_Price", "Discount_Pct", "Total_Revenue"],
            ["O1", "2025-01-05", "2025-01-08", "Parts", "No", 10, 100.0, 5.0, 1000.0],
            ["O1", "2025-01-05", "2025-01-08", "Parts", "no", 10, 100.0, 5.0, 1000.0],
            ["O2", "2025-01-10", "2025-01-03", "parts", "n", 8, 100.0, 5.0, 800.0],       # Ship_Date < Order_Date
            ["O3", "2025-01-12", "2025-01-15", "Parts", "N", -15, 100.0, 5.0, 1500.0],     # Negative quantity
            ["O4", "2025-01-14", "2025-01-17", "Electronics", "False", 12, 100.0, 140.0, 1200.0],  # Discount > 100
            ["O5", "2025-01-18", "2025-01-20", "Electronics", "Yes", 6, 125000.0, 10.0, 600.0],    # 1250x price outlier
            ["O6", "2025-01-22", "2025-01-24", "--", "True", 5, 100.0, 5.0, 500.0],                # Sentinel null
            ["O7", "2025-01-25", "2025-01-28", "Parts", "No", 7, 102.0, 5.0, 714.0],
            ["O8", "2025-02-01", "2025-02-04", "Parts", "No", 9, 98.0, 5.0, 882.0],
            ["O9", "2025-02-05", "2025-02-08", "Electronics", "No", 11, 101.0, 5.0, 1111.0],
            ["O10", "2025-02-10", "2025-02-12", "Parts", "No", 14, 99.0, 5.0, 1386.0],
            ["O11", "2025-02-15", "2025-02-18", "Parts", "No", 16, 100.0, 5.0, 1600.0],
            ["O12", "2025-02-20", "2025-02-23", "Parts", "No", 13, 100.0, 5.0, 1300.0],
            ["O13", "2025-02-25", "2025-02-28", "Parts", "No", None, 100.0, 5.0, 900.0],           # Incomplete metric
            ["O14", "2029-12-31", "2030-01-04", "Parts", "No", 4, 100.0, 5.0, 400.0],              # Future date
        ]
        session = Orchestrator.ingest_and_analyze({"ops_dirty": rows})
        actions = {c.repair_action for c in session.review_cards}
        card_ids = " ".join(c.card_id for c in session.review_cards)

        self.assertLess(session.confidence_score, 0.85)
        self.assertIn("temporal_logic_", card_ids)
        self.assertIn("range_violation_", card_ids)
        self.assertIn("scale_shift_outlier_", card_ids)
        self.assertIn("normalize_booleans", actions)
        self.assertIn("normalize_casing", actions)
        self.assertIn("clean_sentinels", actions)
        self.assertIn("deduplicate_keep_first", actions)
        self.assertIn("quarantine_future_dates", actions)

        # Single-click Repair All fixes all open traps cleanly
        repaired_titles = session.apply_all_repairs(policy="all_recommended")
        self.assertGreaterEqual(len(repaired_titles), 6)
        unresolved = [c for c in session.review_cards if c.card_id not in session.resolved_reviews]
        self.assertEqual(len(unresolved), 0)
        self.assertGreaterEqual(session.confidence_score, 0.90)
        self.assertTrue(session.is_autonomous())

        clean_df = session.working_tables["ops_dirty"]
        self.assertEqual(int(clean_df["Order_ID"].duplicated().sum()), 0)
        self.assertTrue((pd.to_numeric(clean_df["Quantity"], errors="coerce").dropna() >= 0).all())
        self.assertTrue((pd.to_numeric(clean_df["Discount_Pct"], errors="coerce").dropna() <= 100).all())
        self.assertLess(float(pd.to_numeric(clean_df["Unit_Price"], errors="coerce").max()), 500.0)
        self.assertNotIn("2029", " ".join(clean_df["Order_Date"].dropna().astype(str).tolist()))

        # Atomic Undo reverts the entire Repair All batch back to raw dirty table
        self.assertTrue(session.undo_last_repair())
        reverted_df = session.working_tables["ops_dirty"]
        self.assertGreater(float(pd.to_numeric(reverted_df["Unit_Price"], errors="coerce").max()), 10000.0)


if __name__ == "__main__":
    unittest.main()
