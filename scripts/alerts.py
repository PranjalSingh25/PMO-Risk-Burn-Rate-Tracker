"""
Phase 3: Burn-Rate Engine & Alerts (SQL edition).

Reads the clean telemetry CSV into the SQLite warehouse (scripts/db.py),
then computes burn rate, overrun, projections and health scores entirely
in SQL views. Python is only responsible for alert presentation and the
Power BI CSV exports.
"""

import os
import sys
from pathlib import Path

import pandas as pd

from config import load_config
from db import build_database, get_connection, query_df

BASE_DIR = Path(__file__).resolve().parent.parent
CLEAN_PATH = BASE_DIR / "data" / "clean_telemetry.csv"
OUTPUT_DIR = BASE_DIR / "output"


METRICS_SQL = """
SELECT
    date, project_id, client, region, fleet_size, deployment_status,
    planned_daily_spend_usd, actual_daily_spend_usd,
    hw_cost_actual_usd, hw_cost_planned_usd, labor_hours,
    CAST(shipping_delay_days AS REAL) AS shipping_delay_days,
    cumulative_planned_usd, cumulative_actual_usd,
    is_spike_day, month, week, day_of_week, is_weekend,
    daily_spend_variance_usd, project_start_date, project_end_date,
    total_planned_usd, days_elapsed, project_duration_days,
    pct_timeline_elapsed, burn_rate_pct, overrun_pct,
    is_critical_overrun, is_warning_overrun,
    projected_final_spend_usd, projected_overrun_usd, health_score
FROM v_daily_metrics
ORDER BY project_id, date
"""

ALERTS_SQL = """
SELECT
    alert_type, project_id, client, region, alert_date, deployment_status,
    overrun_pct, overrun_usd, projected_overrun_usd, health_score
FROM v_alert_log_enriched
ORDER BY CASE alert_type WHEN 'CRITICAL' THEN 0 ELSE 1 END, project_id
"""

SUMMARY_SQL = """
SELECT
    project_id, client, region, fleet_size, deployment_status,
    pct_timeline_elapsed, cumulative_planned_usd, cumulative_actual_usd,
    overrun_pct, projected_final_spend_usd, projected_overrun_usd,
    total_planned_usd, health_score, is_critical_overrun, is_warning_overrun,
    ROUND(overrun_pct * 100, 1) AS overrun_pct_display,
    ROUND(pct_timeline_elapsed * 100, 1) AS pct_timeline_display,
    CASE
        WHEN is_critical_overrun = 1 THEN 'CRITICAL'
        WHEN is_warning_overrun  = 1 THEN 'WARNING'
        ELSE 'ON TRACK'
    END AS status_flag,
    earned_value_usd, cpi, spi, eac_usd, vac_usd, etc_usd
FROM v_project_latest
ORDER BY overrun_pct DESC
"""

BOOL_COLUMNS = ["is_spike_day", "is_weekend", "is_critical_overrun", "is_warning_overrun"]


def print_alerts(alerts: pd.DataFrame) -> None:
    print("\n" + "=" * 65)
    print("  ALERT ENGINE SCAN")
    print("=" * 65)

    critical = alerts[alerts["alert_type"] == "CRITICAL"]
    warning = alerts[alerts["alert_type"] == "WARNING"]

    if critical.empty:
        print("\n  No critical overruns.\n")

    for _, row in critical.iterrows():
        print(
            f"\n  CRITICAL - {row['project_id']} ({row['client']})\n"
            f"    Region    : {row['region']}\n"
            f"    Date      : {row['alert_date']}\n"
            f"    Status    : {row['deployment_status']}\n"
            f"    Burn Rate : {row['overrun_pct']:.1f}% over budget\n"
            f"    Overrun   : ${row['overrun_usd']:,.0f}\n"
            f"    Projected : ${row['projected_overrun_usd']:,.0f} total overrun at completion\n"
            f"    Health    : {row['health_score']}/100\n"
            f"  >> Escalate to PMO Director + Finance Lead"
        )

    for _, row in warning.iterrows():
        print(
            f"\n  WARNING - {row['project_id']} ({row['client']})\n"
            f"    {row['overrun_pct']:.1f}% over as of {row['alert_date']} | "
            f"${row['overrun_usd']:,.0f} variance. Monitor."
        )

    print("\n" + "=" * 65)


def print_summary(summary: pd.DataFrame) -> None:
    print("\n  PROJECT SUMMARY")
    print("  " + "-" * 85)
    print(f"  {'ID':<9} {'CLIENT':<35} {'STATUS':<25} {'BURN':<8} {'HEALTH'}")
    print("  " + "-" * 85)
    for _, row in summary.iterrows():
        print(
            f"  {row['project_id']:<9} "
            f"{row['client'][:34]:<35} "
            f"{row['status_flag']:<25} "
            f"{row['overrun_pct_display']:>+5.1f}%  "
            f"{row['health_score']:.0f}/100"
        )
    print("  " + "-" * 85)


def export_powerbi_files(metrics: pd.DataFrame, alerts: pd.DataFrame,
                         summary: pd.DataFrame) -> None:
    os.makedirs(str(OUTPUT_DIR), exist_ok=True)

    telemetry_path = OUTPUT_DIR / "fact_daily_telemetry.csv"
    alerts_path = OUTPUT_DIR / "dim_alert_log.csv"
    summary_path = OUTPUT_DIR / "kpi_executive_summary.csv"

    for frame in (metrics, summary):
        for col in BOOL_COLUMNS:
            if col in frame.columns:
                frame[col] = frame[col].astype(bool)

    metrics.to_csv(str(telemetry_path), index=False, lineterminator="\n")
    alerts.to_csv(str(alerts_path), index=False, lineterminator="\n")
    summary.to_csv(str(summary_path), index=False, lineterminator="\n")

    print(f"\n  Power BI export files:")
    print(f"    {telemetry_path}  ({len(metrics):,} rows)")
    print(f"    {alerts_path}  ({len(alerts)} alerts)")
    print(f"    {summary_path}  ({len(summary)} projects)")


def run_alerts(config: dict | None = None, project: str | None = None,
               validate: bool = True):
    cfg = config or load_config()
    critical = cfg["thresholds"]["critical_overrun"]
    warning = cfg["thresholds"]["warning_overrun"]

    print("=" * 65)
    print("  Phase 3: Burn-Rate Engine & Alerts (SQL)")
    print("=" * 65)
    print(f"  Thresholds: CRITICAL > {critical:.0%}, WARNING > {warning:.0%}")

    if not os.path.exists(str(CLEAN_PATH)):
        sys.exit("  clean_telemetry.csv not found. Run 02_pipeline.py first.")

    clean = pd.read_csv(str(CLEAN_PATH), dtype={"date": str})
    print(f"\n  Loaded {len(clean):,} rows")

    build_database(critical=critical, warning=warning, validate=validate)
    print("  Burn-rate metrics calculated in SQL views")

    conn = get_connection()
    try:
        metrics = query_df(conn, METRICS_SQL)
        alerts = query_df(conn, ALERTS_SQL)
        summary = query_df(conn, SUMMARY_SQL)
    finally:
        conn.close()

    display_alerts = alerts if not project else alerts[alerts["project_id"] == project]
    display_summary = summary if not project else summary[summary["project_id"] == project]
    if project and display_summary.empty:
        print(f"\n  Project {project} not found in the warehouse.")
        display_alerts, display_summary = alerts.iloc[0:0], summary.iloc[0:0]

    print_alerts(display_alerts)
    print_summary(display_summary)
    export_powerbi_files(metrics, alerts, summary)

    print(f"\n  Alert engine complete.")
    print("=" * 65)

    return metrics, alerts, summary


if __name__ == "__main__":
    run_alerts()
