"""
Reproducible SYNTRA Pipeline Performance Benchmark (10k, 50k, 100k rows).
Measures wall time and peak Python heap allocation (`tracemalloc`) for full
Spatial Ingestion -> TypeFingerprinter -> KPIEngine -> Investigation -> DashboardSpec.
"""

import time
import tracemalloc
import numpy as np
import pandas as pd

from core.orchestrator import Orchestrator
from core.visual_grammar import VisualGrammarEngine
from ingestion.sheet_loader import SheetLoader


def make_synthetic_orders(n_rows: int) -> dict:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2024-01-01", periods=180, freq="D").strftime("%Y-%m-%d")
    df = pd.DataFrame({
        "order_id": [f"ORD-{i}" for i in range(n_rows)],
        "order_date": rng.choice(dates, size=n_rows),
        "region": rng.choice(["North America", "EMEA", "APAC", "LATAM"], size=n_rows),
        "category": rng.choice(["Enterprise", "Analytics", "Cloud Sync", "Support"], size=n_rows),
        "units": rng.integers(1, 15, size=n_rows),
        "unit_price": rng.uniform(50.0, 600.0, size=n_rows).round(2),
    })
    df["revenue_usd"] = (df["units"] * df["unit_price"]).round(2)
    df["cost_usd"] = (df["revenue_usd"] * 0.42).round(2)
    return SheetLoader.load_from_dataframe_dict({"Orders": df})


def run_benchmark(sizes=(10_000, 50_000, 100_000)):
    print(f"{'Rows':>10} | {'Ingest+Analyze (s)':>18} | {'Build Spec (s)':>14} | {'Peak Alloc (MB)':>15}")
    print("-" * 66)
    for n in sizes:
        tabs = make_synthetic_orders(n)
        tracemalloc.start()
        t0 = time.perf_counter()
        sess = Orchestrator.ingest_and_analyze(tabs)
        t1 = time.perf_counter()
        _spec = VisualGrammarEngine.build_dashboard_spec(sess)
        t2 = time.perf_counter()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(f"{n:>10,} | {t1 - t0:>18.3f} | {t2 - t1:>14.3f} | {peak / (1024 * 1024):>15.2f}")


if __name__ == "__main__":
    run_benchmark()
