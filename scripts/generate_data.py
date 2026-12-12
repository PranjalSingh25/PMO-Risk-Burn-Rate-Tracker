import pandas as pd
import numpy as np
import random
import os
from pathlib import Path
from datetime import datetime, timedelta

RANDOM_SEED = 42
np.random.seed(RANDOM_SEED)
random.seed(RANDOM_SEED)

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = BASE_DIR / "data" / "raw_telemetry.csv"

PROJECTS = [
    {
        "project_id": "AMR-001",
        "client":     "Ford Motor - Michigan Facility",
        "start_date": "2024-01-15",
        "end_date":   "2024-07-31",
        "planned_daily_budget": 4200,
        "fleet_size": 12,
        "region": "North America",
    },
    {
        "project_id": "AMR-002",
        "client":     "Coca-Cola - Atlanta Warehouse",
        "start_date": "2024-02-01",
        "end_date":   "2024-08-15",
        "planned_daily_budget": 3800,
        "fleet_size": 8,
        "region": "North America",
    },
    {
        "project_id": "AMR-003",
        "client":     "DHL - Singapore Hub",
        "start_date": "2024-03-10",
        "end_date":   "2024-09-30",
        "planned_daily_budget": 5100,
        "fleet_size": 20,
        "region": "APAC",
    },
    {
        "project_id": "AMR-004",
        "client":     "Bosch - Stuttgart Plant",
        "start_date": "2024-01-20",
        "end_date":   "2024-06-30",
        "planned_daily_budget": 4700,
        "fleet_size": 15,
        "region": "EMEA",
    },
    {
        "project_id": "AMR-005",
        "client":     "Amazon - Dallas FC",
        "start_date": "2024-04-01",
        "end_date":   "2024-10-15",
        "planned_daily_budget": 6200,
        "fleet_size": 30,
        "region": "North America",
    },
    {
        "project_id": "AMR-006",
        "client":     "Unilever - Rotterdam DC",
        "start_date": "2024-02-15",
        "end_date":   "2024-08-31",
        "planned_daily_budget": 3500,
        "fleet_size": 10,
        "region": "EMEA",
    },
    {
        "project_id": "AMR-007",
        "client":     "Foxconn - Shenzhen Assembly",
        "start_date": "2024-05-01",
        "end_date":   "2024-12-31",
        "planned_daily_budget": 5800,
        "fleet_size": 25,
        "region": "APAC",
    },
]

DEPLOYMENT_STATUSES = [
    "Planning", "Hardware Procurement", "Staging & Config",
    "Site Installation", "UAT", "Go-Live", "Monitoring", "Closed"
]

STATUS_PROGRESSION = {
    0.00: "Planning",
    0.10: "Hardware Procurement",
    0.25: "Staging & Config",
    0.40: "Site Installation",
    0.65: "UAT",
    0.80: "Go-Live",
    0.90: "Monitoring",
    1.00: "Closed",
}


def get_status(progress: float) -> str:
    for threshold, status in sorted(STATUS_PROGRESSION.items(), reverse=True):
        if progress >= threshold:
            return status
    return "Planning"


def generate_project_rows(project: dict) -> list[dict]:
    rows = []
    start = datetime.strptime(project["start_date"], "%Y-%m-%d")
    end   = datetime.strptime(project["end_date"],   "%Y-%m-%d")
    total_days = (end - start).days
    planned_daily = project["planned_daily_budget"]

    # Optional knobs used by the historical portfolio generator. Defaults
    # reproduce the original live-project simulation exactly.
    actual_mean = float(project.get("actual_mean", 1.02))
    spike_rate = float(project.get("spike_rate", 1 / 30))

    spike_count = min(total_days - 1, max(3, int(total_days * spike_rate)))
    null_count = min(total_days - 1, max(5, total_days // 25))
    spike_days = set(random.sample(range(total_days), k=spike_count))
    null_days  = set(random.sample(range(total_days), k=null_count))

    cumulative_actual = 0.0
    cumulative_planned = 0.0

    for day_offset in range(total_days):
        current_date = start + timedelta(days=day_offset)
        progress     = day_offset / total_days
        status       = get_status(progress)

        planned_spend_today = planned_daily * np.random.normal(1.0, 0.05)

        actual_spend_today = planned_daily * np.random.normal(actual_mean, 0.08)

        if day_offset in spike_days:
            actual_spend_today *= np.random.uniform(1.15, 1.45)

        hw_actual  = actual_spend_today  * np.random.uniform(0.55, 0.70)
        hw_planned = planned_spend_today * 0.60

        labor_hours = project["fleet_size"] * np.random.uniform(8, 12)

        if day_offset in spike_days and "Hardware Procurement" in status:
            shipping_delay = int(np.random.choice([3, 5, 7, 10, 14]))
        else:
            shipping_delay = int(np.random.choice([0, 0, 0, 1, 2], p=[0.75, 0.10, 0.07, 0.05, 0.03]))

        cumulative_actual  += actual_spend_today
        cumulative_planned += planned_spend_today

        row = {
            "date":                    current_date.strftime("%Y-%m-%d"),
            "project_id":              project["project_id"],
            "client":                  project["client"],
            "region":                  project["region"],
            "fleet_size":              project["fleet_size"],
            "deployment_status":       status,
            "planned_daily_spend_usd": round(planned_spend_today, 2),
            "actual_daily_spend_usd":  round(actual_spend_today,  2),
            "hw_cost_actual_usd":      round(hw_actual,  2),
            "hw_cost_planned_usd":     round(hw_planned, 2),
            "labor_hours":             round(labor_hours, 1),
            "shipping_delay_days":     shipping_delay,
            "cumulative_planned_usd":  round(cumulative_planned, 2),
            "cumulative_actual_usd":   round(cumulative_actual,  2),
            "is_spike_day":            day_offset in spike_days,
        }

        if day_offset in null_days:
            dirty_field = random.choice([
                "actual_daily_spend_usd",
                "labor_hours",
                "shipping_delay_days",
                "hw_cost_actual_usd",
            ])
            row[dirty_field] = None

        rows.append(row)

    return rows


def main(config: dict | None = None, output_path: str | Path | None = None):
    print("=" * 60)
    print("  Phase 1: Data Simulation")
    print("=" * 60)

    # Re-seed on every run so repeated builds are identical.
    np.random.seed(RANDOM_SEED)
    random.seed(RANDOM_SEED)

    projects = config["projects"] if config else PROJECTS
    out_path = Path(output_path) if output_path else OUTPUT_PATH

    all_rows = []
    for project in projects:
        rows = generate_project_rows(project)
        all_rows.extend(rows)
        print(f"  {project['project_id']} ({project['client']}) -> {len(rows):,} rows")

    df = pd.DataFrame(all_rows)

    df = df.sample(frac=1, random_state=RANDOM_SEED).reset_index(drop=True)

    os.makedirs(str(out_path.parent), exist_ok=True)
    df.to_csv(str(out_path), index=False)

    print(f"\n  Total rows  : {len(df):,}")
    print(f"  Projects    : {df['project_id'].nunique()}")
    print(f"  Nulls       : {df.isnull().sum().sum()}")
    print(f"  Spike days  : {df['is_spike_day'].sum()}")
    print(f"\n  Saved -> {out_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()
