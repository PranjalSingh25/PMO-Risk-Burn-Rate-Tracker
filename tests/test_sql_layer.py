import sqlite3

import pandas as pd
import pytest

from data_quality import run_quality_checks
from db import get_connection, query_df


def _frame(db_path, sql: str) -> pd.DataFrame:
    conn = sqlite3.connect(str(db_path))
    try:
        return pd.read_sql_query(sql, conn)
    finally:
        conn.close()


def test_snapshot_and_alert_log(warehouse):
    snapshot = _frame(warehouse, "SELECT * FROM kpi_project_snapshot ORDER BY project_id")
    alerts = _frame(warehouse, "SELECT * FROM v_alert_log_enriched")

    assert len(snapshot) == 2
    assert set(snapshot["project_id"]) == {"TST-001", "TST-002"}

    status = dict(zip(snapshot["project_id"], snapshot["status_flag"]))
    assert status["TST-001"] == "CRITICAL"
    assert status["TST-002"] == "ON TRACK"

    assert (alerts["alert_type"] == "CRITICAL").any()
    assert set(alerts["project_id"]).issubset({"TST-001", "TST-002"})


def test_evm_columns_are_populated(warehouse):
    snapshot = _frame(warehouse, "SELECT * FROM kpi_project_snapshot")

    for column in ("earned_value_usd", "cpi", "spi", "eac_usd", "vac_usd", "etc_usd"):
        assert column in snapshot.columns
        assert snapshot[column].notna().all()
    assert (snapshot["cpi"] > 0).all()
    assert (snapshot["spi"] > 0).all()
    assert (snapshot["eac_usd"] > 0).all()
    assert (snapshot["etc_usd"] >= 0).all()


def test_duplicate_fact_rows_rejected(warehouse):
    conn = get_connection(warehouse)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO fact_daily_telemetry (
                    project_id, date, deployment_status, planned_daily_spend_usd,
                    actual_daily_spend_usd, hw_cost_actual_usd, hw_cost_planned_usd,
                    labor_hours, shipping_delay_days, is_spike_day)
                SELECT project_id, date, deployment_status, planned_daily_spend_usd,
                       actual_daily_spend_usd, hw_cost_actual_usd, hw_cost_planned_usd,
                       labor_hours, shipping_delay_days, is_spike_day
                FROM fact_daily_telemetry LIMIT 1
                """
            )
    finally:
        conn.close()


def test_negative_spend_rejected(warehouse):
    conn = get_connection(warehouse)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO fact_daily_telemetry (
                    project_id, date, deployment_status, planned_daily_spend_usd,
                    actual_daily_spend_usd, hw_cost_actual_usd, hw_cost_planned_usd,
                    labor_hours, shipping_delay_days, is_spike_day)
                VALUES ('TST-001', '2030-01-01', 'Planning', -5, 10, 1, 1, 1, 0, 0)
                """
            )
    finally:
        conn.close()


def test_orphan_alert_rejected(warehouse):
    conn = get_connection(warehouse)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO dim_alert_log (
                    alert_type, project_id, alert_date, deployment_status,
                    overrun_pct, overrun_usd, projected_overrun_usd, health_score)
                VALUES ('CRITICAL', 'NOPE-999', '2024-01-01', 'Planning', 20, 100, 500, 40)
                """
            )
    finally:
        conn.close()


def test_thresholds_drive_alert_classification(fresh_db):
    high = _frame(fresh_db(critical=0.50, warning=0.05), "SELECT * FROM dim_alert_log")
    assert "CRITICAL" not in set(high["alert_type"])

    low = _frame(fresh_db(critical=0.02, warning=0.01), "SELECT * FROM dim_alert_log")
    assert "CRITICAL" in set(low["alert_type"])


def test_quality_gate_passes(warehouse, clean_csv):
    assert run_quality_checks(db_path=warehouse, clean_path=clean_csv, verbose=False)
