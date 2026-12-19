"""
Tests for Step 1: Hardened SheetLoader (fastexcel + CSV fallback) & Multi-Source SourceResolver.
"""

import asyncio
import unittest
from unittest.mock import patch
import httpx
from ingestion.sheet_loader import SheetLoader
from ingestion.source_resolver import SourceResolver, SourceResolutionError


class TestIngestionAndResolver(unittest.TestCase):
    def test_ssrf_firewall_blocks_private_and_metadata_urls(self):
        blocked_urls = [
            "http://127.0.0.1:8000/api/v1/health",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal.csv",
            "http://localhost/secret.csv",
            "file:///etc/passwd",
        ]
        for bad_url in blocked_urls:
            with self.assertRaises(SourceResolutionError, msg=f"SSRF failed to block {bad_url}"):
                asyncio.run(SourceResolver.resolve_url(bad_url))
    def test_fastexcel_xlsx_ingestion(self):
        with open("demo_data/saas_growth_dirty.xlsx", "rb") as f:
            raw_bytes = f.read()
        tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(raw_bytes)
        self.assertEqual(set(tabs.keys()), {"Deals_Pipeline", "Account_Master", "Marketing_Spend"})
        self.assertGreater(len(tabs["Deals_Pipeline"]), 120)
        self.assertEqual(meta["source_type"], "local_excel")

    def test_malformed_csv_latin1_and_bad_lines(self):
        # Latin-1 encoded string with a malformed line (line 3 has 5 fields instead of 3)
        csv_text = "order_id,region,amount\n101,Café,$50.00\n102,Paris,$10,EXTRA,BAD\n103,Berlin,$75.00\n"
        raw_bytes = csv_text.encode("latin1")
        tabs, meta = SheetLoader.load_from_csv_bytes_with_meta(raw_bytes, filename="messy.csv")

        self.assertIn("messy", tabs)
        grid = tabs["messy"]
        self.assertEqual(len(grid), 3)  # header + 2 valid rows (bad line skipped)
        self.assertEqual(meta["encoding"], "latin1")
        self.assertIn("messy", meta["skipped_lines"])
        self.assertIn(3, meta["skipped_lines"]["messy"])

    def test_google_sheets_url_resolver_and_direct_csv(self):
        with open("demo_data/saas_growth_dirty.xlsx", "rb") as f:
            xlsx_bytes = f.read()

        csv_bytes = b"date,revenue\n2026-01-01,1000\n2026-01-02,1500\n"

        def handler(request: httpx.Request) -> httpx.Response:
            if "docs.google.com/spreadsheets/d/TEST_SHEET_123/export" in str(request.url):
                return httpx.Response(
                    200,
                    content=xlsx_bytes,
                    headers={"content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
                )
            if str(request.url).endswith("/sales.csv"):
                return httpx.Response(200, content=csv_bytes, headers={"content-type": "text/csv"})
            return httpx.Response(404)

        transport = httpx.MockTransport(handler)
        orig_async_client = httpx.AsyncClient

        def mock_client_factory(*args, **kwargs):
            kwargs["transport"] = transport
            return orig_async_client(*args, **kwargs)

        with patch("ingestion.source_resolver.httpx.AsyncClient", side_effect=mock_client_factory):
            gs_url = "https://docs.google.com/spreadsheets/d/TEST_SHEET_123/edit?usp=sharing"
            gs_tabs, gs_meta = asyncio.run(SourceResolver.resolve_url(gs_url))
            self.assertEqual(gs_meta["source_type"], "public_google_sheet")
            self.assertEqual(gs_meta["spreadsheet_id"], "TEST_SHEET_123")
            self.assertIn("Deals_Pipeline", gs_tabs)

            csv_tabs, csv_meta = asyncio.run(SourceResolver.resolve_url("https://example.com/data/sales.csv"))
            self.assertEqual(csv_meta["source_type"], "direct_csv_url")
            self.assertIn("sales", csv_tabs)
            self.assertEqual(len(csv_tabs["sales"]), 3)

    def test_trap_audit_uncached_formulas_and_parenthetical_negatives(self):
        from core.spatial_extractor import SpatialExtractor

        with open("demo_data/enterprise_trap_audit.xlsx", "rb") as f:
            raw_bytes = f.read()
        tabs, meta = SheetLoader.load_from_excel_bytes_with_meta(raw_bytes)
        self.assertIn("Transactions", tabs)
        self.assertIn("Region_Targets", tabs)
        self.assertIn("Summary_Formulas", tabs)
        self.assertTrue(
            any("lack cached values" in w.lower() for w in meta.get("warnings", [])),
            f"Expected uncached formula warning, got: {meta.get('warnings')}",
        )
        tx_islands = SpatialExtractor.parse_raw_sheet_grid(tabs["Transactions"], tab_name="Transactions")
        tx_df = tx_islands[0].df
        # Accounting negative ($1,250.00) must coerce cleanly to -1250.0, Grand Total stripped
        self.assertEqual(len(tx_df), 8)
        self.assertAlmostEqual(float(tx_df.loc[tx_df["tx_id"] == "TX-203", "gross_sales"].iloc[0]), -1250.0)

    def test_excel_zip_bomb_guard(self):
        import io
        import zipfile
        from unittest.mock import MagicMock

        with open("demo_data/saas_growth_dirty.xlsx", "rb") as f:
            raw_bytes = f.read()
        fake_info = MagicMock()
        fake_info.file_size = 300 * 1024 * 1024
        with patch.object(zipfile.ZipFile, "infolist", return_value=[fake_info]):
            with self.assertRaises(ValueError):
                SheetLoader.load_from_excel_bytes_with_meta(raw_bytes)


if __name__ == "__main__":
    unittest.main()
