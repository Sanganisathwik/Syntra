"""
Statistical Core Engine:
- Kitagawa-Blinder-Oaxaca Mix vs. Rate Variance Decomposition (Simpson's Paradox Shield)
- Adaptive Time-Series Forecaster (Holt-Winters / Croston / Linear Trend)
- Anomaly & Trend Break Detection
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Any, Tuple, Optional
from statsmodels.tsa.api import ExponentialSmoothing, SimpleExpSmoothing


class StatisticalCore:
    @classmethod
    def decompose_variance_rvm(
        cls,
        df_t0: pd.DataFrame,
        df_t1: pd.DataFrame,
        dimension_col: str,
        numerator_col: str,
        denominator_col: str,
    ) -> Dict[str, Any]:
        """
        Decomposes the variance of a ratio metric R = Numerator / Denominator between two periods
        into Rate Effect, Mix Effect, and Interaction Effect across dimension segments.

        Prevents Simpson's Paradox: distinguishes true performance changes from customer mix shifts.
        """
        # Aggregate period 0
        g0 = df_t0.groupby(dimension_col)[[numerator_col, denominator_col]].sum()
        total_denom_0 = g0[denominator_col].sum()
        if total_denom_0 == 0:
            return {"error": "Denominator in base period is zero."}

        g0["mix_0"] = g0[denominator_col] / total_denom_0
        g0["rate_0"] = np.where(g0[denominator_col] > 0, g0[numerator_col] / g0[denominator_col], 0.0)
        overall_rate_0 = g0[numerator_col].sum() / total_denom_0

        # Aggregate period 1
        g1 = df_t1.groupby(dimension_col)[[numerator_col, denominator_col]].sum()
        total_denom_1 = g1[denominator_col].sum()
        if total_denom_1 == 0:
            return {"error": "Denominator in current period is zero."}

        g1["mix_1"] = g1[denominator_col] / total_denom_1
        g1["rate_1"] = np.where(g1[denominator_col] > 0, g1[numerator_col] / g1[denominator_col], 0.0)
        overall_rate_1 = g1[numerator_col].sum() / total_denom_1

        # Align segments
        merged = pd.merge(g0, g1, left_index=True, right_index=True, how="outer").fillna(0.0)

        # Delta R
        delta_r_total = overall_rate_1 - overall_rate_0

        # Kitagawa decomposition per segment i:
        # Rate Effect = mix_0 * (rate_1 - rate_0)
        # Mix Effect = (mix_1 - mix_0) * rate_0
        # Interaction = (mix_1 - mix_0) * (rate_1 - rate_0)
        merged["delta_rate"] = merged["rate_1"] - merged["rate_0"]
        merged["delta_mix"] = merged["mix_1"] - merged["mix_0"]

        merged["rate_effect"] = merged["mix_0"] * merged["delta_rate"]
        merged["mix_effect"] = merged["delta_mix"] * merged["rate_0"]
        merged["interaction_effect"] = merged["delta_mix"] * merged["delta_rate"]

        total_rate_effect = float(merged["rate_effect"].sum())
        total_mix_effect = float(merged["mix_effect"].sum())
        total_interaction = float(merged["interaction_effect"].sum())

        segment_breakdowns = []
        for segment, row in merged.iterrows():
            segment_breakdowns.append({
                "segment": str(segment),
                "rate_effect": round(float(row["rate_effect"]), 5),
                "mix_effect": round(float(row["mix_effect"]), 5),
                "rate_before": round(float(row["rate_0"]), 4),
                "rate_after": round(float(row["rate_1"]), 4),
                "mix_before": round(float(row["mix_0"]), 4),
                "mix_after": round(float(row["mix_1"]), 4),
            })

        # Sort segments by absolute total contribution
        segment_breakdowns.sort(key=lambda x: abs(x["rate_effect"] + x["mix_effect"]), reverse=True)

        # Statistical Significance & Sample-Size Power Gate (Welch's t-test on row-level unit rates)
        n_t0 = int(len(df_t0))
        n_t1 = int(len(df_t1))
        p_value: Optional[float] = None
        is_significant = False
        power_warning: Optional[str] = None

        try:
            r0 = pd.to_numeric(df_t0[numerator_col], errors="coerce") / pd.to_numeric(df_t0[denominator_col], errors="coerce").replace(0, np.nan)
            r1 = pd.to_numeric(df_t1[numerator_col], errors="coerce") / pd.to_numeric(df_t1[denominator_col], errors="coerce").replace(0, np.nan)
            r0_clean = r0.dropna().to_numpy(dtype=float)
            r1_clean = r1.dropna().to_numpy(dtype=float)
            if len(r0_clean) >= 3 and len(r1_clean) >= 3:
                from scipy.stats import ttest_ind
                _, p_raw = ttest_ind(r0_clean, r1_clean, equal_var=False)
                if np.isfinite(p_raw):
                    p_value = round(float(p_raw), 4)
        except Exception:
            p_value = None

        if n_t0 < 10 or n_t1 < 10:
            power_warning = f"Low sample power (N_t0={n_t0}, N_t1={n_t1}; recommend >=10 per period)"
        elif p_value is not None:
            is_significant = bool(p_value < 0.05)
            if not is_significant:
                power_warning = f"Variance not statistically significant at alpha=0.05 (p={p_value:.3f})"

        return {
            "overall_rate_before": round(overall_rate_0, 4),
            "overall_rate_after": round(overall_rate_1, 4),
            "total_variance": round(delta_r_total, 4),
            "total_rate_effect": round(total_rate_effect, 4),
            "total_mix_effect": round(total_mix_effect, 4),
            "total_interaction_effect": round(total_interaction, 4),
            "segments": segment_breakdowns[:8],  # Top drivers
            "primary_driver": "Mix Shift" if abs(total_mix_effect) > abs(total_rate_effect) else "Within-Segment Performance",
            "sample_size_t0": n_t0,
            "sample_size_t1": n_t1,
            "p_value": p_value,
            "is_statistically_significant": is_significant,
            "power_warning": power_warning,
        }

    @classmethod
    def adaptive_forecast(
        cls,
        series: pd.Series,
        horizon: int = 4,
        allow_negative: bool = False,
    ) -> Dict[str, Any]:
        """
        Dynamically chooses between Exponential Smoothing, Croston-like zero-inflated, or Linear trend.
        Clamps to non-negative if physical quantity.
        """
        s_clean = series.dropna().astype(float)
        n = len(s_clean)
        if n < 4:
            # Fallback to simple mean
            mean_val = float(s_clean.mean()) if n > 0 else 0.0
            return {
                "model_used": "NAIVE_MEAN",
                "forecast": [round(mean_val, 2)] * horizon,
                "confidence_lower": [round(max(0, mean_val * 0.8), 2)] * horizon,
                "confidence_upper": [round(mean_val * 1.2, 2)] * horizon,
            }

        zero_fraction = (s_clean == 0).sum() / n

        # Model A: Sparse / Zero-Inflated (Croston-like approach)
        if zero_fraction > 0.40:
            non_zero_vals = s_clean[s_clean > 0]
            avg_demand = float(non_zero_vals.mean()) if not non_zero_vals.empty else 0.0
            p_demand = 1.0 - zero_fraction
            expected_demand = avg_demand * p_demand
            forecast = [round(expected_demand, 2)] * horizon
            return {
                "model_used": "CROSTON_INTERMITTENT",
                "forecast": forecast,
                "confidence_lower": [round(max(0.0, expected_demand * 0.5), 2)] * horizon,
                "confidence_upper": [round(expected_demand * 1.5, 2)] * horizon,
            }

        # Model B: Exponential Smoothing / Holt-Winters
        try:
            if n >= 12:
                model = ExponentialSmoothing(
                    s_clean.values,
                    trend="add",
                    damped_trend=True,
                    seasonal=None,
                    initialization_method="estimated",
                ).fit()
            else:
                model = SimpleExpSmoothing(s_clean.values, initialization_method="estimated").fit()

            preds = model.forecast(horizon)
            residuals = s_clean.values - model.fittedvalues
            std_err = float(np.std(residuals)) if len(residuals) > 0 else float(s_clean.std())

            forecast_list = []
            lower_list = []
            upper_list = []

            for i, p in enumerate(preds):
                val = float(p)
                if not allow_negative:
                    val = max(0.0, val)
                margin = 1.96 * std_err * np.sqrt(i + 1)
                low = max(0.0, val - margin) if not allow_negative else val - margin
                high = val + margin

                forecast_list.append(round(val, 2))
                lower_list.append(round(low, 2))
                upper_list.append(round(high, 2))

            return {
                "model_used": "EXPONENTIAL_SMOOTHING",
                "forecast": forecast_list,
                "confidence_lower": lower_list,
                "confidence_upper": upper_list,
            }
        except Exception:
            # Fallback to linear regression
            x = np.arange(n)
            y = s_clean.values
            slope, intercept = np.polyfit(x, y, 1)

            forecast_list = []
            lower_list = []
            upper_list = []
            for step in range(1, horizon + 1):
                val = slope * (n + step - 1) + intercept
                if not allow_negative:
                    val = max(0.0, val)
                forecast_list.append(round(val, 2))
                lower_list.append(round(max(0.0, val * 0.85), 2))
                upper_list.append(round(val * 1.15, 2))

            return {
                "model_used": "LINEAR_TREND",
                "forecast": forecast_list,
                "confidence_lower": lower_list,
                "confidence_upper": upper_list,
            }

    @classmethod
    def detect_anomalies(cls, series: pd.Series, threshold_z: float = 2.5) -> List[Dict[str, Any]]:
        """
        Detects statistical anomalies using robust Modified Z-Score (Median & MAD),
        falling back to parametric Z-Score only when MAD == 0.
        """
        s_clean = series.dropna().astype(float)
        if len(s_clean) < 5:
            return []

        median = float(s_clean.median())
        mad = float((s_clean - median).abs().median())
        if mad > 1e-9:
            # 0.6745 scales MAD to match standard normal distribution sigma
            z_scores = 0.6745 * (s_clean - median) / mad
        else:
            mean = float(s_clean.mean())
            std = float(s_clean.std())
            if std == 0:
                return []
            z_scores = (s_clean - mean) / std

        anomalies = []

        for idx, z in z_scores.items():
            if abs(z) >= threshold_z:
                anomalies.append({
                    "index": str(idx),
                    "value": round(float(s_clean[idx]), 2),
                    "z_score": round(float(z), 2),
                    "direction": "SPIKE" if z > 0 else "DROP",
                })

        return anomalies

    @classmethod
    def run_group_comparison(
        cls,
        df: pd.DataFrame,
        group_col: str,
        value_col: str,
        max_groups: int = 8,
    ) -> Dict[str, Any]:
        """
        Tests whether `value_col` differs significantly across `group_col` segments.
        Uses Welch's t-test (2 groups) or one-way ANOVA (>=3 groups) and computes effect size.
        """
        if group_col not in df.columns or value_col not in df.columns:
            return {"error": "Columns not found."}

        tmp = df[[group_col, value_col]].copy()
        tmp[value_col] = pd.to_numeric(tmp[value_col], errors="coerce")
        tmp[group_col] = tmp[group_col].astype(str).str.strip()
        tmp = tmp.dropna(subset=[value_col])
        tmp = tmp[tmp[group_col] != ""]
        if tmp.empty:
            return {"error": "No valid numeric rows."}

        top_groups = tmp[group_col].value_counts().head(max_groups).index.tolist()
        tmp = tmp[tmp[group_col].isin(top_groups)]

        groups: List[np.ndarray] = []
        group_stats: List[Dict[str, Any]] = []
        for g in top_groups:
            arr = tmp.loc[tmp[group_col] == g, value_col].to_numpy(dtype=float)
            if len(arr) >= 2:
                groups.append(arr)
                group_stats.append({
                    "group": str(g),
                    "n": int(len(arr)),
                    "mean": round(float(np.mean(arr)), 4),
                    "median": round(float(np.median(arr)), 4),
                    "std": round(float(np.std(arr, ddof=1)), 4) if len(arr) > 1 else 0.0,
                })

        if len(groups) < 2:
            return {"error": "Need at least 2 groups with >=2 observations."}

        group_stats.sort(key=lambda x: x["mean"], reverse=True)
        from scipy import stats as scipy_stats

        if len(groups) == 2:
            stat_val, p_val = scipy_stats.ttest_ind(groups[0], groups[1], equal_var=False)
            test_name = "Welch's t-test"
            pooled_std = float(np.sqrt((np.var(groups[0], ddof=1) + np.var(groups[1], ddof=1)) / 2.0))
            effect_size = abs(float(np.mean(groups[0]) - np.mean(groups[1]))) / pooled_std if pooled_std > 1e-9 else 0.0
            effect_label = "Cohen's d"
        else:
            stat_val, p_val = scipy_stats.f_oneway(*groups)
            test_name = "One-way ANOVA"
            all_vals = np.concatenate(groups)
            grand_mean = float(np.mean(all_vals))
            ss_between = sum(len(g) * (float(np.mean(g)) - grand_mean) ** 2 for g in groups)
            ss_total = float(np.sum((all_vals - grand_mean) ** 2))
            effect_size = ss_between / ss_total if ss_total > 1e-9 else 0.0
            effect_label = "Eta-squared"

        p_clean = float(p_val) if np.isfinite(p_val) else 1.0
        stat_clean = float(stat_val) if np.isfinite(stat_val) else 0.0
        return {
            "group_col": group_col,
            "value_col": value_col,
            "test_name": test_name,
            "statistic": round(stat_clean, 4),
            "p_value": round(p_clean, 4),
            "is_significant": bool(p_clean < 0.05),
            "effect_label": effect_label,
            "effect_size": round(float(effect_size), 4),
            "highest_group": group_stats[0],
            "lowest_group": group_stats[-1],
            "groups": group_stats,
        }

    @classmethod
    def run_driver_regression(
        cls,
        df: pd.DataFrame,
        target_col: str,
        feature_cols: List[str],
    ) -> Dict[str, Any]:
        """
        Fits a standardized OLS linear regression to quantify numeric driver strength (R^2 & beta weights).
        """
        valid_feats = [c for c in feature_cols if c in df.columns and c != target_col]
        if target_col not in df.columns or not valid_feats:
            return {"error": "Insufficient numeric columns for driver regression."}

        work = df[[target_col] + valid_feats].apply(pd.to_numeric, errors="coerce").dropna()
        if len(work) < max(8, len(valid_feats) + 3):
            return {"error": f"Insufficient complete observations ({len(work)}) for regression."}

        y = work[target_col].to_numpy(dtype=float)
        y_std = float(np.std(y))
        if y_std < 1e-9:
            return {"error": "Target metric has zero variance."}

        usable_feats: List[str] = []
        for f in valid_feats:
            if float(work[f].std()) > 1e-9:
                usable_feats.append(f)
        if not usable_feats:
            return {"error": "Candidate features have zero variance."}

        X_raw = work[usable_feats].to_numpy(dtype=float)
        X_z = (X_raw - X_raw.mean(axis=0)) / X_raw.std(axis=0)
        y_z = (y - y.mean()) / y_std

        from sklearn.linear_model import LinearRegression

        reg = LinearRegression(fit_intercept=False).fit(X_z, y_z)
        r2 = float(reg.score(X_z, y_z))
        n_obs, p_feats = X_z.shape
        adj_r2 = 1.0 - (1.0 - r2) * (n_obs - 1) / max(1, n_obs - p_feats - 1)

        drivers = []
        for idx, feat in enumerate(usable_feats):
            beta = float(reg.coef_[idx])
            corr = float(np.corrcoef(work[feat].to_numpy(dtype=float), y)[0, 1])
            drivers.append({
                "feature": feat,
                "standardized_beta": round(beta, 4),
                "pearson_r": round(corr, 4) if np.isfinite(corr) else 0.0,
                "direction": "positive" if beta >= 0 else "negative",
            })
        drivers.sort(key=lambda d: abs(d["standardized_beta"]), reverse=True)

        return {
            "target_col": target_col,
            "n_obs": int(n_obs),
            "r_squared": round(max(0.0, min(1.0, r2)), 4),
            "adjusted_r_squared": round(max(-1.0, min(1.0, adj_r2)), 4),
            "drivers": drivers,
        }
