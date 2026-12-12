import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

PROJECTS = [
    {
        "project_id": "TST-001",
        "client": "Test Overrun",
        "region": "APAC",
        "fleet_size": 5,
        "start": "2024-01-01",
        "days": 20,
        "planned": 1000.0,
        "actual": 1120.0,
    },
    {
        "project_id": "TST-002",
        "client": "Test Underrun",
        "region": "EMEA",
        "fleet_size": 3,
        "start": "2024-01-01",
        "days": 20,
        "planned": 800.0,
        "actual": 780.0,
    },
]


def build_clean_dataset() -> pd.DataFrame:
    """Synthetic clean telemetry matching the pipeline's output schema."""
    rows = []
    for project in PROJECTS:
        start = pd.Timestamp(project["start"])
        total_planned = project["planned"] * project["days"]
        cum_planned = cum_actual = 0.0

        for offset in range(project["days"]):
            current = start + pd.Timedelta(days=offset)
            planned = project["planned"]
            actual = project["actual"]
            cum_planned += planned
            cum_actual += actual

            rows.append({
                "date": current.strftime("%Y-%m-%d"),
                "project_id": project["project_id"],
                "client": project["client"],
                "region": project["region"],
                "fleet_size": project["fleet_size"],
                "deployment_status": "Site Installation",
                "planned_daily_spend_usd": planned,
                "actual_daily_spend_usd": actual,
                "hw_cost_actual_usd": actual * 0.6,
                "hw_cost_planned_usd": planned * 0.6,
                "labor_hours": 40.0,
                "shipping_delay_days": 0,
                "cumulative_planned_usd": round(cum_planned, 2),
                "cumulative_actual_usd": round(cum_actual, 2),
                "is_spike_day": False,
                "month": current.strftime("%Y-%m"),
                "week": int(current.isocalendar().week),
                "day_of_week": current.day_name(),
                "is_weekend": current.weekday() >= 5,
                "daily_spend_variance_usd": round(actual - planned, 2),
                "project_start_date": project["start"],
                "project_end_date": (start + pd.Timedelta(days=project["days"] - 1)).strftime("%Y-%m-%d"),
                "total_planned_usd": round(total_planned, 2),
                "days_elapsed": offset + 1,
                "project_duration_days": project["days"],
                "pct_timeline_elapsed": round((offset + 1) / project["days"], 4),
            })
    return pd.DataFrame(rows)


@pytest.fixture(scope="session")
def clean_dataset() -> pd.DataFrame:
    return build_clean_dataset()


@pytest.fixture(scope="session")
def clean_csv(tmp_path_factory, clean_dataset) -> Path:
    path = tmp_path_factory.mktemp("pmo") / "clean_telemetry.csv"
    clean_dataset.to_csv(path, index=False, lineterminator="\n")
    return path


@pytest.fixture(scope="session")
def warehouse(clean_csv, tmp_path_factory) -> Path:
    from db import build_database

    path = tmp_path_factory.mktemp("warehouse") / "pmo.db"
    build_database(clean_path=clean_csv, db_path=path, validate=True)
    return path


@pytest.fixture
def fresh_db(clean_csv, tmp_path):
    from db import build_database

    def _build(critical: float = 0.10, warning: float = 0.05) -> Path:
        path = tmp_path / "fresh.db"
        build_database(clean_path=clean_csv, db_path=path,
                       critical=critical, warning=warning, validate=False)
        return path

    return _build
