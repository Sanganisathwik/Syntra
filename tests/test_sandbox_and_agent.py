"""
Tests for Step 10: Hardened CodeSandbox (AST + multiprocessing timeout) & Self-Healing AnalystAgent.
"""

import json
import time
import unittest
import pandas as pd
from core.code_sandbox import CodeSandbox
from core.analyst_agent import AnalystAgent
from core.orchestrator import Orchestrator
from ingestion.sheet_loader import SheetLoader


class TestSandboxAndAnalystAgent(unittest.TestCase):
    def test_ast_blocks_dunder_reflection_and_forbidden_calls(self):
        unsafe_snippets = [
            "x = getattr(pd, 'read_csv')",
            "x = __builtins__",
            "x = ().__class__.__bases__",
            "import os\nos.system('echo hi')",
            "open('secret.txt', 'r')",
            "eval('1+1')",
            "vars(pd)",
            "dir(pd)",
            "pd.read_csv('/etc/passwd')",
            "df_t.to_csv('leak.csv')",
        ]
        for snippet in unsafe_snippets:
            safe, msg = CodeSandbox.verify_ast_safety(snippet)
            self.assertFalse(safe, f"Snippet unexpectedly passed AST safety: {snippet}")
            self.assertIsNotNone(msg)

    def test_duckdb_external_access_disabled_in_sandbox(self):
        df = pd.DataFrame({"a": [1, 2, 3]})
        res = CodeSandbox.execute_analysis(
            "result = run_readonly_sql(\"SELECT * FROM read_csv_auto('demo_data/user_pasted_orders.csv')\")",
            {"t": df},
            allow_duckdb=True,
        )
        self.assertFalse(res["success"])
        self.assertIn("Prohibited", res["error"])

    def test_multiprocessing_timeout_terminates_infinite_loop(self):
        df = pd.DataFrame({"a": [1, 2, 3]})
        t0 = time.perf_counter()
        res = CodeSandbox.execute_analysis("while True:\n    pass\n", {"t": df}, timeout_seconds=1)
        elapsed = time.perf_counter() - t0
        self.assertFalse(res["success"])
        self.assertIn("Timeout", res["error"])
        self.assertLess(elapsed, 4.0)

    def test_analyst_agent_schema_only_and_self_healing_retry(self):
        with open("demo_data/user_pasted_orders.csv", "rb") as f:
            raw_tabs = SheetLoader.load_from_csv_bytes(f.read(), filename="Orders.csv")
        session = Orchestrator.ingest_and_analyze(raw_tabs)

        schema_ctx = AnalystAgent.build_schema_context(session)
        serialized = json.dumps(schema_ctx)
        # Never leak raw row IDs like ORD-1001 or ORD-1002 into LLM schema payload
        self.assertNotIn("ORD-1001", serialized)
        self.assertNotIn("ORD-1002", serialized)
        self.assertIn("ADDITIVE_METRIC", serialized)

        attempts = {"count": 0}

        def flaky_llm(sys_prompt: str, user_prompt: str) -> str:
            self.assertIn("ROLE", sys_prompt)
            attempts["count"] += 1
            if attempts["count"] == 1:
                return json.dumps({
                    "duckdb_sql": 'SELECT nonexistent_col FROM "Orders"',
                    "narrative": "",
                    "chart": None,
                })
            # Second call receives the SQL error traceback and self-heals
            self.assertIn("Previous Error/Traceback", user_prompt)
            return json.dumps({
                "duckdb_sql": 'SELECT "Region", ROUND(SUM("Gross_Revenue_USD"), 2) AS total_rev FROM "Orders" GROUP BY "Region" ORDER BY total_rev DESC',
                "narrative": "**Bottom line:** North America leads regional revenue.",
                "chart": None,
            })

        res = AnalystAgent.ask(session, "What is revenue by region?", llm_callable=flaky_llm)
        self.assertEqual(res["retries_used"], 1)
        self.assertEqual(res["rows"][0]["Region"], "North America")
        self.assertIn("North America", res["narrative"])

        # Verify Loader Two (Power BI + Tableau Instructor) role works seamlessly
        res_l2 = AnalystAgent.ask(session, "What is revenue by region?", role_id="loader_two")
        self.assertEqual(res_l2["role"], "loader_two")
        self.assertIn("Power BI", res_l2["narrative"])
        self.assertIn("Tableau", res_l2["narrative"])


if __name__ == "__main__":
    unittest.main()
