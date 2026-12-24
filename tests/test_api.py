"""
Tests for Step 8: FastAPI Progressive SSE Streaming, HITL Override, and DuckDB Slice API.
"""

import json
import unittest
from fastapi.testclient import TestClient
from sse_starlette.sse import AppStatus
from api.main import app


class TestFastAPIService(unittest.TestCase):
    def setUp(self):
        AppStatus.should_exit_event = None
        self.client = TestClient(app)

    def _parse_sse_events(self, raw_text: str):
        events = []
        curr_event = None
        curr_data = []
        for line in raw_text.splitlines():
            if line.startswith("event:"):
                curr_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                curr_data.append(line.split(":", 1)[1].strip())
            elif line.strip() == "" and curr_event:
                events.append((curr_event, json.loads("".join(curr_data))))
                curr_event = None
                curr_data = []
        if curr_event and curr_data:
            events.append((curr_event, json.loads("".join(curr_data))))
        return events

    def test_sse_stream_resolve_and_slice(self):
        # 1. Stream analysis of pasted orders sample
        resp = self.client.post("/api/v1/analyze/stream", data={"sample": "pasted_orders"})
        self.assertEqual(resp.status_code, 200)

        events = self._parse_sse_events(resp.text)
        event_names = [e[0] for e in events]
        self.assertEqual(
            event_names,
            ["stage_ingestion", "stage_schema", "stage_kpis", "stage_complete"],
        )

        complete_spec = events[-1][1]
        session_id = complete_spec["session_id"]
        self.assertGreater(len(complete_spec["hero_kpis"]), 0)
        self.assertEqual(complete_spec["hero_kpis"][0]["value_raw"], 690197.0)

        # 2. Apply HITL repair via PATCH /resolve
        resolve_resp = self.client.patch(
            f"/api/v1/session/{session_id}/resolve",
            json={"card_id": "math_discrepancy_Orders", "choice_id": "recompute_formula"},
        )
        self.assertEqual(resolve_resp.status_code, 200)
        updated_spec = resolve_resp.json()
        self.assertEqual(updated_spec["hero_kpis"][0]["value_raw"], 711077.0)

        # 3. Slice via POST /slice (North America only)
        slice_resp = self.client.post(
            f"/api/v1/session/{session_id}/slice",
            json={"filters": {"Region": ["North America"]}},
        )
        self.assertEqual(slice_resp.status_code, 200)
        sliced_spec = slice_resp.json()
        self.assertEqual(sliced_spec["hero_kpis"][0]["value_raw"], 321630.0)

        # 4. Ask Loader One & Loader Two via POST /ask and list /roles
        roles_resp = self.client.get("/api/v1/roles")
        self.assertEqual(roles_resp.status_code, 200)
        role_ids = [r["id"] for r in roles_resp.json()]
        self.assertEqual(role_ids, ["executive_advisor", "loader_one", "loader_two"])

        ask_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={"question": "What is revenue by region?", "role": "loader_two"},
        )
        self.assertEqual(ask_resp.status_code, 200)
        ask_data = ask_resp.json()
        self.assertGreater(len(ask_data["rows"]), 0)
        self.assertEqual(ask_data["rows"][0]["Region"], "North America")
        self.assertIn("Power BI", ask_data["narrative"])

        # 5. Paginated DuckDB rows endpoint (/rows?offset=0&limit=10)
        rows_resp = self.client.get(f"/api/v1/session/{session_id}/rows?offset=5&limit=10")
        self.assertEqual(rows_resp.status_code, 200)
        rows_data = rows_resp.json()
        self.assertEqual(rows_data["offset"], 5)
        self.assertEqual(rows_data["limit"], 10)
        self.assertEqual(len(rows_data["rows"]), 10)
        self.assertGreaterEqual(rows_data["total_rows"], 27)

        # 6. Learned schema contracts registry + Phase 4 schema-only privacy endpoint
        contracts_resp = self.client.get("/api/v1/contracts")
        self.assertEqual(contracts_resp.status_code, 200)
        self.assertGreater(len(contracts_resp.json()["contracts"]), 0)

        schema_only_resp = self.client.post(
            "/api/v1/analyze/schema-only",
            json={
                "tables": {
                    "Retail_Sales": [
                        {"name": "Invoice ID", "role": "PRIMARY_KEY", "dtype": "string", "uniqueness_ratio": 1.0, "null_ratio": 0.0, "allowed_aggregations": ["COUNT_DISTINCT"]},
                        {"name": "Total", "role": "ADDITIVE_METRIC", "dtype": "float64", "uniqueness_ratio": 0.9, "null_ratio": 0.0, "allowed_aggregations": ["SUM"]},
                        {"name": "Product line", "role": "DIMENSION", "dtype": "category", "uniqueness_ratio": 0.05, "null_ratio": 0.0, "allowed_aggregations": ["COUNT"]},
                    ]
                }
            },
        )
        self.assertEqual(schema_only_resp.status_code, 200)
        so_data = schema_only_resp.json()
        self.assertEqual(so_data["raw_rows_transmitted"], 0)
        self.assertEqual(so_data["kpis"][0]["name"], "Total")

    def test_syntra_release1_endpoints(self):
        # 1. Stream with objective & autonomy_mode
        resp = self.client.post(
            "/api/v1/analyze/stream",
            data={
                "sample": "pasted_orders",
                "objective": "Identify why gross revenue changed and inspect data quality",
                "autonomy_mode": "SUPERVISED",
            },
        )
        self.assertEqual(resp.status_code, 200)
        events = self._parse_sse_events(resp.text)
        spec = events[-1][1]
        session_id = spec["session_id"]

        self.assertIn("plan", spec)
        self.assertIn("eda_summary", spec)
        self.assertIn("investigation", spec)
        self.assertIn("report", spec)
        self.assertGreater(len(spec.get("ledger", [])), 0)

        # 2. Preview repair impact
        preview_resp = self.client.post(
            f"/api/v1/session/{session_id}/preview-repair",
            json={"card_id": "math_discrepancy_Orders", "choice_id": "recompute_formula"},
        )
        self.assertEqual(preview_resp.status_code, 200)
        preview = preview_resp.json()
        self.assertIn("rows_before", preview)
        self.assertIn("rows_after", preview)

        # 3. Resolve then Undo repair (and check reactive HITL diff banner payload)
        resolve_resp = self.client.patch(
            f"/api/v1/session/{session_id}/resolve",
            json={"card_id": "math_discrepancy_Orders", "choice_id": "recompute_formula"},
        )
        self.assertEqual(resolve_resp.status_code, 200)
        resolve_spec = resolve_resp.json()
        self.assertEqual(resolve_spec["hero_kpis"][0]["value_raw"], 711077.0)
        applied_diff = resolve_spec.get("last_repair_diff")
        self.assertIsNotNone(applied_diff)
        self.assertEqual(applied_diff["action_type"], "applied")
        self.assertGreater(applied_diff["confidence_delta_pct"], 0)
        rev_diff = next(d for d in applied_diff["kpi_diffs"] if d["name"] == "Gross Revenue USD")
        self.assertEqual(rev_diff["before"], 690197.0)
        self.assertEqual(rev_diff["after"], 711077.0)
        self.assertEqual(rev_diff["delta"], 20880.0)

        undo_resp = self.client.post(f"/api/v1/session/{session_id}/undo")
        self.assertEqual(undo_resp.status_code, 200)
        undo_spec = undo_resp.json()
        self.assertEqual(undo_spec["hero_kpis"][0]["value_raw"], 690197.0)
        reverted_diff = undo_spec.get("last_repair_diff")
        self.assertIsNotNone(reverted_diff)
        self.assertEqual(reverted_diff["action_type"], "reverted")
        rev_back = next(d for d in reverted_diff["kpi_diffs"] if d["name"] == "Gross Revenue USD")
        self.assertEqual(rev_back["before"], 711077.0)
        self.assertEqual(rev_back["after"], 690197.0)

        # 4. Execution ledger & Report exports (markdown & xlsx)
        ledger_resp = self.client.get(f"/api/v1/session/{session_id}/ledger")
        self.assertEqual(ledger_resp.status_code, 200)
        self.assertGreater(len(ledger_resp.json().get("ledger", [])), 0)

        md_resp = self.client.get(f"/api/v1/session/{session_id}/report?format=markdown")
        self.assertEqual(md_resp.status_code, 200)
        self.assertIn("Executive Analytical Report", md_resp.text)

        xlsx_resp = self.client.get(f"/api/v1/session/{session_id}/report?format=xlsx")
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            xlsx_resp.headers.get("content-type", ""),
        )
        self.assertGreater(len(xlsx_resp.content), 1000)

        # 5. Conversational Executive Advisor persona inside the report
        trust_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "Can I trust these numbers right now?",
                "role": "executive_advisor",
                "history": [],
            },
        )
        self.assertEqual(trust_resp.status_code, 200)
        trust_data = trust_resp.json()
        self.assertIn("confidence", trust_data["narrative"].lower())
        self.assertGreater(len(trust_data.get("suggested_followups", [])), 0)

        adv_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "What is the wisest decision I should make first?",
                "role": "executive_advisor",
                "history": [{"question": "Can I trust these numbers right now?", "duckdb_sql": trust_data["duckdb_sql"]}],
            },
        )
        self.assertEqual(adv_resp.status_code, 200)
        adv_data = adv_resp.json()
        self.assertIn("priority", adv_data["narrative"].lower())
        self.assertIn("turn_id", adv_data)
        self.assertIn(adv_data.get("confidence_state"), ("Verified", "Qualified"))
        self.assertIn("evidence", adv_data)

        # 6. Sprint A: Filter-scoped /ask, Insufficient abstention, Conversation Store & Feedback
        filtered_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "What is gross revenue by region?",
                "role": "executive_advisor",
                "active_filters": {"Region": ["North America"]},
            },
        )
        self.assertEqual(filtered_resp.status_code, 200)
        filtered_data = filtered_resp.json()
        self.assertEqual(len(filtered_data["rows"]), 1)
        self.assertEqual(filtered_data["rows"][0]["Region"], "North America")
        self.assertEqual(filtered_data["evidence"]["filters"], {"Region": ["North America"]})
        self.assertIn("Orders", filtered_data["evidence"].get("cited_tables", []))
        self.assertGreater(len(filtered_data["evidence"].get("cited_rows_preview", [])), 0)

        insuff_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "Why are customers churning and cancelling subscriptions?",
                "role": "executive_advisor",
            },
        )
        self.assertEqual(insuff_resp.status_code, 200)
        insuff_data = insuff_resp.json()
        self.assertEqual(insuff_data["confidence_state"], "Insufficient")

        conv_resp = self.client.get(f"/api/v1/session/{session_id}/conversation")
        self.assertEqual(conv_resp.status_code, 200)
        turns = conv_resp.json().get("turns", [])
        self.assertGreaterEqual(len(turns), 4)

        fb_resp = self.client.post(
            f"/api/v1/session/{session_id}/feedback",
            json={"turn_id": filtered_data["turn_id"], "rating": "up"},
        )
        self.assertEqual(fb_resp.status_code, 200)
        self.assertEqual(fb_resp.json()["rating"], "up")

        # 7. Trend pacing, weakest market, and highest sold product intelligence
        self.assertIsNotNone(spec["report"].get("trend_pacing"))
        self.assertGreater(spec["report"]["trend_pacing"]["daily_avg_rate"], 0)
        self.assertIsNotNone(spec["report"].get("segment_extremes"))

        pace_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "If I go with the same flow how many days will it take to generate 10 million?",
                "role": "executive_advisor",
            },
        )
        self.assertEqual(pace_resp.status_code, 200)
        pace_data = pace_resp.json()
        self.assertIn("daily_flow", pace_data["rows"][0])
        self.assertIn("days", pace_data["narrative"].lower())

        weak_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "Which is my weakest market?",
                "role": "executive_advisor",
            },
        )
        self.assertEqual(weak_resp.status_code, 200)
        weak_data = weak_resp.json()
        self.assertGreaterEqual(len(weak_data["rows"]), 2)
        first_rev = weak_data["rows"][0].get("total_Gross_Revenue_USD", 0)
        last_rev = weak_data["rows"][-1].get("total_Gross_Revenue_USD", 0)
        self.assertLessEqual(first_rev, last_rev)

        prod_resp = self.client.post(
            f"/api/v1/session/{session_id}/ask",
            json={
                "question": "What is my highest sold product?",
                "role": "executive_advisor",
            },
        )
        self.assertEqual(prod_resp.status_code, 200)
        prod_data = prod_resp.json()
        self.assertIn("total_Units_Sold", prod_data["rows"][0])

        # 8. Release 1: Ingestion preview, schema/KPI override, math provenance, & filtered report export
        preview_resp = self.client.post(
            "/api/v1/ingest/preview",
            data={"sample": "pasted_orders"},
        )
        self.assertEqual(preview_resp.status_code, 200)
        preview_data = preview_resp.json()
        self.assertGreaterEqual(len(preview_data["tables"]), 1)
        self.assertIn("columns", preview_data["tables"][0])

        override_resp = self.client.post(
            f"/api/v1/session/{session_id}/override-schema",
            json={
                "table_name": "Orders",
                "column_name": "Discount_Pct",
                "role": "INTENSIVE_METRIC",
                "aggregation": "MEAN",
                "custom_kpi": {
                    "name": "custom_net_margin",
                    "display_name": "Net Margin Custom",
                    "table_name": "Orders",
                    "formula_expr": "SUM(Net_Profit_USD) / SUM(Gross_Revenue_USD)",
                    "source_columns": ["Net_Profit_USD", "Gross_Revenue_USD"],
                    "format_type": "PERCENTAGE",
                },
            },
        )
        self.assertEqual(override_resp.status_code, 200)
        override_spec = override_resp.json()
        self.assertTrue(any(k["kpi_name"] == "custom_net_margin" for k in override_spec["hero_kpis"]))
        self.assertIsNotNone(override_spec["hero_kpis"][0].get("math_provenance"))

        filtered_md_resp = self.client.get(
            f"/api/v1/session/{session_id}/report",
            params={"format": "markdown", "filters_json": json.dumps({"Region": ["North America"]})},
        )
        self.assertEqual(filtered_md_resp.status_code, 200)
        self.assertIn("Active Filters & Scope", filtered_md_resp.text)
        self.assertIn("North America", filtered_md_resp.text)

        # 9. Supervised Gemini analytics stage endpoint (/ai-proposals/refresh & /ai-proposals)
        import os
        from unittest.mock import patch

        mock_gemini_payload = {
            "brand_title": "Global Order Margin Command",
            "brand_tagline": "Verified Unit Economics Across Sales Channels",
            "kpi_proposals": [
                {
                    "display_name": "Profit per Unit USD",
                    "table_name": "Orders",
                    "source_columns": ["Net_Profit_USD", "Units_Sold"],
                    "operator": "/",
                    "format_type": "CURRENCY",
                    "rationale": "Measures net profit contribution per physical unit sold.",
                }
            ],
            "chart_title_proposals": {},
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyDummyKeyForTest"}):
            with patch("core.analyst_agent.AnalystAgent._call_gemini", return_value=mock_gemini_payload):
                refresh_resp = self.client.post(f"/api/v1/session/{session_id}/ai-proposals/refresh")
                self.assertEqual(refresh_resp.status_code, 200)
                refresh_data = refresh_resp.json()
                proposals = refresh_data.get("ai_proposals", {}).get("kpi_proposals", [])
                self.assertEqual(len(proposals), 1)
                prop_id = proposals[0]["proposal_id"]

                approve_resp = self.client.post(
                    f"/api/v1/session/{session_id}/ai-proposals",
                    json={"proposal_type": "kpi", "proposal_id": prop_id, "approve": True},
                )
                self.assertEqual(approve_resp.status_code, 200)
                approved_spec = approve_resp.json()
                self.assertTrue(
                    any(k["display_name"] == "Profit per Unit USD" for k in approved_spec["hero_kpis"])
                )

        # 10. Readiness probe, Trap Audit sample preview, & Excel _SYNTRA_Audit_Log + formula escaping
        import io
        import openpyxl
        from core.report_generator import _sanitize_spreadsheet_cell

        ready_resp = self.client.get("/api/v1/ready")
        self.assertEqual(ready_resp.status_code, 200)
        self.assertTrue(ready_resp.json().get("duckdb"))

        trap_preview = self.client.post("/api/v1/ingest/preview", data={"sample": "trap_demo"})
        self.assertEqual(trap_preview.status_code, 200)
        trap_data = trap_preview.json()
        self.assertIn("Summary_Formulas", trap_data["tabs"])
        self.assertTrue(any("lack cached values" in w.lower() for w in trap_data.get("warnings", [])))

        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        self.assertIn("_SYNTRA_Audit_Log", wb.sheetnames)
        self.assertEqual(_sanitize_spreadsheet_cell("=CMD()"), "'=CMD()")
        self.assertEqual(_sanitize_spreadsheet_cell(-1250.0), -1250.0)

        # 11. Supervised Gemini Semantic Cleaning over HTTP (/ai-proposals/refresh -> /preview-resolve -> /resolve)
        mock_cleaning_payload = {
            "alias_merges": [
                {
                    "table_name": "Orders",
                    "column": "Region",
                    "canonical_value": "Asia Pacific",
                    "variants": ["APAC"],
                    "rationale": "Standardize APAC abbreviation to Asia Pacific.",
                }
            ],
            "sanity_rules": [
                {
                    "table_name": "Orders",
                    "rule_name": "High Discount Outlier Check",
                    "where_sql": "Discount_Pct >= 0.20",
                    "description": "Flags heavy discounting >= 20% for executive review.",
                }
            ],
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyDummyKeyForTest"}):
            with patch(
                "core.analyst_agent.AnalystAgent._call_gemini",
                side_effect=[mock_gemini_payload, mock_cleaning_payload],
            ):
                clean_refresh = self.client.post(f"/api/v1/session/{session_id}/ai-proposals/refresh")
                self.assertEqual(clean_refresh.status_code, 200)
                clean_spec = clean_refresh.json()
                hitl_cards = clean_spec.get("hitl_cards", [])
                alias_cards = [c for c in hitl_cards if c.get("card_id") == "ai_clean_alias_Orders_Region"]
                self.assertEqual(len(alias_cards), 1)
                sanity_cards = [c for c in hitl_cards if c.get("card_id", "").startswith("ai_clean_sanity_Orders")]
                self.assertEqual(len(sanity_cards), 1)

                # Preview and apply the AI-suggested category alias merge over HTTP
                prev_alias = self.client.post(
                    f"/api/v1/session/{session_id}/preview-repair",
                    json={"card_id": "ai_clean_alias_Orders_Region", "choice_id": "merge_aliases"},
                )
                self.assertEqual(prev_alias.status_code, 200)
                apply_alias = self.client.patch(
                    f"/api/v1/session/{session_id}/resolve",
                    json={"card_id": "ai_clean_alias_Orders_Region", "choice_id": "merge_aliases"},
                )
                self.assertEqual(apply_alias.status_code, 200)
                resolved_spec = apply_alias.json()
                self.assertIn("Asia Pacific", resolved_spec.get("dimension_values", {}).get("Region", []))
                self.assertNotIn("APAC", resolved_spec.get("dimension_values", {}).get("Region", []))

    def test_p0_p1_p2_verified_accounts_receipts_persistence_share_pdf_schedule_dbt(self):
        """
        Verifies P0 (benchmark score, universal receipts, durable off-/tmp survival,
        accounts, cross-tenant isolation, hard deletion, locked CORS), P1 (PDF export,
        revocable read-only share links hiding raw rows, Email/Slack scheduled briefs),
        and P2 (dbt/semantic YAML export & gated DB connectors).
        """
        import os
        from unittest.mock import patch
        import yaml
        from api.main import SESSIONS, STORE

        # P0.1: Benchmark score endpoint
        bench_resp = self.client.get("/api/v1/benchmark")
        self.assertEqual(bench_resp.status_code, 200)
        bench = bench_resp.json()
        self.assertEqual(bench["total_cases"], 50)
        self.assertEqual(bench["passed_cases"], 50)
        self.assertEqual(bench["accuracy_pct"], 100.0)
        self.assertEqual(bench["unsafe_sql_count"], 0)
        self.assertEqual(bench["wrong_verified_count"], 0)

        # Locked CORS check: allow localhost:3001 explicitly, reject evil origin
        cors_ok = self.client.options(
            "/api/v1/benchmark",
            headers={"Origin": "http://localhost:3001", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(cors_ok.headers.get("access-control-allow-origin"), "http://localhost:3001")
        cors_bad = self.client.options(
            "/api/v1/benchmark",
            headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
        )
        self.assertNotEqual(cors_bad.headers.get("access-control-allow-origin"), "*")
        self.assertIsNone(cors_bad.headers.get("access-control-allow-origin"))

        # P0.3: Register User A on isolated TestClient
        from fastapi.testclient import TestClient
        from api.main import app

        client_a = TestClient(app)
        client_b = TestClient(app)

        import uuid as _uuid
        uid = _uuid.uuid4().hex[:8]
        reg_a = client_a.post(
            "/api/v1/auth/register",
            json={"email": f"owner_a_{uid}@verified.local", "password": "StrongPassword123", "display_name": "Owner A"},
        )
        self.assertEqual(reg_a.status_code, 200)
        reg_b = client_b.post(
            "/api/v1/auth/register",
            json={"email": f"other_b_{uid}@verified.local", "password": "StrongPassword123", "display_name": "Other B"},
        )
        self.assertEqual(reg_b.status_code, 200)

        # Run analysis as User A
        stream_a = client_a.post("/api/v1/analyze/stream", data={"sample": "pasted_orders"})
        self.assertEqual(stream_a.status_code, 200)
        spec_a = None
        for block in stream_a.text.split("\n\n"):
            if "event: stage_complete" in block:
                for line in block.splitlines():
                    if line.startswith("data:"):
                        spec_a = json.loads(line[5:].strip())
        self.assertIsNotNone(spec_a)
        sid_a = spec_a["session_id"]

        # P0.2: Benchmark summary + Receipts on KPIs, Kitagawa, and Findings
        self.assertEqual(spec_a.get("benchmark_summary", {}).get("passed_cases"), 50)
        self.assertTrue(all(k.get("math_provenance", {}).get("receipt_id") for k in spec_a["hero_kpis"]))
        if spec_a.get("kitagawa_drivers"):
            self.assertTrue(spec_a["kitagawa_drivers"].get("receipt", {}).get("receipt_id"))
        findings = spec_a.get("investigation", {}).get("findings", [])
        self.assertTrue(all(f.get("receipt", {}).get("receipt_id") for f in findings))

        # Ownership enforcement: anonymous gets 401, User B gets 403
        anon_client = TestClient(app)
        self.assertEqual(anon_client.get(f"/api/v1/session/{sid_a}").status_code, 401)
        self.assertEqual(client_b.get(f"/api/v1/session/{sid_a}").status_code, 403)

        # Durable off-/tmp survival: wipe hot LRU cache -> restore transparently from PersistentStore + Parquet
        SESSIONS.clear()
        restored_resp = client_a.get(f"/api/v1/session/{sid_a}")
        self.assertEqual(restored_resp.status_code, 200)
        self.assertEqual(restored_resp.json()["session_id"], sid_a)

        # P1.1: PDF Export
        pdf_resp = client_a.get(f"/api/v1/session/{sid_a}/report?format=pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.headers.get("content-type"), "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))

        # P1.2: Revocable Read-Only Share Link hiding raw rows by default
        share_create = client_a.post(f"/api/v1/session/{sid_a}/share", json={"allow_raw_rows": False})
        self.assertEqual(share_create.status_code, 200)
        share_token = share_create.json()["token"]

        share_view = anon_client.get(f"/api/v1/share/{share_token}")
        self.assertEqual(share_view.status_code, 200)
        share_data = share_view.json()
        self.assertTrue(share_data.get("raw_rows_hidden"))
        self.assertEqual(share_data.get("preview_rows"), {})

        revoke_resp = client_a.delete(f"/api/v1/share/{share_token}")
        self.assertEqual(revoke_resp.status_code, 200)
        self.assertEqual(anon_client.get(f"/api/v1/share/{share_token}").status_code, 410)

        # P1.3: Scheduled Brief (Email + Slack mock run-now)
        sched_resp = client_a.post(
            f"/api/v1/session/{sid_a}/schedules",
            json={"cadence": "weekly", "delivery_channel": "email", "recipient_email": "boss@verified.local"},
        )
        self.assertEqual(sched_resp.status_code, 200)
        sched_id = sched_resp.json()["id"]
        with patch.dict(os.environ, {"RESEND_API_KEY": "", "SMTP_HOST": ""}):
            run_resp = client_a.post(f"/api/v1/session/{sid_a}/schedules/{sched_id}/run-now")
            self.assertEqual(run_resp.status_code, 200)
            self.assertIn("What Changed", run_resp.json()["preview_text"])

        # P2.1: dbt schema.yml & Semantic Model YAML Export
        dbt_resp = client_a.get(f"/api/v1/session/{sid_a}/contracts/export?format=dbt")
        self.assertEqual(dbt_resp.status_code, 200)
        dbt_parsed = yaml.safe_load(dbt_resp.text)
        self.assertEqual(dbt_parsed["version"], 2)
        self.assertGreaterEqual(len(dbt_parsed["models"]), 1)

        sem_resp = client_a.get(f"/api/v1/session/{sid_a}/contracts/export?format=semantic")
        self.assertEqual(sem_resp.status_code, 200)
        sem_parsed = yaml.safe_load(sem_resp.text)
        self.assertGreaterEqual(len(sem_parsed["semantic_models"]), 1)

        # P2.2: Gated DB connectors disabled by default
        with patch.dict(os.environ, {"ENABLE_DB_CONNECTORS": "false"}):
            conn_resp = client_a.post(
                "/api/v1/connectors/preview",
                json={"dsn": "sqlite:///:memory:", "sql": "SELECT 1 AS ok"},
            )
            self.assertEqual(conn_resp.status_code, 403)

        # P0.3 Hard deletion: DELETE workspace then DELETE accounts cleanly
        ws_dir = STORE.artifact_root / sid_a
        self.assertTrue(ws_dir.exists())
        del_ws = client_a.delete(f"/api/v1/session/{sid_a}")
        self.assertEqual(del_ws.status_code, 200)
        self.assertFalse(ws_dir.exists())
        self.assertEqual(client_a.get(f"/api/v1/session/{sid_a}").status_code, 404)

        self.assertEqual(client_a.delete("/api/v1/account").status_code, 200)
        self.assertEqual(client_b.delete("/api/v1/account").status_code, 200)

    def test_visual_pdf_publish_and_automated_email_delivery(self):
        """Verifies Dashboard-to-Visual-PDF publishing, chart PNG validation/fallback, auto-email on export, and MIME attachments."""
        import base64
        import os
        from unittest.mock import MagicMock, patch

        # Create a session via pasted_orders
        stream_resp = self.client.post("/api/v1/analyze/stream", data={"sample": "pasted_orders"})
        self.assertEqual(stream_resp.status_code, 200)
        sid = None
        for block in stream_resp.text.split("\n\n"):
            if "event: stage_complete" in block:
                for line in block.splitlines():
                    if line.startswith("data:"):
                        sid = json.loads(line[5:].strip())["session_id"]
        self.assertIsNotNone(sid)

        # Configure auto-email-on-export rule
        put_rule = self.client.put(
            f"/api/v1/session/{sid}/email-automation",
            json={
                "recipients": ["lead@verified.local", "cfo@verified.local"],
                "attachment_format": "pdf+xlsx",
                "trigger_on_export": True,
                "enabled": True,
            },
        )
        self.assertEqual(put_rule.status_code, 200)
        self.assertTrue(put_rule.json()["rule"]["trigger_on_export"])

        # Valid tiny 1x1 PNG (magic bytes check) + bogus payload (ignored gracefully)
        tiny_png_b64 = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfeA\x89\x9d\xf5\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode("ascii")

        sent_messages = []
        mock_smtp_instance = MagicMock()
        mock_smtp_instance.send_message.side_effect = lambda msg: sent_messages.append(msg)
        mock_smtp_ctx = MagicMock()
        mock_smtp_ctx.__enter__.return_value = mock_smtp_instance

        with patch.dict(
            os.environ,
            {
                "RESEND_API_KEY": "",
                "SMTP_HOST": "smtp.verified.local",
                "SMTP_PORT": "587",
                "SMTP_USER": "bot@verified.local",
                "SMTP_PASS": "app-secret",
                "SMTP_FROM": "reports@verified.local",
            },
        ):
            with patch("smtplib.SMTP", return_value=mock_smtp_ctx):
                pub_resp = self.client.post(
                    f"/api/v1/session/{sid}/report/publish",
                    json={
                        "custom_title": "Q4 Commercial Review",
                        "custom_note": "Focus on North America pricing recovery.",
                        "chart_images": [
                            {
                                "chart_id": "client_1",
                                "title": "Captured Revenue Trend",
                                "subtitle": "2x Retina PNG",
                                "data_url": f"data:image/png;base64,{tiny_png_b64}",
                            },
                            {
                                "chart_id": "invalid_chart",
                                "title": "Bad",
                                "data_url": "not_a_png",
                            },
                        ],
                    },
                )
        self.assertEqual(pub_resp.status_code, 200)
        pub_data = pub_resp.json()
        self.assertEqual(pub_data["charts_count"], 1)
        self.assertIsNotNone(pub_data["email_delivery"])
        self.assertEqual(pub_data["email_delivery"]["status"], "delivered_smtp")
        self.assertEqual(pub_data["email_delivery"]["attachment_count"], 2)  # PDF + XLSX

        # Confirm real MIME attachments on sent EmailMessage
        self.assertEqual(len(sent_messages), 1)
        att_names = [part.get_filename() for part in sent_messages[0].iter_attachments()]
        self.assertTrue(any(n and n.endswith(".pdf") for n in att_names))
        self.assertTrue(any(n and n.endswith(".xlsx") for n in att_names))

        # Download saved published PDF artifact
        dl_resp = self.client.get(pub_data["pdf_url"])
        self.assertEqual(dl_resp.status_code, 200)
        self.assertTrue(dl_resp.content.startswith(b"%PDF-"))

        # Verify headless fallback charts (empty chart_images) + direct /report/email dry-run & delivery_logs
        with patch.dict(os.environ, {"RESEND_API_KEY": "", "SMTP_HOST": ""}):
            email_resp = self.client.post(
                f"/api/v1/session/{sid}/report/email",
                json={
                    "recipients": ["ops@verified.local"],
                    "attachment_format": "pdf",
                    "custom_title": "Headless Export",
                },
            )
        self.assertEqual(email_resp.status_code, 200)
        self.assertEqual(email_resp.json()["status"], "dry_run_recorded")

        logs_resp = self.client.get(f"/api/v1/session/{sid}/deliveries")
        self.assertEqual(logs_resp.status_code, 200)
        logs = logs_resp.json()["deliveries"]
        self.assertEqual(len(logs), 3)  # 2 recipients on publish + 1 direct email

        self.client.delete(f"/api/v1/session/{sid}")

    def test_profile_timestamp_dict_keys_json_safe(self):
        """Mixed pandas.Timestamp objects in an object dimension must serialize cleanly without TypeError."""
        import json
        import pandas as pd
        from core.type_fingerprinter import TypeFingerprinter
        from api.main import _json_safe

        df = pd.DataFrame({
            "mixed_col": [pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01"), "pending", pd.Timestamp("2025-01-01")],
            "revenue": [100.0, 200.0, 50.0, 150.0],
        })
        profs = TypeFingerprinter.profile_dataframe(df, table_name="t")
        serialized = json.dumps(_json_safe([p.to_dict() for p in profs.values()]))
        self.assertIn("2025-01-01", serialized)

    def test_repair_all_endpoint(self):
        """POST /api/v1/session/{id}/repair-all executes full dependency-ordered self-healing."""
        csv_data = (
            "Order_ID,Order_Date,Category,Return_Flag,Quantity,Revenue\n"
            "O1,2025-01-01,Parts,No,-5,100\n"
            "O1,2025-01-01,Parts,no,5,100\n"
            "O2,2025-01-02,parts,n,8,200\n"
            "O3,2025-01-03,Parts,True,10,300\n"
        ).encode("utf-8")
        resp = self.client.post(
            "/api/v1/analyze/stream",
            files={"files": ("dirty.csv", csv_data, "text/csv")},
        )
        self.assertEqual(resp.status_code, 200)
        sid = None
        for block in resp.text.replace("\r\n", "\n").split("\n\n"):
            if "event: stage_complete" in block:
                for line in block.splitlines():
                    if line.startswith("data:"):
                        sid = json.loads(line[5:].strip())["session_id"]
        self.assertIsNotNone(sid)

        repair_resp = self.client.post(f"/api/v1/session/{sid}/repair-all?policy=all_recommended")
        self.assertEqual(repair_resp.status_code, 200)
        spec = repair_resp.json()
        unresolved = [c for c in spec["hitl_cards"] if not c.get("resolved")]
        self.assertEqual(len(unresolved), 0)
        self.assertTrue(spec["is_autonomous"])
        self.assertGreaterEqual(spec["confidence_score"], 0.90)
        self.client.delete(f"/api/v1/session/{sid}")


if __name__ == "__main__":
    unittest.main()
