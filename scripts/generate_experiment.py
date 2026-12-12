"""
Synthetic matched-pair promotion experiment.

120 stores: 50 matched pairs (one treatment, one control), plus 20
spillover-only stores. Ten spillover stores sit near a treated store and
ten are far controls, which lets the analysis separate direct lift from
cannibalization.

The pre-period is 8 weeks and the test period is 8 weeks. Store-level
baselines, weekly noise, format-level lift and a nearby-store drag are all
generated from a seeded RNG so every run is reproducible.
"""

import argparse
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from config import load_config

BASE_DIR = Path(__file__).resolve().parent.parent
STORES_PATH = BASE_DIR / "data" / "experiment_stores.csv"
WEEKLY_PATH = BASE_DIR / "data" / "experiment_weekly.csv"

FORMATS = ["Urban", "Suburban", "Outlet"]
FORMAT_LIFT = {"Urban": 0.010, "Suburban": 0.000, "Outlet": -0.020}
REGIONS = ["North", "South", "East", "West"]

STORE_FACTOR_SIGMA = 0.03
WEEKLY_NOISE_SIGMA = 0.055
TREATMENT_HETEROGENEITY = 0.012


def _new_store(store_id: str, role: str, pair_id: str | None,
               region: str, store_format: str, baseline: float,
               nearby_treatment_id: str | None = None) -> dict:
    return {
        "store_id": store_id,
        "pair_id": pair_id,
        "role": role,
        "store_format": store_format,
        "region": region,
        "size_sqft": int(np.clip(baseline / 55, 900, 9000)),
        "baseline_weekly_revenue": round(float(baseline), 2),
        "nearby_treatment_id": nearby_treatment_id,
    }


def build_stores(config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (stores, internal store parameters for weekly generation)."""
    rng = np.random.default_rng(int(config.get("seed", 42)))
    pairs = int(config["pairs"])
    spillover = int(config["spillover_stores"])
    base_lift = float(config["base_lift"])

    stores: list[dict] = []
    params: list[dict] = []
    store_no = 0
    treatment_ids: list[str] = []

    for pair_no in range(1, pairs + 1):
        pair_id = f"PAIR-{pair_no:03d}"
        region = str(rng.choice(REGIONS))
        store_format = str(rng.choice(FORMATS))

        baseline = float(rng.lognormal(mean=np.log(120_000), sigma=0.35))
        baseline = float(np.clip(baseline, 30_000, 400_000))
        control_baseline = baseline * float(rng.uniform(0.92, 1.08))

        treatment_id = f"STR-{store_no + 1:03d}"
        control_id = f"STR-{store_no + 2:03d}"
        store_no += 2

        effect = (
            base_lift
            + FORMAT_LIFT[store_format]
            + float(rng.normal(0, TREATMENT_HETEROGENEITY))
        )

        stores.append(_new_store(
            treatment_id, "treatment", pair_id, region, store_format, baseline))
        stores.append(_new_store(
            control_id, "control", pair_id, region, store_format, control_baseline))
        treatment_ids.append(treatment_id)

        params.append({"store_id": treatment_id, "store_factor": 1 + rng.normal(0, STORE_FACTOR_SIGMA)})
        params.append({
            "store_id": control_id,
            "store_factor": 1 + rng.normal(0, STORE_FACTOR_SIGMA),
        })
        # Attach the effect to the treatment parameter row.
        params[-2]["treatment_effect"] = float(np.clip(effect, 0.01, 0.20))

    half = spillover // 2
    for index in range(spillover):
        role = "spillover_near" if index < half else "spillover_far"
        region = str(rng.choice(REGIONS))
        store_format = str(rng.choice(FORMATS))
        baseline = float(rng.lognormal(mean=np.log(115_000), sigma=0.38))
        baseline = float(np.clip(baseline, 30_000, 400_000))
        store_id = f"STR-{store_no + 1:03d}"
        store_no += 1

        nearby = str(rng.choice(treatment_ids)) if role == "spillover_near" else None
        stores.append(_new_store(
            store_id, role, None, region, store_format, baseline, nearby))
        params.append({"store_id": store_id, "store_factor": 1 + rng.normal(0, STORE_FACTOR_SIGMA)})

    frame = pd.DataFrame(stores)
    params_frame = pd.DataFrame(params)
    return frame, params_frame


def build_weekly(stores: pd.DataFrame, params: pd.DataFrame,
                 config: dict) -> pd.DataFrame:
    rng = np.random.default_rng(int(config.get("seed", 42)) + 1)
    pre_weeks = int(config["pre_weeks"])
    test_weeks = int(config["test_weeks"])
    total_weeks = pre_weeks + test_weeks
    start = datetime.strptime(str(config["start_date"]), "%Y-%m-%d")
    cannibalization = float(config["cannibalization"])

    merged = stores.merge(params, on="store_id", how="left")
    rows = []

    for store in merged.itertuples(index=False):
        effect = getattr(store, "treatment_effect", np.nan)
        for week in range(total_weeks):
            phase = "pre" if week < pre_weeks else "test"
            seasonality = 1 + 0.03 * np.sin(2 * np.pi * week / 52) + 0.001 * week
            noise = float(rng.normal(0, WEEKLY_NOISE_SIGMA))

            multiplier = 1.0
            if store.role == "treatment" and phase == "test" and not np.isnan(effect):
                multiplier *= 1 + effect
            if store.role == "spillover_near" and phase == "test":
                multiplier *= 1 + cannibalization

            revenue = (
                store.baseline_weekly_revenue
                * store.store_factor
                * seasonality
                * (1 + noise)
                * multiplier
            )
            revenue = max(0.0, revenue)
            ticket = max(20.0, float(rng.normal(85, 8)))
            transactions = int(round(revenue / ticket))

            week_start = start + timedelta(days=7 * week)
            rows.append({
                "store_id": store.store_id,
                "week_start": week_start.strftime("%Y-%m-%d"),
                "week_no": week + 1,
                "phase": phase,
                "revenue_usd": round(revenue, 2),
                "transactions": transactions,
            })

    return pd.DataFrame(rows)


def generate_experiment(config: dict | None = None,
                        stores_path: str | Path = STORES_PATH,
                        weekly_path: str | Path = WEEKLY_PATH) -> tuple[pd.DataFrame, pd.DataFrame]:
    cfg = config or load_config()
    experiment_cfg = cfg["experiment"]

    stores, params = build_stores(experiment_cfg)
    weekly = build_weekly(stores, params, experiment_cfg)

    stores_path = Path(stores_path)
    weekly_path = Path(weekly_path)
    stores_path.parent.mkdir(parents=True, exist_ok=True)

    output_columns = [
        "store_id", "pair_id", "role", "store_format", "region",
        "size_sqft", "baseline_weekly_revenue", "nearby_treatment_id",
    ]
    stores[output_columns].to_csv(stores_path, index=False, lineterminator="\n")
    weekly.to_csv(weekly_path, index=False, lineterminator="\n")

    print("=" * 65)
    print("  Promotion Experiment Simulation")
    print("=" * 65)
    print(f"  Stores    : {len(stores)} "
          f"({int((stores['role'] == 'treatment').sum())} treatment, "
          f"{int((stores['role'] == 'control').sum())} pair controls, "
          f"{int(stores['role'].str.startswith('spillover').sum())} spillover)")
    print(f"  Weeks     : {experiment_cfg['pre_weeks']} pre + {experiment_cfg['test_weeks']} test")
    print(f"  Rows      : {len(weekly):,}")
    print(f"  Saved     : {stores_path}")
    print(f"              {weekly_path}")
    print("=" * 65)
    return stores, weekly


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", metavar="PATH", help="YAML config file")
    args = parser.parse_args()

    generate_experiment(load_config(args.config))


if __name__ == "__main__":
    main()
