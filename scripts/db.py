"""
Phase 3a: SQLite warehouse loader.

Builds data/pmo.db from the clean telemetry CSV:
  dim_projects + dim_date -> fact_daily_telemetry
  dim_alert_log and kpi_project_snapshot are written by SQL
  from the analytical views in sql/02_views.sql.

Every build is validated against an independent pandas
re-implementation of the original burn-rate math, so the SQL
layer cannot silently drift from the baseline numbers.
"""

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
CLEAN_PATH = BASE_DIR / "data" / "clean_telemetry.csv"
DB_PATH = BASE_DIR / "data" / "pmo.db"
SQL_DIR = BASE_DIR / "sql"

# Defaults mirror the Python constants in alerts.py; callers may override.
CRITICAL_THRESHOLD = 0.10
WARNING_THRESHOLD = 0.05


# ------------------------------------------------------------------
#  Connection helpers
# ------------------------------------------------------------------

def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def query_df(conn: sqlite3.Connection, sql: str, params=None) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn, params=params)


def _run_sql_file(conn: sqlite3.Connection, path: Path) -> None:
    conn.executescript(path.read_text(encoding="utf-8"))


def _python_rows(df: pd.DataFrame, columns: list[str]) -> list[tuple]:
    """Convert numpy scalars to native Python types for sqlite3 binding."""
    rows = []
    for record in df[columns].itertuples(index=False, name=None):
        rows.append(tuple(v.item() if hasattr(v, "item") else v for v in record))
    return rows


def _insert(conn: sqlite3.Connection, table: str, df: pd.DataFrame, columns: list[str]) -> None:
    placeholders = ", ".join(["?"] * len(columns))
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        _python_rows(df, columns),
    )


# ------------------------------------------------------------------
#  ETL into the star schema
# ------------------------------------------------------------------

def _build_dimensions(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    projects = (
        df.groupby("project_id", as_index=False)
        .agg(
            client=("client", "first"),
            region=("region", "first"),
            fleet_size=("fleet_size", "first"),
            start_date=("date", "min"),
            end_date=("date", "max"),
            total_planned_usd=("planned_daily_spend_usd", "sum"),
        )
    )
    projects["total_planned_usd"] = projects["total_planned_usd"].round(2)

    dates = (
        df[["date", "month", "week", "day_of_week", "is_weekend"]]
        .drop_duplicates(subset=["date"])
        .rename(columns={"date": "date_key", "week": "iso_week"})
    )
    dates["year"] = dates["date_key"].str.slice(0, 4).astype(int)
    dates["is_weekend"] = dates["is_weekend"].astype(int)
    dates = dates[["date_key", "year", "month", "iso_week", "day_of_week", "is_weekend"]]

    return projects, dates


def _build_fact(df: pd.DataFrame) -> pd.DataFrame:
    fact = df[[
        "project_id", "date", "deployment_status",
        "planned_daily_spend_usd", "actual_daily_spend_usd",
        "hw_cost_actual_usd", "hw_cost_planned_usd",
        "labor_hours", "shipping_delay_days", "is_spike_day",
    ]].copy()
    fact["shipping_delay_days"] = fact["shipping_delay_days"].astype(int)
    fact["is_spike_day"] = fact["is_spike_day"].astype(int)
    return fact


# ------------------------------------------------------------------
#  Baseline validation (original pandas math, kept as a guardrail)
# ------------------------------------------------------------------

def _pandas_baseline(df: pd.DataFrame, critical: float, warning: float):
    d = df.copy()
    d = d.sort_values(["project_id", "date"]).reset_index(drop=True)

    d["burn_rate_pct"] = (
        d["cumulative_actual_usd"] / d["cumulative_planned_usd"]
    ).replace([np.inf, -np.inf], np.nan).round(4)
    d["overrun_pct"] = (d["burn_rate_pct"] - 1.0).round(4)

    d["is_critical_overrun"] = d["overrun_pct"] > critical
    d["is_warning_overrun"] = (
        (d["overrun_pct"] > warning) & (d["overrun_pct"] <= critical)
    )

    d["projected_final_spend_usd"] = (
        d["cumulative_actual_usd"] / d["pct_timeline_elapsed"].replace(0, np.nan)
    ).round(2)
    d["projected_overrun_usd"] = (
        d["projected_final_spend_usd"] - d["total_planned_usd"]
    ).round(2)

    overrun_penalty = (d["overrun_pct"].clip(lower=0) * 100 * 5).clip(upper=50)
    delay_penalty = (d["shipping_delay_days"] * 3).clip(upper=30)
    d["health_score"] = (100 - overrun_penalty - delay_penalty).clip(lower=0).round(1)

    latest = d.sort_values("date").groupby("project_id").last().reset_index()

    def _first_alerts(mask: bool, alert_type: str) -> list[dict]:
        rows = []
        firsts = d[mask].groupby("project_id").first().reset_index()
        for _, row in firsts.iterrows():
            overrun_usd = row["cumulative_actual_usd"] - row["cumulative_planned_usd"]
            rows.append({
                "alert_type": alert_type,
                "project_id": row["project_id"],
                "alert_date": str(row["date"])[:10],
                "deployment_status": row["deployment_status"],
                "overrun_pct": round(row["overrun_pct"] * 100, 2),
                "overrun_usd": round(overrun_usd, 2),
                "projected_overrun_usd": round(row["projected_overrun_usd"], 2),
                "health_score": row["health_score"],
            })
        return rows

    alerts = pd.DataFrame(
        _first_alerts(d["is_critical_overrun"], "CRITICAL")
        + _first_alerts(d["is_warning_overrun"], "WARNING")
    )
    return latest, alerts


def _compare(label: str, expected: pd.DataFrame, actual: pd.DataFrame,
             keys: list[str], numeric_cols: list[str], atol: float) -> None:
    if len(expected) != len(actual):
        raise AssertionError(f"{label}: row count differs ({len(actual)} SQL vs {len(expected)} pandas)")

    expected = expected.sort_values(keys).reset_index(drop=True)
    actual = actual.sort_values(keys).reset_index(drop=True)

    if not expected[keys].equals(actual[keys]):
        raise AssertionError(f"{label}: key mismatch between SQL and pandas")

    for col in numeric_cols:
        exp = pd.to_numeric(expected[col], errors="coerce").to_numpy(dtype=float)
        act = pd.to_numeric(actual[col], errors="coerce").to_numpy(dtype=float)
        if not np.allclose(exp, act, rtol=0.0, atol=atol, equal_nan=True):
            diff = np.nanmax(np.abs(exp - act))
            raise AssertionError(f"{label}: column '{col}' differs by up to {diff:.6f}")


def validate_against_pandas(conn: sqlite3.Connection, df: pd.DataFrame,
                            critical: float, warning: float) -> None:
    latest, alerts = _pandas_baseline(df, critical, warning)

    sql_snapshot = query_df(conn, "SELECT * FROM kpi_project_snapshot")
    _compare(
        "kpi_project_snapshot", latest, sql_snapshot,
        keys=["project_id"],
        numeric_cols=[
            "pct_timeline_elapsed", "cumulative_planned_usd", "cumulative_actual_usd",
            "overrun_pct", "projected_final_spend_usd", "projected_overrun_usd",
            "health_score",
        ],
        atol=0.02,
    )

    sql_alerts = query_df(conn, """
        SELECT alert_type, project_id, alert_date, deployment_status,
               overrun_pct, overrun_usd, projected_overrun_usd, health_score
        FROM v_alert_log_enriched
    """)
    if alerts.empty and sql_alerts.empty:
        return
    _compare(
        "dim_alert_log", alerts, sql_alerts,
        keys=["alert_type", "project_id"],
        numeric_cols=["overrun_pct", "overrun_usd", "projected_overrun_usd", "health_score"],
        atol=0.11,
    )


# ------------------------------------------------------------------
#  Build
# ------------------------------------------------------------------

def build_database(clean_path: Path = CLEAN_PATH,
                   db_path: Path = DB_PATH,
                   critical: float = CRITICAL_THRESHOLD,
                   warning: float = WARNING_THRESHOLD,
                   validate: bool = True) -> Path:
    if not clean_path.exists():
        sys.exit(f"  File not found: {clean_path}\n  Run phase 2 (pipeline.py) first.")

    df = pd.read_csv(clean_path, dtype={"date": str})
    projects, dates = _build_dimensions(df)
    fact = _build_fact(df)

    if db_path.exists():
        db_path.unlink()

    conn = get_connection(db_path)
    try:
        print("\n  [db] Creating schema and views...")
        _run_sql_file(conn, SQL_DIR / "01_schema.sql")
        _run_sql_file(conn, SQL_DIR / "02_views.sql")

        print("  [db] Loading dimensions and fact table...")
        _insert(conn, "dim_projects", projects, [
            "project_id", "client", "region", "fleet_size",
            "start_date", "end_date", "total_planned_usd",
        ])
        _insert(conn, "dim_date", dates, [
            "date_key", "year", "month", "iso_week", "day_of_week", "is_weekend",
        ])
        _insert(conn, "fact_daily_telemetry", fact, [
            "project_id", "date", "deployment_status",
            "planned_daily_spend_usd", "actual_daily_spend_usd",
            "hw_cost_actual_usd", "hw_cost_planned_usd",
            "labor_hours", "shipping_delay_days", "is_spike_day",
        ])

        conn.executemany(
            "UPDATE dim_settings SET setting_value = ? WHERE setting_key = ?",
            [(critical, "critical_overrun_threshold"),
             (warning, "warning_overrun_threshold")],
        )

        print("  [db] Deriving alert log and KPI snapshot in SQL...")
        conn.execute("""
            INSERT INTO dim_alert_log (
                alert_type, project_id, alert_date, deployment_status,
                overrun_pct, overrun_usd, projected_overrun_usd, health_score)
            SELECT
                alert_type,
                project_id,
                date,
                deployment_status,
                ROUND(overrun_pct * 100, 2),
                ROUND(cumulative_actual_usd - cumulative_planned_usd, 2),
                ROUND(projected_overrun_usd, 2),
                health_score
            FROM v_alert_candidates
            ORDER BY CASE alert_type WHEN 'CRITICAL' THEN 0 ELSE 1 END, project_id
        """)
        conn.execute("""
            INSERT INTO kpi_project_snapshot (
                project_id, as_of_date, deployment_status, pct_timeline_elapsed,
                cumulative_planned_usd, cumulative_actual_usd, overrun_pct,
                projected_final_spend_usd, projected_overrun_usd,
                earned_value_usd, cpi, spi, eac_usd, vac_usd, etc_usd,
                health_score, status_flag)
            SELECT
                project_id, date, deployment_status, pct_timeline_elapsed,
                cumulative_planned_usd, cumulative_actual_usd, overrun_pct,
                projected_final_spend_usd, projected_overrun_usd,
                earned_value_usd, cpi, spi, eac_usd, vac_usd, etc_usd,
                health_score,
                CASE
                    WHEN is_critical_overrun = 1 THEN 'CRITICAL'
                    WHEN is_warning_overrun  = 1 THEN 'WARNING'
                    ELSE 'ON TRACK'
                END
            FROM v_project_latest
        """)
        conn.commit()

        if validate:
            print("  [db] Validating SQL output against pandas baseline...")
            validate_against_pandas(conn, df, critical, warning)
            print("  [db] Parity OK - SQL matches the original pandas math")

        alerts = query_df(conn, "SELECT COUNT(*) AS n FROM dim_alert_log").iloc[0, 0]
        snapshot = query_df(conn, "SELECT COUNT(*) AS n FROM kpi_project_snapshot").iloc[0, 0]

        print(f"  [db] Wrote {db_path}  "
              f"({len(fact):,} fact rows, {snapshot} projects, {alerts} alerts)")
    finally:
        conn.close()

    return db_path


def main() -> None:
    print("=" * 60)
    print("  SQL Warehouse Build")
    print("=" * 60)
    build_database()
    print("=" * 60)


if __name__ == "__main__":
    main()
