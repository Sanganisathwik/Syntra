"""
Chart Snapshot Validation & Headless PNG Rendering for Verified (SYNTRA).

Supports two complementary visual paths for PDF reports:
1. Client-captured high-DPI ECharts PNGs (`data:image/png;base64,...`) validated cleanly.
2. Deterministic headless `matplotlib` (`Agg` backend) PNG rendering from `ChartSpec` dicts
   when exports or scheduled emails run without a browser.
"""

from __future__ import annotations

import base64
import io
from typing import Any, Dict, List, Optional


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_MAX_CHART_BYTES = 4 * 1024 * 1024  # 4 MB per chart
_MAX_CHARTS = 6

_PALETTE = ["#0F766E", "#334155", "#64748B", "#0284C7", "#94A3B8", "#D97706"]


def decode_validated_chart_images(raw_items: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Validates client-captured ECharts PNG Data URLs strictly by checking base64 decoding
    and PNG magic header bytes before embedding into PDF reports.
    """
    if not raw_items:
        return []
    out: List[Dict[str, Any]] = []
    for item in raw_items[:_MAX_CHARTS]:
        if not isinstance(item, dict):
            continue
        data_url = str(item.get("data_url") or "").strip()
        if not data_url:
            continue
        b64_part = data_url.split(",", 1)[1] if data_url.startswith("data:image/png;base64,") else data_url
        try:
            img_bytes = base64.b64decode(b64_part, validate=True)
        except Exception:
            continue
        if len(img_bytes) > _MAX_CHART_BYTES or not img_bytes.startswith(_PNG_MAGIC):
            continue
        out.append(
            {
                "chart_id": str(item.get("chart_id") or f"chart_{len(out) + 1}"),
                "title": str(item.get("title") or "Verified Visual"),
                "subtitle": str(item.get("subtitle") or ""),
                "png_bytes": img_bytes,
            }
        )
    return out


def _infer_format_type(spec: Dict[str, Any]) -> str:
    fmt = str(spec.get("format_type") or "").upper()
    if fmt in ("CURRENCY", "PERCENTAGE"):
        return fmt
    blob = f"{spec.get('title', '')} {spec.get('y_label', '')} {spec.get('metric_col', '')}".lower()
    if any(k in blob for k in ("%", "pct", "rate", "margin", "ratio", "share")):
        if "growth" in blob or "%" in blob or "pct" in blob or "margin" in blob:
            return "PERCENTAGE"
    if any(k in blob for k in ("revenue", "sales", "amount", "price", "cost", "profit", "spend", "aov", "$")):
        return "CURRENCY"
    return "NUMBER"


def _compact_format(val: float, fmt_type: str = "NUMBER") -> str:
    try:
        v = float(val)
    except Exception:
        return str(val)
    if v != v:  # NaN
        return ""
    if fmt_type == "PERCENTAGE":
        return f"{v:.1f}%" if abs(v) < 100 else f"{v:.0f}%"
    prefix = "$" if fmt_type == "CURRENCY" else ""
    sign = "-" if v < 0 else ""
    av = abs(v)
    if av >= 1_000_000_000:
        s = f"{av / 1_000_000_000:.2f}".rstrip("0").rstrip(".")
        return f"{sign}{prefix}{s}B"
    if av >= 1_000_000:
        fmt_str = f"{av / 1_000_000:.2f}" if av < 10_000_000 else f"{av / 1_000_000:.1f}"
        s = fmt_str.rstrip("0").rstrip(".")
        return f"{sign}{prefix}{s}M"
    if av >= 1_000:
        s = f"{av / 1_000:.0f}" if av >= 10_000 else f"{av / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{sign}{prefix}{s}K"
    if av == 0:
        return f"{prefix}0"
    if av < 10 and av != int(av):
        return f"{sign}{prefix}{av:.1f}"
    return f"{sign}{prefix}{int(round(av)):,}"


def _render_single_chart_png(spec: Dict[str, Any]) -> Optional[bytes]:
    """Renders a clean headless PNG for a single ChartSpec dict via Matplotlib Agg."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter
    except Exception:
        return None

    chart_type = str(spec.get("chart_type") or "")
    categories = [str(c) for c in (spec.get("categories") or [])]
    series = spec.get("series") or []
    if not series:
        return None
    fmt_type = _infer_format_type(spec)

    fig, ax = plt.subplots(figsize=(5.6, 3.1), dpi=170)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    try:
        if chart_type == "trajectory_forecast":
            actual = next(
                (s for s in series if str(s.get("name", "")).startswith("Actual")),
                series[0],
            )
            forecast = next(
                (s for s in series if str(s.get("name", "")).startswith("Forecast")),
                None,
            )
            band_upper = next(
                (s for s in series if s.get("type") == "band_upper" or "upper" in str(s.get("name", "")).lower()),
                None,
            )
            band_lower = next(
                (s for s in series if s.get("type") == "band_lower" or "lower" in str(s.get("name", "")).lower()),
                None,
            )
            x_idx = list(range(len(categories)))
            y_actual = [
                float(v) if isinstance(v, (int, float)) else float("nan")
                for v in (actual.get("data") or [])
            ]
            ax.plot(x_idx, y_actual, color="#0F766E", linewidth=2.2, label="Actual")
            if band_upper and band_lower:
                y_up = [float(v) if isinstance(v, (int, float)) else float("nan") for v in (band_upper.get("data") or [])]
                y_lo = [float(v) if isinstance(v, (int, float)) else float("nan") for v in (band_lower.get("data") or [])]
                n_pts = min(len(x_idx), len(y_up), len(y_lo))
                if n_pts > 1:
                    ax.fill_between(
                        x_idx[:n_pts],
                        y_lo[:n_pts],
                        y_up[:n_pts],
                        color="#0284C7",
                        alpha=0.14,
                        label="95% CI",
                    )
            if forecast:
                y_fc = [
                    float(v) if isinstance(v, (int, float)) else float("nan")
                    for v in (forecast.get("data") or [])
                ]
                fc_label = str(forecast.get("name") or "Forecast")[:24]
                ax.plot(x_idx, y_fc, color="#0284C7", linestyle="--", linewidth=2.0, label=fc_label)
            step = max(1, len(categories) // 6)
            ax.set_xticks(x_idx[::step])
            ax.set_xticklabels([categories[i][:10] for i in x_idx[::step]], fontsize=7.5, color="#475569")
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: _compact_format(v, fmt_type)))
            ax.tick_params(axis="y", labelsize=7.5, colors="#475569")
            ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")
            ax.legend(frameon=False, fontsize=7.5, loc="upper left")

        elif chart_type == "donut":
            raw_items = series[0].get("data") or []
            labels: List[str] = []
            vals: List[float] = []
            for entry in raw_items[:6]:
                if isinstance(entry, dict) and "name" in entry:
                    v = float(entry.get("value") or 0.0)
                    if v > 0:
                        labels.append(str(entry["name"])[:20])
                        vals.append(v)
            if not vals:
                plt.close(fig)
                return None
            total_v = sum(vals) or 1.0
            colors_used = _PALETTE[: len(vals)]
            wedges, _texts, autotexts = ax.pie(
                vals,
                labels=None,
                colors=colors_used,
                autopct=lambda pct: f"{pct:.1f}%" if pct >= 6.0 else "",
                pctdistance=0.77,
                startangle=90,
                wedgeprops={"width": 0.44, "edgecolor": "white", "linewidth": 1.6},
                textprops={"fontsize": 7.5, "fontweight": "bold", "color": "#FFFFFF"},
            )
            for idx_w, at in enumerate(autotexts):
                # Darker text on the lighter grey/coral tail colors if needed
                at.set_color("#0F172A" if colors_used[idx_w] in ("#94A3B8", "#D97706") else "#FFFFFF")
            ax.axis("equal")
            legend_labels = [
                f"{lbl} ({(val / total_v) * 100:.1f}% · {_compact_format(val, fmt_type)})"
                for lbl, val in zip(labels, vals)
            ]
            ax.legend(
                wedges,
                legend_labels,
                loc="center left",
                bbox_to_anchor=(0.94, 0.5),
                frameon=False,
                fontsize=7.2,
                labelcolor="#1E293B",
            )

        elif chart_type in ("comparative_bar", "pareto_bar", "hourly_bar"):
            usable_series = [s for s in series if (s.get("data") or [])][:2]
            if not usable_series or not categories:
                plt.close(fig)
                return None

            top_cats = categories[:8]
            n_cats = len(top_cats)
            labs = [c[:20] for c in top_cats][::-1]
            y_pos = list(range(n_cats))

            if len(usable_series) == 1:
                raw_vals = [
                    float(v["value"]) if isinstance(v, dict) and "value" in v else float(v or 0.0)
                    for v in (usable_series[0].get("data") or [])[:n_cats]
                ]
                vals = raw_vals[::-1]
                bar_colors = ["#0F766E" if i == len(vals) - 1 else "#64748B" for i in range(len(vals))]
                bars = ax.barh(y_pos, vals, color=bar_colors, height=0.62)
                max_v = max([abs(v) for v in vals] + [1.0])
                ax.set_xlim(0, max_v * 1.22)
                for bar, val in zip(bars, vals):
                    ax.text(
                        bar.get_width() + max_v * 0.015,
                        bar.get_y() + bar.get_height() / 2,
                        _compact_format(val, fmt_type),
                        va="center",
                        ha="left",
                        fontsize=7.0,
                        color="#334155",
                    )
            else:
                bar_h = 0.36
                offsets = [-bar_h / 2, bar_h / 2]
                s_colors = ["#0F766E", "#0284C7"]
                max_v = 1.0
                for s_idx, s_obj in enumerate(usable_series):
                    raw_vals = [
                        float(v["value"]) if isinstance(v, dict) and "value" in v else float(v or 0.0)
                        for v in (s_obj.get("data") or [])[:n_cats]
                    ]
                    vals = raw_vals[::-1]
                    max_v = max(max_v, max([abs(v) for v in vals] + [1.0]))
                    ax.barh(
                        [y + offsets[s_idx] for y in y_pos],
                        vals,
                        height=bar_h * 0.92,
                        color=s_colors[s_idx],
                        label=str(s_obj.get("name") or f"Series {s_idx + 1}")[:18],
                    )
                ax.set_xlim(0, max_v * 1.16)
                ax.legend(frameon=False, fontsize=7.5, loc="lower right")

            ax.set_yticks(y_pos)
            ax.set_yticklabels(labs, fontsize=7.5, color="#1E293B")
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: _compact_format(v, fmt_type)))
            ax.tick_params(axis="x", labelsize=7.5, colors="#475569")
            ax.grid(axis="x", linestyle="--", alpha=0.35, color="#CBD5E1")

        else:
            plt.close(fig)
            return None

        for spine in ("top", "right"):
            if spine in ax.spines:
                ax.spines[spine].set_visible(False)
        for spine in ("bottom", "left"):
            if spine in ax.spines:
                ax.spines[spine].set_color("#CBD5E1")

        fig.tight_layout(pad=0.6)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=170, facecolor="#FFFFFF", bbox_inches="tight")
        buf.seek(0)
        return buf.read()
    except Exception:
        return None
    finally:
        plt.close(fig)


def render_headless_charts_from_specs(charts: Optional[List[Any]], limit: int = 4) -> List[Dict[str, Any]]:
    """
    Produces fallback PNG chart snapshots from `DashboardSpec.charts` when PDF export runs
    without browser-side ECharts captures (e.g., background scheduled email briefs).
    """
    if not charts:
        return []
    priority_order = ("trajectory_forecast", "comparative_bar", "donut", "pareto_bar")
    normalized: List[Dict[str, Any]] = []
    for c in charts:
        d = c.model_dump() if hasattr(c, "model_dump") else dict(c)
        normalized.append(d)

    ordered = sorted(
        normalized,
        key=lambda x: priority_order.index(x["chart_type"]) if x.get("chart_type") in priority_order else 99,
    )

    out: List[Dict[str, Any]] = []
    seen_dim_metric: set = set()
    for spec in ordered:
        if len(out) >= limit:
            break
        ctype = str(spec.get("chart_type") or "")
        dim_col = str(spec.get("dimension_col") or "")
        met_col = str(spec.get("metric_col") or "")
        if ctype != "trajectory_forecast" and dim_col:
            sig = (dim_col.lower(), met_col.lower())
            if sig in seen_dim_metric:
                continue
            seen_dim_metric.add(sig)
        png = _render_single_chart_png(spec)
        if png:
            out.append(
                {
                    "chart_id": str(spec.get("chart_id") or f"headless_{len(out) + 1}"),
                    "title": str(spec.get("title") or "Chart"),
                    "subtitle": str(spec.get("subtitle") or ""),
                    "png_bytes": png,
                }
            )
    return out
