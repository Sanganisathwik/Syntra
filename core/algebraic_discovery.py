"""
Language-Agnostic Algebraic Identity Discovery Engine (Phase 3).
Mathematically discovers multiplicative (A * B = C), additive (A + B = C),
and ratio (A / C = D) relationships across numeric columns without relying
on English column-name regexes, and flags rows violating discovered invariants.
"""

from typing import Dict, List, Any, Optional
import numpy as np
import pandas as pd


class DiscoveredEquation:
    def __init__(
        self,
        op: str,  # "MUL", "ADD", "DIV", "DIV_PCT"
        lhs_cols: List[str],
        rhs_col: str,
        formula: str,
        match_rate: float,
        n_evaluated: int,
        violating_indices: List[int],
    ):
        self.op = op
        self.lhs_cols = lhs_cols
        self.rhs_col = rhs_col
        self.formula = formula
        self.match_rate = match_rate
        self.n_evaluated = n_evaluated
        self.violating_indices = violating_indices

    def to_dict(self) -> Dict[str, Any]:
        return {
            "op": self.op,
            "lhs_cols": self.lhs_cols,
            "rhs_col": self.rhs_col,
            "formula": self.formula,
            "match_rate": round(self.match_rate, 4),
            "n_evaluated": self.n_evaluated,
            "violating_count": len(self.violating_indices),
            "violating_indices": self.violating_indices[:25],
        }


class AlgebraicDiscovery:
    """Discovers exact/near-exact algebraic equations across numeric columns."""

    @classmethod
    def discover_equations(
        cls,
        df: pd.DataFrame,
        max_cols: int = 12,
        rel_tol: float = 0.02,
        min_match_rate: float = 0.80,
    ) -> List[DiscoveredEquation]:
        if df.empty or len(df) < 4:
            return []

        num_cols: List[str] = []
        arrays: Dict[str, np.ndarray] = {}
        for col in df.columns:
            if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
                s = pd.to_numeric(df[col], errors="coerce")
                if s.notna().sum() >= 4 and s.dropna().nunique() > 1:
                    num_cols.append(col)
                    arrays[col] = s.to_numpy(dtype=float)
            if len(num_cols) >= max_cols:
                break

        if len(num_cols) < 3:
            return []

        equations: List[DiscoveredEquation] = []
        seen_rhs: set[str] = set()
        n_rows = len(df)
        idx_arr = np.arange(n_rows)

        # 1. Multiplicative: A * B == C
        for i in range(len(num_cols)):
            for j in range(i + 1, len(num_cols)):
                a_col, b_col = num_cols[i], num_cols[j]
                a, b = arrays[a_col], arrays[b_col]
                prod = a * b
                for c_col in num_cols:
                    if c_col in (a_col, b_col) or c_col in seen_rhs:
                        continue
                    c = arrays[c_col]
                    valid = np.isfinite(prod) & np.isfinite(c) & (np.abs(c) > 1e-9)
                    if valid.sum() < 4:
                        continue
                    rel_err = np.abs(prod[valid] - c[valid]) / np.abs(c[valid])
                    match_rate = float((rel_err <= rel_tol).mean())
                    if match_rate >= min_match_rate:
                        bad_mask = rel_err > 0.25
                        bad_indices = [int(df.index[k]) for k in idx_arr[valid][bad_mask]]
                        equations.append(
                            DiscoveredEquation(
                                op="MUL",
                                lhs_cols=[a_col, b_col],
                                rhs_col=c_col,
                                formula=f"{a_col} * {b_col} = {c_col}",
                                match_rate=match_rate,
                                n_evaluated=int(valid.sum()),
                                violating_indices=bad_indices,
                            )
                        )
                        seen_rhs.add(c_col)

        # 2. Additive: A + B == C
        for i in range(len(num_cols)):
            for j in range(i + 1, len(num_cols)):
                a_col, b_col = num_cols[i], num_cols[j]
                a, b = arrays[a_col], arrays[b_col]
                total = a + b
                for c_col in num_cols:
                    if c_col in (a_col, b_col) or c_col in seen_rhs:
                        continue
                    c = arrays[c_col]
                    valid = np.isfinite(total) & np.isfinite(c) & (np.abs(c) > 1e-9)
                    if valid.sum() < 4:
                        continue
                    # Avoid trivial A + 0 == C when A == C
                    if np.allclose(a[valid], c[valid], rtol=1e-3) or np.allclose(b[valid], c[valid], rtol=1e-3):
                        continue
                    rel_err = np.abs(total[valid] - c[valid]) / np.abs(c[valid])
                    match_rate = float((rel_err <= rel_tol).mean())
                    if match_rate >= min_match_rate:
                        bad_mask = rel_err > 0.25
                        bad_indices = [int(df.index[k]) for k in idx_arr[valid][bad_mask]]
                        equations.append(
                            DiscoveredEquation(
                                op="ADD",
                                lhs_cols=[a_col, b_col],
                                rhs_col=c_col,
                                formula=f"{a_col} + {b_col} = {c_col}",
                                match_rate=match_rate,
                                n_evaluated=int(valid.sum()),
                                violating_indices=bad_indices,
                            )
                        )
                        seen_rhs.add(c_col)

        # 3. Ratio: A / C == D or (A / C) * 100 == D (even when D is constant like 4.7619%)
        all_num_cols: List[str] = []
        all_arrays: Dict[str, np.ndarray] = {}
        for col in df.columns:
            if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
                s = pd.to_numeric(df[col], errors="coerce")
                if s.notna().sum() >= 4:
                    all_num_cols.append(col)
                    all_arrays[col] = s.to_numpy(dtype=float)

        for d_col in all_num_cols:
            if d_col in seen_rhs:
                continue
            d = all_arrays[d_col]
            d_finite = d[np.isfinite(d)]
            if len(d_finite) < 4 or np.nanmax(np.abs(d_finite)) > 100.0 or np.nanmin(d_finite) < 0:
                continue
            found_ratio = False
            for a_col in num_cols:
                if a_col == d_col or found_ratio:
                    continue
                for c_col in num_cols:
                    if c_col in (a_col, d_col):
                        continue
                    a, c = all_arrays[a_col], all_arrays[c_col]
                    valid = np.isfinite(a) & np.isfinite(c) & np.isfinite(d) & (np.abs(c) > 1e-9) & (np.abs(d) > 1e-9)
                    if valid.sum() < 4:
                        continue
                    ratio = a[valid] / c[valid]
                    for scale, op_name, suffix in ((1.0, "DIV", ""), (100.0, "DIV_PCT", " * 100")):
                        scaled = ratio * scale
                        rel_err = np.abs(scaled - d[valid]) / np.abs(d[valid])
                        match_rate = float((rel_err <= rel_tol).mean())
                        if match_rate >= min_match_rate:
                            bad_mask = rel_err > 0.25
                            bad_indices = [int(df.index[k]) for k in idx_arr[valid][bad_mask]]
                            equations.append(
                                DiscoveredEquation(
                                    op=op_name,
                                    lhs_cols=[a_col, c_col],
                                    rhs_col=d_col,
                                    formula=f"({a_col} / {c_col}){suffix} = {d_col}",
                                    match_rate=match_rate,
                                    n_evaluated=int(valid.sum()),
                                    violating_indices=bad_indices,
                                )
                            )
                            seen_rhs.add(d_col)
                            found_ratio = True
                            break

        return equations
