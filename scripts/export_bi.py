"""
Tableau / Power BI export layer.

The three original Power BI CSVs stay unchanged. These extracts add the
experiment and model views so a dashboard can be rebuilt in Tableau or a
second Power BI page without opening SQLite.
"""

import sys
from pathlib import Path

import pandas as pd

from config import load_config
from db import BASE_DIR, DB_PATH, get_connection, query_df

OUTPUT_DIR = BASE_DIR / "output"


def _safe_query(conn, sql: str) -> pd.DataFrame:
    try:
        return query_df(conn, sql)
    except Exception:
        return pd.DataFrame()


def export_bi(config: dict | None = None,
              db_path: Path = DB_PATH,
              output_dir: Path = OUTPUT_DIR,
              verbose: bool = True) -> dict[str, Path]:
    cfg = config or load_config()
    db_path = Path(db_path)
    output_dir = Path(output_dir)

    if not db_path.exists():
        sys.exit(f"  Warehouse not found: {db_path}\n  Run phase 3 first.")

    conn = get_connection(db_path)
    try:
        project_summary = _safe_query(conn, """
            SELECT
                s.*,
                m.risk_score,
                m.risk_band,
                m.top_driver
            FROM kpi_project_snapshot s
            LEFT JOIN model_overrun_risk m USING (project_id)
            ORDER BY s.overrun_pct DESC
        """)
        if project_summary.empty:
            project_summary = query_df(
                conn, "SELECT * FROM kpi_project_snapshot ORDER BY overrun_pct DESC")
        monthly = query_df(conn, "SELECT * FROM v_monthly_burn ORDER BY project_id, month")
        alerts = query_df(
            conn, "SELECT * FROM v_alert_log_enriched ORDER BY alert_date DESC")
        segments = _safe_query(conn, "SELECT * FROM v_experiment_segments")
        risk = _safe_query(conn, "SELECT * FROM model_overrun_risk ORDER BY risk_score DESC")
        experiment = _safe_query(conn, "SELECT * FROM experiment_results")
    finally:
        conn.close()

    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "project_summary": output_dir / "bi_project_summary.csv",
        "monthly_burn": output_dir / "bi_monthly_burn.csv",
        "alerts": output_dir / "bi_alert_log.csv",
        "experiment_lift": output_dir / "bi_experiment_lift.csv",
        "experiment_segments": output_dir / "bi_experiment_segments.csv",
        "risk_scores": output_dir / "bi_risk_scores.csv",
    }

    project_summary.to_csv(paths["project_summary"], index=False, lineterminator="\n")
    monthly.to_csv(paths["monthly_burn"], index=False, lineterminator="\n")
    alerts.to_csv(paths["alerts"], index=False, lineterminator="\n")
    experiment.to_csv(paths["experiment_lift"], index=False, lineterminator="\n")
    segments.to_csv(paths["experiment_segments"], index=False, lineterminator="\n")
    risk.to_csv(paths["risk_scores"], index=False, lineterminator="\n")

    if verbose:
        print("\n  BI exports:")
        for label, path in paths.items():
            rows = len(pd.read_csv(path)) if path.exists() else 0
            print(f"    {label:<20} {path.name}  ({rows} rows)")

    return paths


def main() -> None:
    export_bi(load_config())


if __name__ == "__main__":
    main()
