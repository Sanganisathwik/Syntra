"""
Spatial Grid and Table Island Extractor.
Handles dirty real-world spreadsheets:
- Multi-row merged banners & metadata notes
- Header offset detection (table starts on Row 6 instead of Row 1)
- Multiple disjoint table islands on a single sheet tab
- Stripping trailing totals (Grand Total, Sum, Summary)
"""

import re
import numpy as np
import pandas as pd
from typing import List, Dict, Any, Tuple, Optional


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
    TRAILING_TOTAL_PATTERNS = re.compile(
        r"^(grand\s*total|total|totals|sum|subtotal|summary|average|mean)$",
        re.IGNORECASE
    )

    CURRENCY_CLEANER = re.compile(r"[\$,€£₹\s]")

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
    def parse_raw_sheet_grid(cls, raw_grid: List[List[Any]], tab_name: str = "Sheet1") -> List[TableIsland]:
        """
        Parses a 2D raw list of lists into one or more cleanly extracted TableIsland objects.
        Uses 2D density clustering to find table boundaries.
        """
        if not raw_grid or len(raw_grid) == 0:
            return []

        # Convert to numpy array of presence (1 if populated cell, 0 if empty)
        max_cols = max(len(row) for row in raw_grid) if raw_grid else 0
        if max_cols == 0:
            return []

        # Pad to rectangular matrix
        matrix = []
        for row in raw_grid:
            padded_row = [cls.clean_cell_value(val) for val in row] + [None] * (max_cols - len(row))
            matrix.append(padded_row)

        nrows = len(matrix)
        ncols = max_cols

        # Density mask
        mask = np.zeros((nrows, ncols), dtype=int)
        for r in range(nrows):
            for c in range(ncols):
                if matrix[r][c] is not None:
                    mask[r, c] = 1

        # Find connected components / rectangular bounding boxes
        islands_coords = cls._find_bounding_boxes(mask)
        extracted_tables = []

        # Ignore tiny orphan noise or 1-column metadata banners (e.g. title notes)
        islands_candidates = []
        for idx, (r_min, c_min, r_max, c_max) in enumerate(islands_coords):
            n_rows = r_max - r_min + 1
            n_cols = c_max - c_min + 1
            if n_rows < 2 or n_cols < 1:
                continue

            sub_grid = [row[c_min : c_max + 1] for row in matrix[r_min : r_max + 1]]
            cleaned_df, headers = cls._subgrid_to_dataframe(sub_grid)

            if cleaned_df is not None and not cleaned_df.empty and len(cleaned_df.columns) > 0:
                islands_candidates.append({
                    "df": cleaned_df,
                    "bbox": (r_min, c_min, r_max, c_max),
                    "headers": headers,
                    "n_cols": len(cleaned_df.columns),
                    "n_rows": len(cleaned_df),
                })

        # Filter out 1-column title blocks if multi-column tables are present
        multi_col_present = any(c["n_cols"] >= 2 for c in islands_candidates)
        final_candidates = [
            c for c in islands_candidates
            if not (multi_col_present and c["n_cols"] == 1 and c["n_rows"] <= 3)
        ]

        extracted_tables = []
        for idx, item in enumerate(final_candidates):
            island_name = f"{tab_name}" if len(final_candidates) == 1 else f"{tab_name}_island_{idx+1}"
            extracted_tables.append(
                TableIsland(
                    name=island_name,
                    df=item["df"],
                    bbox=item["bbox"],
                    raw_headers=item["headers"]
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

        # Project along rows to find vertical clusters
        row_sums = mask.sum(axis=1)
        populated_row_indices = np.where(row_sums > 0)[0]
        if len(populated_row_indices) == 0:
            return []

        # Segment rows by gaps of 1 or more empty lines
        row_blocks = []
        curr_start = populated_row_indices[0]
        prev = curr_start

        for r in populated_row_indices[1:]:
            if r - prev > 1:  # Gap of at least 1 empty row
                row_blocks.append((curr_start, prev))
                curr_start = r
            prev = r
        row_blocks.append((curr_start, prev))

        boxes = []
        for r_min, r_max in row_blocks:
            # Check horizontal columns populated in this vertical block
            sub_mask = mask[r_min : r_max + 1, :]
            col_sums = sub_mask.sum(axis=0)
            pop_cols = np.where(col_sums > 0)[0]
            if len(pop_cols) == 0:
                continue

            c_start = pop_cols[0]
            c_prev = c_start
            for c in pop_cols[1:]:
                if c - c_prev > 1:  # Gap of 1 or more empty columns
                    boxes.append((r_min, c_start, r_max, c_prev))
                    c_start = c
                c_prev = c
            boxes.append((r_min, c_start, r_max, c_prev))

        return boxes

    @classmethod
    def _subgrid_to_dataframe(cls, sub_grid: List[List[Any]]) -> Tuple[Optional[pd.DataFrame], List[str]]:
        """
        Converts subgrid into DataFrame, finding header row and removing trailing total lines.
        """
        if not sub_grid or len(sub_grid) < 2:
            return None, []

        # Find the best header row (the first row with the highest density of non-numeric strings)
        header_row_idx = 0
        best_str_count = -1

        for r_idx, row in enumerate(sub_grid[:5]):  # Search top 5 rows
            str_count = sum(1 for cell in row if isinstance(cell, str) and not cell.replace(".", "", 1).isdigit())
            if str_count > best_str_count:
                best_str_count = str_count
                header_row_idx = r_idx

        headers_raw = sub_grid[header_row_idx]
        data_rows = sub_grid[header_row_idx + 1 :]

        # Standardize header names
        headers = []
        seen = {}
        for c_idx, h in enumerate(headers_raw):
            name = str(h).strip() if h is not None else f"Column_{c_idx+1}"
            if name == "":
                name = f"Column_{c_idx+1}"
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
            else:
                seen[name] = 0
            headers.append(name)

        if not data_rows:
            return None, headers

        # Filter out trailing total rows (e.g. "Total", "Grand Total")
        filtered_rows = []
        for row in data_rows:
            first_non_empty = next((c for c in row if c is not None), None)
            if first_non_empty and isinstance(first_non_empty, str):
                if cls.TRAILING_TOTAL_PATTERNS.match(first_non_empty.strip()):
                    continue
            filtered_rows.append(row)

        df = pd.DataFrame(filtered_rows, columns=headers)
        df = cls._coerce_column_types(df)
        return df, headers

    @classmethod
    def _coerce_column_types(cls, df: pd.DataFrame) -> pd.DataFrame:
        """
        Auto-coerces numbers formatted with commas, currency symbols, and percentages into floats.
        Attempts datetime parsing on temporal columns.
        """
        for col in df.columns:
            series = df[col].dropna()
            if series.empty:
                continue

            # Check if strings are numeric or currency
            if series.dtype == object:
                # Handle accounting parenthetical negatives "(1,250.00)" or "($1,250.00)" -> "-1250.00"
                sample = series.astype(str).str.strip()
                cleaned_sample = (
                    sample.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
                    .str.replace(r"[\$,€£₹\s]", "", regex=True)
                )

                # Check percentage
                pct_mask = cleaned_sample.str.endswith("%")
                if pct_mask.sum() / len(sample) > 0.6:
                    try:
                        numeric_vals = cleaned_sample.str.rstrip("%").astype(float) / 100.0
                        df[col] = numeric_vals
                        continue
                    except Exception:
                        pass

                # Check general numeric
                try:
                    df[col] = pd.to_numeric(cleaned_sample)
                    continue
                except Exception:
                    pass

                # Check datetime (skip pure time-of-day columns like "Time" -> "13:08" and calendar parts)
                col_str = str(col).strip()
                is_time_only = bool(re.search(r"\b(time|hour|hr)\b", col_str, re.IGNORECASE)) and not bool(
                    re.search(r"(date|timestamp|created|updated|closed)", col_str, re.IGNORECASE)
                )
                is_calendar_part = bool(
                    re.match(r"^(year|yr|quarter|qtr|month|month_name|week|wk|weekday|day_of_week|day)$", col_str, re.IGNORECASE)
                )
                if not col.lower().endswith("id") and not col.lower().startswith("id") and not is_time_only and not is_calendar_part:
                    try:
                        # Try parsing dates if date-like pattern is detected
                        if any(c in str(sample.iloc[0]) for c in ["-", "/", ":"]):
                            raw_strs = df[col].dropna().astype(str).str.strip()
                            slash_matches = raw_strs.str.extract(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$").dropna()
                            is_ambiguous_date = False
                            if len(slash_matches) >= 3:
                                p1 = pd.to_numeric(slash_matches[0], errors="coerce").dropna()
                                p2 = pd.to_numeric(slash_matches[1], errors="coerce").dropna()
                                if not p1.empty and not p2.empty and p1.max() <= 12 and p2.max() <= 12:
                                    is_ambiguous_date = True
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
