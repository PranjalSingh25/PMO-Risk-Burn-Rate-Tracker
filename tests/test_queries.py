from pathlib import Path

from db import get_connection, query_df
from sqlfile import load_queries

ROOT = Path(__file__).resolve().parents[1]


def test_query_files_are_parsed():
    business = load_queries(ROOT / "sql" / "03_queries.sql")
    checks = load_queries(ROOT / "sql" / "04_checks.sql")
    experiment_checks = load_queries(ROOT / "sql" / "06_experiment_checks.sql")

    assert len(business) == 5
    assert len(checks) == 12
    assert len(experiment_checks) == 9
    assert all(title != "Query" for title, _ in business + checks + experiment_checks)


def test_business_queries_run(warehouse):
    conn = get_connection(warehouse)
    try:
        results = {
            title: query_df(conn, sql)
            for title, sql in load_queries(ROOT / "sql" / "03_queries.sql")
        }
    finally:
        conn.close()

    assert not results["1. Portfolio snapshot - ranked overruns"].empty
    assert not results["2. Monthly burn trend with month-over-month change"].empty
    assert not results["4. Alert history - who tripped what, and when"].empty
    assert not results["5. Pareto - cumulative share of projected overrun"].empty


def test_quality_checks_return_no_rows_on_valid_warehouse(warehouse):
    conn = get_connection(warehouse)
    try:
        for title, sql in load_queries(ROOT / "sql" / "04_checks.sql"):
            violations = query_df(conn, sql)
            assert violations.empty, f"check failed: {title}"
    finally:
        conn.close()
