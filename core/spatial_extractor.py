"""
Spatial Grid and Table Island Extractor.
Handles dirty real-world spreadsheets:
- Multi-row merged banners & metadata notes
- Header offset detection (table starts on Row 6 instead of Row 1)
- Multiple disjoint table islands on a single sheet tab + headerless block stitching
- Stripping trailing & mid-table subtotal/warning banner rows
- Mixed US/EU/INR currencies, accounting negatives, mixed %, unit suffixes, & mixed date formats
"""

import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


class TableIsland:
    def __init__(self, name: str, df: pd.DataFrame, bbox: Tuple[int, int, int, int], raw_headers: List[str]):
        self.name = name
        self.df = df
        self.bbox = bbox  # (min_row, min_col, max_row, max_col)
        self.raw_headers = raw_headers

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "shape": list(self.df.shape),
            "columns": list(self.df.columns),
            "bbox": self.bbox,
        }


class SpatialExtractor:
    _EXACT_TOTAL_RE = re.compile(
        r"^(?:grand\s*total|total|totals|sum|subtotal|summary|average|mean):?$",
        re.IGNORECASE,
    )
    TRAILING_TOTAL_PATTERNS = re.compile(
        r"^(?:grand\s*total|total|totals|sum|subtotal(?:\s+block.*)?|summary(?:\s+total)?|average|mean)\b.*",
        re.IGNORECASE,
    )

    DO_NOT_SUM_BANNER_RE = re.compile(r"\bDO\s+NOT\s+SUM\b|\bMIXED\s+FX\b|\bSUBTOTAL\s+BLOCK\b", re.IGNORECASE)

    CURRENCY_CLEANER = re.compile(r"(?:S\$|US\$|CA\$|AU\$|NZ\$|HK\$|\$|€|£|₹|\b(?:USD|EUR|GBP|INR|SGD|AUD|CAD|JPY)\b|\s)", re.IGNORECASE)
    TRAILING_UNIT_RE = re.compile(r"^([-+]?[\d.,]+)\s+(?:sent|calls|emails|replies|meetings|items|units|hrs?|hours|days?)$", re.IGNORECASE)

    # Data-value detectors to prevent row 0 of headerless stacked blocks from becoming column headers
    _DATA_ID_RE = re.compile(r"^[A-Z]{2,6}[-_]\d{2,}$")
    _DATA_URL_EMAIL_RE = re.compile(r"(?:^https?://|^www\.|@|\.(?:com|co\.uk|de|in|io|sg|net|org|test)$)", re.IGNORECASE)
    _DATA_DATE_RE = re.compile(
        r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})(?:\s+\d{2}:\d{2}(?::\d{2})?)?$"
    )
    _HEADER_WORD_RE = re.compile(r"(?:^|_|\s)(?:id|name|company|domain|market|industry|segment|source|score|created|date|stage|currency|status|owner|channel|amount|revenue|cost|price|qty|units)(?:$|_|\s)", re.IGNORECASE)

    @classmethod
    def clean_cell_value(cls, val: Any) -> Any:
        if val is None or pd.isna(val):
            return None
        if isinstance(val, str):
            s = val.strip()
            if s == "" or s.lower() in ("nan", "none", "null", "n/a", "-", "#n/a", "#ref!", "#value!"):
                return None
            return s
        return val

    @classmethod
    def _is_summary_or_banner_row(cls, row: List[Any]) -> bool:
        """Detects trailing totals or mid-table subtotal/warning banner rows."""
        non_empty = [c for c in row if c is not None]
        if not non_empty:
            return False
        first = str(non_empty[0]).strip()
        if cls._EXACT_TOTAL_RE.match(first) or cls.DO_NOT_SUM_BANNER_RE.search(first):
            return True
        if cls.TRAILING_TOTAL_PATTERNS.match(first) and len(first) <= 80:
            # Strip when remaining cells are empty or numeric totals (not a multi-column text record)
            remaining_text = [c for c in non_empty[1:] if isinstance(c, str) and cls._parse_messy_number(c) is None]
            if not remaining_text:
                return True
        return False

    @classmethod
    def _parse_messy_number(cls, val: Any) -> Optional[float]:
        """
        Parses mixed US ('$82,631.35', '£11,488.38'), Indian ('₹19,49,731.84'),
        European ('22.938,30 €'), accounting negatives ('($1,250.00)'), and unit-suffixed ('37 sent') numbers.
        Returns None cleanly if not a numeric literal.
        """
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return None
        if isinstance(val, (int, float, np.integer, np.floating)):
            return float(val)

        s = str(val).strip()
        if not s:
            return None

        negative = False
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1].strip()
            negative = True

        # Match trailing unit suffixes (e.g. '37 sent') BEFORE whitespace is stripped
        unit_match = cls.TRAILING_UNIT_RE.match(s)
        if unit_match:
            s = unit_match.group(1)

        # Strip currency tokens/symbols and whitespace
        s = cls.CURRENCY_CLEANER.sub("", s).strip()
        if not s:
            return None

        if s.endswith("%"):
            return None  # Handled explicitly in percentage coercion

        if s.startswith("+"):
            s = s[1:].strip()
        elif s.startswith("-"):
            negative = True
            s = s[1:].strip()

        # Normalize EU vs US/INR separators cleanly
        if "," in s and "." in s:
            # Last separator determines decimal mark:
            #   '22.938,30' -> rfind(',') > rfind('.') -> EU (dots thousands, comma decimal)
            #   '19,49,731.84' / '11,488.38' -> rfind('.') > rfind(',') -> US/INR (commas thousands)
            if s.rfind(",") > s.rfind("."):
                s = s.replace(".", "").replace(",", ".")
            else:
                s = s.replace(",", "")
        elif "," in s:
            # Single comma group with 1-2 trailing digits ('123,45') -> EU decimal; otherwise thousands grouping ('1,250')
            if re.match(r"^\d+,\d{1,2}$", s):
                s = s.replace(",", ".")
            else:
                s = s.replace(",", "")
        elif re.match(r"^\d{1,3}(?:\.\d{3})+$", s):
            # Pure dot-separated thousands like '12.500'
            s = s.replace(".", "")

        if not re.match(r"^\d+(?:\.\d+)?$", s):
            return None
        try:
            num = float(s)
            return -num if negative else num
        except ValueError:
            return None

    @classmethod
    def _looks_like_data_row(cls, row_vals: List[Any], prev_headers: List[str]) -> bool:
        """
        Determines whether a row looks like actual data records rather than column headers
        (so headerless stacked sub-tables can safely inherit headers from the block above).
        """
        non_empty = [str(v).strip() for v in row_vals if v is not None and str(v).strip() != ""]
        if len(non_empty) < 2:
            return False

        header_set = {str(h).strip().lower() for h in prev_headers}
        row_set = {v.lower() for v in non_empty}
        if len(header_set & row_set) >= max(2, len(prev_headers) // 2):
            return False  # Repeating header row, handled separately

        data_hits = 0
        header_hits = 0
        for v in non_empty:
            if (
                cls._DATA_ID_RE.match(v)
                or cls._DATA_URL_EMAIL_RE.search(v)
                or cls._DATA_DATE_RE.match(v)
                or v.endswith("%")
                or cls._parse_messy_number(v) is not None
            ):
                data_hits += 1
            elif cls._HEADER_WORD_RE.search(v) and " " not in v and len(v) <= 28:
                header_hits += 1

        return data_hits >= 2 and data_hits > header_hits

    @classmethod
    def parse_raw_sheet_grid(cls, raw_grid: List[List[Any]], tab_name: str = "Sheet1") -> List[TableIsland]:
        """
        Parses a 2D raw list of lists into one or more cleanly extracted TableIsland objects.
        Uses 2D density clustering and stitches stacked same-schema or headerless sub-blocks.
        """
        if not raw_grid or len(raw_grid) == 0:
            return []

        max_cols = max(len(row) for row in raw_grid) if raw_grid else 0
        if max_cols == 0:
            return []

        matrix = []
        for row in raw_grid:
            padded_row = [cls.clean_cell_value(val) for val in row] + [None] * (max_cols - len(row))
            matrix.append(padded_row)

        nrows = len(matrix)
        ncols = max_cols

        mask = np.zeros((nrows, ncols), dtype=int)
        for r in range(nrows):
            for c in range(ncols):
                if matrix[r][c] is not None:
                    mask[r, c] = 1

        islands_coords = cls._find_bounding_boxes(mask)

        # Build raw block candidates before header stitching & type coercion
        raw_blocks: List[Dict[str, Any]] = []
        for r_min, c_min, r_max, c_max in islands_coords:
            n_rows = r_max - r_min + 1
            n_cols = c_max - c_min + 1
            if n_rows < 2 or n_cols < 1:
                continue
            sub_grid = [row[c_min : c_max + 1] for row in matrix[r_min : r_max + 1]]
            raw_blocks.append({
                "sub_grid": sub_grid,
                "bbox": (r_min, c_min, r_max, c_max),
                "n_cols": n_cols,
                "n_rows": n_rows,
            })

        # Filter out narrow 1-column title notes if multi-column tables are present
        multi_col_present = any(b["n_cols"] >= 2 for b in raw_blocks)
        filtered_blocks = [
            b for b in raw_blocks
            if not (multi_col_present and b["n_cols"] == 1 and b["n_rows"] <= 3)
        ]

        # Extract headers & stitch vertically stacked blocks sharing identical column width/schema
        stitched_groups: List[Dict[str, Any]] = []
        for block in filtered_blocks:
            sub_grid = block["sub_grid"]
            headers, data_rows, header_idx = cls._extract_headers_and_rows(sub_grid)
            if not headers:
                continue

            if stitched_groups:
                prev = stitched_groups[-1]
                same_col_span = (
                    block["n_cols"] == prev["n_cols"]
                    and abs(block["bbox"][1] - prev["bbox"][1]) <= 1
                )
                if same_col_span and block["n_cols"] >= 3:
                    norm_prev = [h.strip().lower() for h in prev["headers"]]
                    norm_curr = [h.strip().lower() for h in headers]
                    if norm_curr == norm_prev:
                        # Repeating headers on lower block -> append its data rows seamlessly
                        prev["rows"].extend(data_rows)
                        prev["bbox"] = (
                            prev["bbox"][0],
                            prev["bbox"][1],
                            block["bbox"][2],
                            max(prev["bbox"][3], block["bbox"][3]),
                        )
                        continue
                    if cls._looks_like_data_row(sub_grid[0], prev["headers"]):
                        # Headerless continuation block -> retain ALL rows (including row 0!) under prev headers
                        prev["rows"].extend(sub_grid)
                        prev["bbox"] = (
                            prev["bbox"][0],
                            prev["bbox"][1],
                            block["bbox"][2],
                            max(prev["bbox"][3], block["bbox"][3]),
                        )
                        continue

            stitched_groups.append({
                "headers": headers,
                "rows": list(data_rows),
                "bbox": block["bbox"],
                "n_cols": block["n_cols"],
            })

        extracted_tables: List[TableIsland] = []
        valid_groups: List[Dict[str, Any]] = []
        for grp in stitched_groups:
            cleaned_df = cls._rows_to_dataframe(grp["rows"], grp["headers"])
            if cleaned_df is not None and not cleaned_df.empty and len(cleaned_df.columns) > 0:
                valid_groups.append({
                    "df": cleaned_df,
                    "bbox": grp["bbox"],
                    "headers": grp["headers"],
                })

        for idx, item in enumerate(valid_groups):
            island_name = f"{tab_name}" if len(valid_groups) == 1 else f"{tab_name}_island_{idx + 1}"
            extracted_tables.append(
                TableIsland(
                    name=island_name,
                    df=item["df"],
                    bbox=item["bbox"],
                    raw_headers=item["headers"],
                )
            )

        return extracted_tables

    @classmethod
    def _find_bounding_boxes(cls, mask: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Groups adjacent populated rows and columns into distinct bounding boxes.
        Handles vertical separation (empty rows) and horizontal separation (empty columns).
        """
        nrows, ncols = mask.shape
        if nrows == 0 or ncols == 0:
            return []

        row_sums = mask.sum(axis=1)
        populated_row_indices = np.where(row_sums > 0)[0]
        if len(populated_row_indices) == 0:
            return []

        row_blocks = []
        curr_start = populated_row_indices[0]
        prev = curr_start

        for r in populated_row_indices[1:]:
            if r - prev > 1:
                row_blocks.append((curr_start, prev))
                curr_start = r
            prev = r
        row_blocks.append((curr_start, prev))

        boxes = []
        for r_min, r_max in row_blocks:
            sub_mask = mask[r_min : r_max + 1, :]
            col_sums = sub_mask.sum(axis=0)
            pop_cols = np.where(col_sums > 0)[0]
            if len(pop_cols) == 0:
                continue

            c_start = pop_cols[0]
            c_prev = c_start
            for c in pop_cols[1:]:
                if c - c_prev > 1:
                    boxes.append((r_min, c_start, r_max, c_prev))
                    c_start = c
                c_prev = c
            boxes.append((r_min, c_start, r_max, c_prev))

        return boxes

    @classmethod
    def _extract_headers_and_rows(cls, sub_grid: List[List[Any]]) -> Tuple[List[str], List[List[Any]], int]:
        """Finds header row in top 5 rows, normalizes headers, and returns (headers, data_rows, header_idx)."""
        if not sub_grid or len(sub_grid) < 2:
            return [], [], 0

        header_row_idx = 0
        best_str_count = -1

        for r_idx, row in enumerate(sub_grid[:5]):
            str_count = sum(1 for cell in row if isinstance(cell, str) and not cell.replace(".", "", 1).isdigit())
            if str_count > best_str_count:
                best_str_count = str_count
                header_row_idx = r_idx

        headers_raw = sub_grid[header_row_idx]
        data_rows = sub_grid[header_row_idx + 1 :]

        headers: List[str] = []
        seen: Dict[str, int] = {}
        for c_idx, h in enumerate(headers_raw):
            name = str(h).strip() if h is not None else f"Column_{c_idx + 1}"
            if name == "":
                name = f"Column_{c_idx + 1}"
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 0
            headers.append(name)

        return headers, data_rows, header_row_idx

    @classmethod
    def _rows_to_dataframe(cls, data_rows: List[List[Any]], headers: List[str]) -> Optional[pd.DataFrame]:
        """Filters summary/subtotal rows, builds DataFrame, and coerces messy column types."""
        if not data_rows:
            return None

        filtered_rows = []
        dropped_summary = 0
        for row in data_rows:
            # Skip any mid-table repeated header row inside stitched blocks
            norm_row = [str(c).strip().lower() if c is not None else "" for c in row[: len(headers)]]
            if norm_row == [h.strip().lower() for h in headers]:
                continue
            if cls._is_summary_or_banner_row(row):
                dropped_summary += 1
                continue
            filtered_rows.append(row[: len(headers)])

        if not filtered_rows:
            return None

        df = pd.DataFrame(filtered_rows, columns=headers)
        if dropped_summary:
            df.attrs["dropped_summary_rows"] = dropped_summary
        df = cls._coerce_column_types(df)
        return df

    @classmethod
    def _subgrid_to_dataframe(cls, sub_grid: List[List[Any]]) -> Tuple[Optional[pd.DataFrame], List[str]]:
        """Backward-compatible single-subgrid parser."""
        headers, data_rows, _ = cls._extract_headers_and_rows(sub_grid)
        if not headers:
            return None, []
        df = cls._rows_to_dataframe(data_rows, headers)
        return df, headers

    @classmethod
    def _coerce_column_types(cls, df: pd.DataFrame) -> pd.DataFrame:
        """
        Auto-coerces numbers formatted with US/EU/INR separators, currency symbols,
        accounting negatives, mixed percentages, unit suffixes, and mixed date formats.
        """
        for col in df.columns:
            series = df[col].dropna()
            if series.empty:
                continue

            col_str = str(col).strip()

            if series.dtype == object:
                sample = series.astype(str).str.strip()
                cleaned_sample = (
                    sample.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
                    .str.replace(r"[\$,€£₹\s]", "", regex=True)
                )

                # 1. Percentage & mixed pct/decimal columns (e.g. '64.1%' + '0.7832', or '11.4%' + '13.8')
                pct_mask = cleaned_sample.str.endswith("%")
                is_pct_col = bool(re.search(r"(pct|percent|margin|discount|rate)", col_str, re.IGNORECASE))
                if pct_mask.sum() / len(sample) > 0.6 or (is_pct_col and pct_mask.any()):
                    def _parse_pct_cell(raw_val: Any) -> Optional[float]:
                        if raw_val is None or pd.isna(raw_val):
                            return None
                        txt = str(raw_val).strip()
                        if not txt:
                            return None
                        if txt.endswith("%"):
                            num = cls._parse_messy_number(txt[:-1])
                            return (num / 100.0) if num is not None else None
                        return cls._parse_messy_number(txt)

                    parsed_pct = df[col].apply(_parse_pct_cell)
                    valid_pct = parsed_pct.dropna()
                    if len(valid_pct) >= max(1, int(len(series) * 0.7)):
                        # Normalize mixed scale (e.g. '0.128' alongside '13.8' representing 13.8%)
                        if is_pct_col and not valid_pct.empty and (valid_pct <= 1.0).any() and (valid_pct > 1.0).any():
                            parsed_pct = parsed_pct.apply(
                                lambda v: (v / 100.0) if (v is not None and not pd.isna(v) and 1.0 < v <= 100.0) else v
                            )
                        df[col] = pd.to_numeric(parsed_pct, errors="coerce")
                        continue

                # 2. Mixed US/EU/INR numeric, currency & unit-suffixed values
                # Skip date-like columns or IDs first
                looks_like_date_series = bool(
                    sample.head(10).apply(lambda v: bool(cls._DATA_DATE_RE.match(v))).mean() >= 0.4
                )
                is_id_col = bool(
                    re.match(r"^(?:id|.*[\s_-]id|phone|mobile|tel|zip|postal)$", col_str, re.IGNORECASE)
                )
                if not looks_like_date_series and not is_id_col:
                    parsed_nums = df[col].apply(cls._parse_messy_number)
                    if parsed_nums.notna().sum() >= max(1, int(len(series) * 0.75)):
                        df[col] = pd.to_numeric(parsed_nums, errors="coerce")
                        continue

                # 3. General mixed datetime coercion (supports ISO, DD/MM/YYYY, MM-DD-YYYY, DD.MM.YYYY, DD-Mon-YYYY)
                is_time_only = bool(re.search(r"\b(time|hour|hr)\b", col_str, re.IGNORECASE)) and not bool(
                    re.search(r"(date|timestamp|created|updated|closed)", col_str, re.IGNORECASE)
                )
                is_calendar_part = bool(
                    re.match(r"^(year|yr|quarter|qtr|month|month_name|week|wk|weekday|day_of_week|day)$", col_str, re.IGNORECASE)
                )
                if not col_str.lower().endswith("id") and not col_str.lower().startswith("id") and not is_time_only and not is_calendar_part:
                    try:
                        has_date_tokens = sample.head(10).apply(
                            lambda v: any(ch in v for ch in ("-", "/", ".")) and not cls._DATA_URL_EMAIL_RE.search(v)
                        )
                        if has_date_tokens.any():
                            raw_strs = df[col].dropna().astype(str).str.strip()
                            slash_matches = raw_strs.str.extract(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$").dropna()
                            is_ambiguous_date = False
                            if len(slash_matches) >= 3:
                                p1 = pd.to_numeric(slash_matches[0], errors="coerce").dropna()
                                p2 = pd.to_numeric(slash_matches[1], errors="coerce").dropna()
                                if not p1.empty and not p2.empty and p1.max() <= 12 and p2.max() <= 12:
                                    is_ambiguous_date = True
                            try:
                                parsed = pd.to_datetime(df[col], format="mixed", errors="coerce")
                            except TypeError:
                                parsed = pd.to_datetime(df[col], errors="coerce")
                            if getattr(parsed.dt, "tz", None) is not None:
                                parsed = parsed.dt.tz_convert(None)
                            if parsed.notna().sum() / len(df) > 0.5:
                                if is_ambiguous_date:
                                    df.attrs.setdefault("ambiguous_dates", {})[col] = raw_strs.head(3).tolist()
                                df[col] = parsed
                    except Exception:
                        pass

        return df
