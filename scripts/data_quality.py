"""
Data quality gate.

Runs every check in sql/04_checks.sql plus a source-row reconciliation
against the clean CSV. Each check must return zero rows; the process
exits non-zero when any check fails, so CI and run_all.py stop early.
"""

import sqlite3
import sys
from pathlib import Path

import pandas as pd

from db import BASE_DIR, CLEAN_PATH, DB_PATH, get_connection, query_df
from sqlfile import load_queries

CHECKS_FILE = BASE_DIR / "sql" / "04_checks.sql"


def _row_count(conn: sqlite3.Connection, table: str) -> int:
    return int(query_df(conn, f"SELECT COUNT(*) AS n FROM {table}").iloc[0, 0])


def run_checks(conn: sqlite3.Connection, checks_file: Path,
               verbose: bool = True, label: str = "check") -> tuple[bool, int, int]:
    """Run zero-row checks and return (ok, passed, total)."""
    failures = 0
    total = 0

    for title, sql in load_queries(checks_file):
        total += 1
        violations = query_df(conn, sql)
        ok = violations.empty
        if verbose:
            status = "PASS" if ok else "FAIL"
            print(f"  [{status}] {label}: {title}")
            if not ok:
                print(violations.head(5).to_string(index=False))
        if not ok:
            failures += 1

    return failures == 0, total - failures, total


def run_quality_checks(db_path: Path = DB_PATH,
                       clean_path: Path = CLEAN_PATH,
                       verbose: bool = True) -> bool:
    if not Path(db_path).exists():
        sys.exit(f"  Warehouse not found: {db_path}\n  Run phase 3 first.")

    conn = get_connection(Path(db_path))
    try:
        ok, passed, total = run_checks(conn, CHECKS_FILE, verbose, "project")

        # Reconcile warehouse row counts with the cleaned source CSV.
        if Path(clean_path).exists():
            source = pd.read_csv(str(clean_path), usecols=["project_id", "date"])
            total += 2
            fact_rows = _row_count(conn, "fact_daily_telemetry")
            if fact_rows == len(source):
                passed += 1
                if verbose:
                    print(f"  [PASS] fact row count matches source ({fact_rows:,} rows)")
            else:
                ok = False
                if verbose:
                    print(f"  [FAIL] fact row count {fact_rows:,} != source {len(source):,}")

            fact_projects = int(query_df(
                conn, "SELECT COUNT(*) AS n FROM dim_projects").iloc[0, 0])
            if fact_projects == source["project_id"].nunique():
                passed += 1
                if verbose:
                    print(f"  [PASS] project count matches source ({fact_projects})")
            else:
                ok = False
                if verbose:
                    print(f"  [FAIL] project count {fact_projects} "
                          f"!= source {source['project_id'].nunique()}")
    finally:
        conn.close()

    if verbose:
        print(f"\n  Quality gate: {passed}/{total} checks passed")
        if not ok:
            print(f"  {total - passed} check(s) failed - investigate before publishing.")
    return ok


def main() -> None:
    print("=" * 65)
    print("  Data Quality Gate")
    print("=" * 65)
    ok = run_quality_checks()
    print("=" * 65)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
