"""
Multi-Format Sheet Ingestion Loader:
- FastExcel (Rust Calamine) for multi-tab Excel (.xlsx, .xls, .xlsm, .ods)
- Hardened CSV parser with utf-8-sig / latin1 fallback and bad-line tracking
- Backward-compatible dict[str, list[list[Any]]] interface plus ingestion metadata
"""

import csv
import io
import re
import warnings
import zipfile
from typing import Dict, List, Any, Tuple
import fastexcel
import pandas as pd


SKIPPED_LINE_PATTERN = re.compile(r"Skipping line (\d+)", re.IGNORECASE)
MAX_EXCEL_UNCOMPRESSED_BYTES = 250 * 1024 * 1024  # 250 MB zip-bomb safety cap
MAX_TAB_ROWS = 250_000
MAX_TAB_COLS = 500
_UNCACHED_FORMULA_CELL_RE = re.compile(r"<c\b[^>]*>(?:(?!</c>).)*<f\b[^>]*>[^<]+</f>(?:(?!</c>).)*</c>", re.DOTALL)
_CACHED_VAL_RE = re.compile(r"<v>([^<]+)</v>")


class SheetLoader:
    @classmethod
    def load_from_excel_bytes(cls, file_bytes: bytes) -> Dict[str, List[List[Any]]]:
        tabs_data, _ = cls.load_from_excel_bytes_with_meta(file_bytes)
        return tabs_data

    @staticmethod
    def _inspect_xlsx_zip_safety(file_bytes: bytes) -> List[str]:
        """
        Inspects XLSX/XLSM zip containers before full parsing:
        1) Blocks zip-bombs whose uncompressed XML payload exceeds 250 MB.
        2) Flags sheets containing formula cells (<f>) without cached values (<v>).
        """
        warnings_out: List[str] = []
        buf = io.BytesIO(file_bytes)
        if not zipfile.is_zipfile(buf):
            return warnings_out
        buf.seek(0)
        with zipfile.ZipFile(buf, "r") as zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > MAX_EXCEL_UNCOMPRESSED_BYTES:
                mb = total_uncompressed / (1024 * 1024)
                raise ValueError(
                    f"Workbook uncompressed XML size ({mb:.1f} MB) exceeds the 250 MB safety limit. Export the target sheet as CSV instead."
                )
            sheet_entries = [n for n in zf.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml")]
            for entry in sheet_entries[:12]:
                try:
                    info = zf.getinfo(entry)
                    if info.file_size > 25 * 1024 * 1024:
                        continue
                    xml_text = zf.read(entry).decode("utf-8", errors="ignore")
                    uncached_count = 0
                    for cell_match in _UNCACHED_FORMULA_CELL_RE.finditer(xml_text):
                        cell_xml = cell_match.group(0)
                        val_match = _CACHED_VAL_RE.search(cell_xml)
                        if not val_match or not val_match.group(1).strip():
                            uncached_count += 1
                    if uncached_count > 0:
                        warnings_out.append(
                            f"Formula cells lack cached values in '{entry.split('/')[-1]}' ({uncached_count} cell(s)) — open and re-save in Excel or Google Sheets to evaluate them."
                        )
                except Exception:
                    continue
        return warnings_out

    @classmethod
    def load_from_excel_bytes_with_meta(
        cls,
        file_bytes: bytes,
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Loads all worksheets from an Excel binary file using Rust Calamine (fastexcel).
        Preserves raw cell values, offset rows, and blank rows as 2D grids.
        """
        safety_warnings = cls._inspect_xlsx_zip_safety(file_bytes)
        reader = fastexcel.read_excel(file_bytes)
        tabs_data: Dict[str, List[List[Any]]] = {}
        warnings_list: List[str] = list(safety_warnings)

        for sheet_name in reader.sheet_names:
            try:
                sheet = reader.load_sheet(
                    sheet_name,
                    header_row=None,
                    dtypes="string",
                    skip_whitespace_tail_rows=False,
                )
                pl_df = sheet.to_polars()
                if pl_df.height > MAX_TAB_ROWS or pl_df.width > MAX_TAB_COLS:
                    raise ValueError(
                        f"Sheet '{sheet_name}' ({pl_df.height:,} rows x {pl_df.width} cols) exceeds safe workspace bounds ({MAX_TAB_ROWS:,} rows x {MAX_TAB_COLS} cols). Export the target slice as CSV."
                    )
                grid = [list(row) for row in pl_df.iter_rows()]
                tabs_data[sheet_name] = grid
            except ValueError:
                raise
            except Exception as exc:
                warnings_list.append(f"Sheet '{sheet_name}' skipped or empty: {exc}")
                tabs_data[sheet_name] = []

        meta = {
            "source_type": "local_excel",
            "skipped_lines": {},
            "warnings": warnings_list,
        }
        return tabs_data, meta

    @classmethod
    def load_from_csv_bytes(cls, file_bytes: bytes, filename: str = "Upload.csv") -> Dict[str, List[List[Any]]]:
        tabs_data, _ = cls.load_from_csv_bytes_with_meta(file_bytes, filename=filename)
        return tabs_data

    @staticmethod
    def _detect_csv_delimiter(decoded_text: str, filename: str) -> str:
        if filename.lower().endswith(".tsv"):
            return "\t"
        sample_lines = [ln for ln in decoded_text.splitlines()[:10] if ln.strip()]
        sample = "\n".join(sample_lines)
        if not sample:
            return ","
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            return dialect.delimiter
        except csv.Error:
            # Fallback heuristic on first non-empty line
            first = sample_lines[0]
            counts = {d: first.count(d) for d in (",", ";", "\t", "|")}
            best = max(counts, key=lambda k: counts[k])
            return best if counts[best] > 0 else ","

    @classmethod
    def load_from_csv_bytes_with_meta(
        cls,
        file_bytes: bytes,
        filename: str = "Upload.csv",
    ) -> Tuple[Dict[str, List[List[Any]]], Dict[str, Any]]:
        """
        Loads CSV/TSV bytes with utf-8-sig -> latin1 encoding fallback,
        delimiter auto-detection (comma, semicolon, tab, pipe), and
        on_bad_lines='warn', recording skipped line numbers for ConfidenceEngine.
        """
        tab_name = re.sub(r"\.(csv|tsv|txt)$", "", filename, flags=re.IGNORECASE) or "Upload"
        decoded_text = None
        used_encoding = "utf-8-sig"

        for enc in ("utf-8-sig", "latin1"):
            try:
                decoded_text = file_bytes.decode(enc)
                used_encoding = enc
                break
            except UnicodeDecodeError:
                continue

        if decoded_text is None:
            decoded_text = file_bytes.decode("latin1", errors="replace")
            used_encoding = "latin1"

        skipped_lines: List[int] = []
        warning_messages: List[str] = []
        garbled_text_detected = False
        mojibake_markers = ("\ufffd", "Ã©", "Ã¨", "Ã¼", "Ã¶", "â€", "Â ")
        has_mojibake = any(m in decoded_text[:10000] for m in mojibake_markers)
        if used_encoding != "utf-8-sig" or has_mojibake:
            garbled_text_detected = True
            warning_messages.append(
                f"Encoding fallback ({used_encoding}) detected possible non-UTF8 or garbled characters in '{filename}'. Verify category labels or re-export as UTF-8 CSV."
            )

        delimiter = cls._detect_csv_delimiter(decoded_text, filename)

        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                df = pd.read_csv(
                    io.StringIO(decoded_text),
                    header=None,
                    sep=delimiter,
                    dtype=object,
                    on_bad_lines="warn",
                    engine="python",
                )
            for w in caught:
                msg = str(w.message)
                warning_messages.append(msg)
                match = SKIPPED_LINE_PATTERN.search(msg)
                if match:
                    skipped_lines.append(int(match.group(1)))

            grid = df.where(pd.notna(df), None).values.tolist()
        except Exception as exc:
            # Resilient csv.reader fallback for severely ragged quotes/rows
            warning_messages.append(f"Pandas CSV fallback triggered: {exc}")
            reader = csv.reader(io.StringIO(decoded_text), delimiter=delimiter)
            raw_rows = list(reader)
            max_cols = max((len(r) for r in raw_rows), default=0)
            grid = [r + [None] * (max_cols - len(r)) for r in raw_rows]

        meta = {
            "source_type": "local_csv",
            "encoding": used_encoding,
            "garbled_text_detected": garbled_text_detected,
            "delimiter": delimiter,
            "skipped_lines": {tab_name: skipped_lines} if skipped_lines else {},
            "warnings": warning_messages,
        }
        return {tab_name: grid}, meta

    @classmethod
    def load_from_dataframe_dict(cls, dfs: Dict[str, pd.DataFrame]) -> Dict[str, List[List[Any]]]:
        """
        Converts a dictionary of DataFrames into raw grid format for testing and demo.
        """
        tabs_data = {}
        for name, df in dfs.items():
            grid = [list(df.columns)]
            grid.extend(df.values.tolist())
            tabs_data[name] = grid
        return tabs_data
