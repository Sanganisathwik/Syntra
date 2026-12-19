"""
End-to-End Integration Tests on Dirty Multi-Tab Spreadsheet and Pasted Orders Dataset.
"""

import unittest
from ingestion.sheet_loader import SheetLoader
from core.orchestrator import Orchestrator
from core.visual_grammar import VisualGrammarEngine


class TestEndToEndPipeline(unittest.TestCase):
    def test_full_saas_multi_tab_workflow(self):
        filepath = "demo_data/saas_growth_dirty.xlsx"
        with open(filepath, "rb") as f:
            raw_bytes = f.read()

        raw_tabs = SheetLoader.load_from_excel_bytes(raw_bytes)
        self.assertEqual(len(raw_tabs), 3)

        # Run Zero-Prompt Orchestrator
        session = Orchestrator.ingest_and_analyze(raw_tabs)

        # 1. Assert Tables Extracted & Safe Auto-Join Enriched Deals_Pipeline
        self.assertIn("Deals_Pipeline", session.tables)
        self.assertIn("Account_Master", session.tables)
        self.assertIn("Marketing_Spend", session.tables)

        deals_df = session.tables["Deals_Pipeline"]
        self.assertEqual(len(deals_df), 120)
        self.assertIn("deal_amount", deals_df.columns)
        self.assertIn("tier", deals_df.columns)  # Auto-joined from Account_Master
        self.assertIn("country", deals_df.columns)
        self.assertEqual(deals_df["deal_amount"].sum(), session.raw_tables["Deals_Pipeline"]["deal_amount"].sum())

        # 2. Assert Domain
        self.assertEqual(session.domain, "B2B_SAAS")
        self.assertGreaterEqual(session.domain_confidence, 0.70)

        # 3. Assert KPIs & Statistical Drivers
        kpi_names = [k.name for k in session.kpis]
        self.assertIn("deal_amount", kpi_names)
        self.assertIn("ad_spend", kpi_names)
        self.assertIn("derived_cac", kpi_names)
        self.assertTrue(bool(session.kitagawa_drivers))
        self.assertIn("top_drivers", session.kitagawa_drivers)

        # 4. Assert Scorecards & Visuals
        scorecards = VisualGrammarEngine.build_scorecards(session.tables, session.kpis, session.profiles)
        self.assertTrue(len(scorecards) > 0)

        north_star = next(k for k in session.kpis if k.role == "NORTH_STAR")
        fig_traj = VisualGrammarEngine.build_primary_trajectory_chart(session.tables, north_star, session.profiles)
        self.assertIsNotNone(fig_traj)

        fig_pareto = VisualGrammarEngine.build_pareto_breakdown(session.tables, north_star, session.profiles)
        self.assertIsNotNone(fig_pareto)

    def test_hitl_resolution_mutates_working_tables_and_updates_revenue(self):
        with open("demo_data/user_pasted_orders.csv", "rb") as f:
            raw_tabs = SheetLoader.load_from_csv_bytes(f.read(), filename="Orders.csv")

        session = Orchestrator.ingest_and_analyze(raw_tabs)
        initial_rev = float(session.tables["Orders"]["Gross_Revenue_USD"].sum())
        self.assertAlmostEqual(initial_rev, 690197.0, places=2)  # 690,177 + 20

        # Ensure ORD-1028 triggered both math_discrepancy and incomplete_rows cards
        math_card = next((c for c in session.review_cards if c.card_id == "math_discrepancy_Orders"), None)
        incomplete_card = next((c for c in session.review_cards if c.card_id == "incomplete_rows_Orders"), None)
        self.assertIsNotNone(math_card)
        self.assertIsNotNone(incomplete_card)

        # Apply recompute_formula -> ORD-1028 revenue becomes 10 * 2200 * 0.95 = 20,900
        session.apply_review_resolution(math_card.card_id, "recompute_formula")
        recomputed_rev = float(session.tables["Orders"]["Gross_Revenue_USD"].sum())
        self.assertAlmostEqual(recomputed_rev, 711077.0, places=2)
        # Raw table remains immutable
        self.assertAlmostEqual(float(session.raw_tables["Orders"]["Gross_Revenue_USD"].sum()), 690197.0, places=2)

        # Apply drop_rows on incomplete_rows -> removes ORD-1028, leaving 690,177.00
        session.apply_review_resolution(incomplete_card.card_id, "drop_rows")
        dropped_rev = float(session.tables["Orders"]["Gross_Revenue_USD"].sum())
        self.assertAlmostEqual(dropped_rev, 690177.0, places=2)
        self.assertEqual(len(session.tables["Orders"]), 27)
        self.assertGreaterEqual(session.confidence_score, 0.85)


if __name__ == "__main__":
    unittest.main()
