"""
Synthetic history for the overrun-risk model.

The live portfolio only has seven projects, which is far too few to train
a classifier. This module simulates a larger historical portfolio with the
same data-generating process used for the live deployments, varying the
cost profile and spike frequency so that some projects breach the critical
threshold and others do not.

The output is a normal clean telemetry CSV, so the existing warehouse
builder and SQL views can be reused unchanged.
"""

import argparse
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from config import load_config
from generate_data import generate_project_rows
from pipeline import (
    clean_dataframe,
    enrich,
    recalculate_cumulative,
    validate_and_save,
)

BASE_DIR = Path(__file__).resolve().parent.parent
HISTORY_RAW_PATH = BASE_DIR / "data" / "historical_raw.csv"
HISTORY_CLEAN_PATH = BASE_DIR / "data" / "historical_clean.csv"

REGIONS = ["North America", "EMEA", "APAC"]


def build_projects(count: int, seed: int) -> list[dict]:
    """Create a varied portfolio of historical deployment projects."""
    rng = np.random.default_rng(seed)
    projects = []

    for index in range(1, count + 1):
        duration = int(rng.integers(120, 261))
        start = datetime(2023, 1, 1) + timedelta(days=int(rng.integers(0, 500)))
        end = start + timedelta(days=duration)

        projects.append({
            "project_id": f"HST-{index:03d}",
            "client": f"Historical Client {index:03d}",
            "region": str(rng.choice(REGIONS)),
            "fleet_size": int(rng.integers(5, 36)),
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date": end.strftime("%Y-%m-%d"),
            "planned_daily_budget": float(rng.integers(2500, 7001)),
            # Keep the training population close to the live cost profile;
            # spike frequency supplies most of the outcome variation.
            "actual_mean": float(np.clip(rng.normal(1.02, 0.015), 0.98, 1.08)),
            "spike_rate": float(rng.uniform(0.010, 0.070)),
        })

    return projects


def generate_history(config: dict | None = None,
                     raw_path: str | Path = HISTORY_RAW_PATH,
                     clean_path: str | Path = HISTORY_CLEAN_PATH) -> pd.DataFrame:
    cfg = config or load_config()
    model_cfg = cfg.get("model", {})
    count = int(model_cfg.get("history_projects", 120))
    seed = int(model_cfg.get("seed", 7))

    print("=" * 65)
    print("  Historical Portfolio Simulation")
    print("=" * 65)
    print(f"  Projects : {count}")
    print(f"  Seed     : {seed}")

    random.seed(seed)
    np.random.seed(seed)

    projects = build_projects(count, seed)
    rows = []
    for project in projects:
        rows.extend(generate_project_rows(project))

    raw = pd.DataFrame(rows)
    raw = raw.sample(frac=1, random_state=seed).reset_index(drop=True)

    raw_path = Path(raw_path)
    clean_path = Path(clean_path)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw.to_csv(raw_path, index=False, lineterminator="\n")

    clean = clean_dataframe(raw.copy())
    clean = recalculate_cumulative(clean)
    clean = enrich(clean)
    clean = validate_and_save(clean, clean_path)

    print(f"\n  Rows     : {len(clean):,}")
    print(f"  Projects : {clean['project_id'].nunique()}")
    print(f"  Saved    : {clean_path}")
    print("=" * 65)
    return clean


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", metavar="PATH", help="YAML config file")
    args = parser.parse_args()

    generate_history(load_config(args.config))


if __name__ == "__main__":
    main()
