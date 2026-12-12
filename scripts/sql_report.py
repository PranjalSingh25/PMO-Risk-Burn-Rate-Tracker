"""
Phase 4: SQL Report.

Executes the saved business queries in sql/03_queries.sql against the
SQLite warehouse and prints the results. This is the "single source of
truth" demo: every number comes from SQL, no pandas maths.
"""

import sys
from pathlib import Path

import pandas as pd

from db import DB_PATH, get_connection, query_df
from sqlfile import load_queries

BASE_DIR = Path(__file__).resolve().parent.parent
QUERY_FILE = BASE_DIR / "sql" / "03_queries.sql"


def _print_frame(df: pd.DataFrame, max_rows: int = 25) -> None:
    options = {
        "display.max_rows": None,
        "display.max_columns": None,
        "display.width": 220,
    }
    with pd.option_context(*[item for pair in options.items() for item in pair]):
        if len(df) <= max_rows:
            print(df.to_string(index=False))
        else:
            head = max_rows // 2
            tail = max_rows - head
            print(df.head(head).to_string(index=False))
            print(f"  ... {len(df) - max_rows} rows omitted ...")
            print(df.tail(tail).to_string(index=False))


def run_sql_report(db_path: Path = DB_PATH,
                   query_file: Path = QUERY_FILE) -> dict[str, pd.DataFrame]:
    print("=" * 65)
    print("  Phase 4: SQL Report")
    print("=" * 65)

    if not Path(db_path).exists():
        sys.exit(
            "  data/pmo.db not found.\n"
            "  Run `python run_all.py` or `python scripts/alerts.py` first."
        )

    conn = get_connection(Path(db_path))
    results = {}
    try:
        for title, sql in load_queries(query_file):
            print(f"\n  {title}")
            print("  " + "-" * 76)
            df = query_df(conn, sql)
            _print_frame(df)
            results[title] = df
    finally:
        conn.close()

    print("\n" + "=" * 65)
    return results


if __name__ == "__main__":
    run_sql_report()
