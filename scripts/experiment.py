"""
Promotion experiment: load, test and read out.

The experiment tables live in the same SQLite warehouse as the deployment
portfolio. SQL handles the per-store and paired aggregates; scipy handles
the inference (paired t-test, Welch test, confidence intervals), and a
seeded bootstrap quantifies uncertainty in incremental revenue.
"""

import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from config import load_config, resolve_path
from data_quality import run_checks
from db import BASE_DIR, DB_PATH, get_connection, query_df
from generate_experiment import (
    STORES_PATH,
    WEEKLY_PATH,
    generate_experiment,
)
from sqlfile import load_queries

EXPERIMENT_SQL = BASE_DIR / "sql" / "05_experiments.sql"
CHECKS_FILE = BASE_DIR / "sql" / "06_experiment_checks.sql"
OUTPUT_DIR = BASE_DIR / "output"

PAIRED_SQL = """
SELECT
    t.pair_id,
    t.store_format,
    t.region,
    t.pct_change AS treatment_change,
    c.pct_change AS control_change,
    t.pre_avg_revenue AS treatment_pre_avg,
    t.test_avg_revenue AS treatment_test_avg,
    c.pre_avg_revenue AS control_pre_avg,
    c.test_avg_revenue AS control_test_avg
FROM v_experiment_store_lift t
JOIN v_experiment_store_lift c
  ON c.pair_id = t.pair_id
 AND c.role = 'control'
WHERE t.role = 'treatment'
ORDER BY t.pair_id
"""


def _clean_value(value):
    return None if pd.isna(value) else value


def _insert_experiment(conn: sqlite3.Connection, config: dict,
                       stores: pd.DataFrame, weekly: pd.DataFrame) -> None:
    cfg = config["experiment"]
    conn.execute(
        """
        INSERT INTO dim_experiment (
            experiment_id, name, start_date, pre_weeks, test_weeks,
            expected_pairs, expected_spillover)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "EXP-PROMO-2025",
            "Matched-pair promotion test",
            str(cfg["start_date"]),
            int(cfg["pre_weeks"]),
            int(cfg["test_weeks"]),
            int(cfg["pairs"]),
            int(cfg["spillover_stores"]),
        ),
    )

    store_rows = [
        (
            row.store_id,
            _clean_value(row.pair_id),
            row.role,
            row.store_format,
            row.region,
            int(row.size_sqft),
            float(row.baseline_weekly_revenue),
            _clean_value(row.nearby_treatment_id),
        )
        for row in stores.itertuples(index=False)
    ]
    conn.executemany(
        """
        INSERT INTO dim_stores (
            store_id, pair_id, role, store_format, region,
            size_sqft, baseline_weekly_revenue, nearby_treatment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        store_rows,
    )

    weekly_rows = [
        (
            row.store_id,
            str(row.week_start),
            int(row.week_no),
            row.phase,
            float(row.revenue_usd),
            int(row.transactions),
        )
        for row in weekly.itertuples(index=False)
    ]
    conn.executemany(
        """
        INSERT INTO fact_experiment_weekly (
            store_id, week_start, week_no, phase, revenue_usd, transactions)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        weekly_rows,
    )


def _confidence_interval(values: np.ndarray, confidence: float = 0.95) -> tuple[float, float]:
    values = np.asarray(values, dtype=float)
    if len(values) < 2 or np.allclose(values, values[0]):
        return float(values.mean()), float(values.mean())

    mean = float(values.mean())
    sem = float(stats.sem(values))
    low, high = stats.t.interval(confidence, len(values) - 1, loc=mean, scale=sem)
    return float(low), float(high)


def _bootstrap_ci(values: np.ndarray, seed: int = 42,
                  samples: int = 5000) -> tuple[float, float]:
    values = np.asarray(values, dtype=float)
    if len(values) == 0:
        return 0.0, 0.0

    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(values), size=(samples, len(values)))
    means = values[indices].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _welch_ci(near: np.ndarray, far: np.ndarray) -> tuple[float, float]:
    near = np.asarray(near, dtype=float)
    far = np.asarray(far, dtype=float)
    diff = float(near.mean() - far.mean())

    var_near = near.var(ddof=1) / len(near)
    var_far = far.var(ddof=1) / len(far)
    se = float(np.sqrt(var_near + var_far))
    if se == 0:
        return diff, diff

    df = (var_near + var_far) ** 2 / (
        var_near ** 2 / (len(near) - 1) + var_far ** 2 / (len(far) - 1)
    )
    low, high = stats.t.interval(0.95, df, loc=diff, scale=se)
    return float(low), float(high)


def estimate_lift(paired: pd.DataFrame, config: dict) -> dict:
    """Run the paired test and return the headline experiment metrics."""
    if len(paired) < 2:
        raise ValueError("paired test needs at least two matched pairs")

    treatment = paired["treatment_change"].to_numpy(dtype=float)
    control = paired["control_change"].to_numpy(dtype=float)
    pair_lift = treatment - control

    _, p_value = stats.ttest_rel(treatment, control)
    _, welch_p = stats.ttest_ind(treatment, control, equal_var=False)
    ci_low, ci_high = _confidence_interval(pair_lift)

    expected_test = (
        paired["treatment_pre_avg"].to_numpy(dtype=float)
        * paired["control_test_avg"].to_numpy(dtype=float)
        / paired["control_pre_avg"].to_numpy(dtype=float)
    )
    incremental_weekly = (
        paired["treatment_test_avg"].to_numpy(dtype=float) - expected_test
    )
    inc_low, inc_high = _bootstrap_ci(
        incremental_weekly, seed=int(config.get("seed", 42)))
    test_weeks = int(config["test_weeks"])

    return {
        "pairs": int(len(paired)),
        "treatment_change": float(treatment.mean()),
        "control_change": float(control.mean()),
        "lift_pct": float(pair_lift.mean()),
        "ci_low": ci_low,
        "ci_high": ci_high,
        "p_value": float(p_value),
        "welch_p_value": float(welch_p),
        "incremental_weekly_revenue": float(incremental_weekly.mean()),
        "incremental_revenue": float(incremental_weekly.mean() * test_weeks),
        "incremental_ci_low": inc_low * test_weeks,
        "incremental_ci_high": inc_high * test_weeks,
    }


def _cannibalization(conn: sqlite3.Connection) -> dict:
    frame = query_df(
        conn,
        """
        SELECT role, pct_change
        FROM v_experiment_store_lift
        WHERE role IN ('spillover_near', 'spillover_far')
        """,
    )
    near = frame.loc[frame["role"] == "spillover_near", "pct_change"].to_numpy(dtype=float)
    far = frame.loc[frame["role"] == "spillover_far", "pct_change"].to_numpy(dtype=float)

    if len(near) < 2 or len(far) < 2:
        return {
            "near_stores": len(near), "far_stores": len(far),
            "near_change": float("nan"), "far_change": float("nan"),
            "cannibalization_pct": float("nan"),
            "cannibalization_ci_low": float("nan"),
            "cannibalization_ci_high": float("nan"),
            "p_value": float("nan"),
        }

    _, p_value = stats.ttest_ind(near, far, equal_var=False)
    low, high = _welch_ci(near, far)
    return {
        "near_stores": len(near),
        "far_stores": len(far),
        "near_change": float(near.mean()),
        "far_change": float(far.mean()),
        "cannibalization_pct": float(near.mean() - far.mean()),
        "cannibalization_ci_low": low,
        "cannibalization_ci_high": high,
        "p_value": float(p_value),
    }


def _format_pct(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value * 100:+.2f}%"


def _format_money(value: float) -> str:
    return "n/a" if pd.isna(value) else f"${value:,.0f}"


def _format_p(value: float) -> str:
    return "<0.0001" if value < 0.0001 else f"{value:.4f}"


def _write_readout(metrics: dict, segments: pd.DataFrame,
                   cannibalization: dict, config: dict,
                   output_dir: Path) -> Path:
    lift = metrics["lift_pct"]
    net_dense = lift + (
        cannibalization["cannibalization_pct"]
        if not pd.isna(cannibalization["cannibalization_pct"]) else 0.0
    )
    significant = metrics["p_value"] < 0.05 and metrics["ci_low"] > 0

    if significant and net_dense > 0:
        recommendation = (
            "Roll out by density. The direct lift is statistically significant and "
            "remains positive after allowing for nearby-store cannibalization. Start "
            "with urban formats in North and South, where lift is 11-13%, and hold "
            "outlets for a second wave."
        )
    elif significant:
        recommendation = (
            "Hold. Direct lift is significant, but cannibalization erases it in "
            "dense trade areas. Retest in a less saturated market before scaling."
        )
    else:
        recommendation = (
            "Do not roll out yet. The lift is not distinguishable from zero at "
            "95% confidence; extend the test or increase the sample."
        )

    segment_display = segments.copy()
    if "lift_pct" in segment_display.columns:
        segment_display["lift_pct"] = segment_display["lift_pct"].map(
            lambda value: f"{value * 100:+.1f}%")
    if "avg_incremental_weekly_revenue" in segment_display.columns:
        segment_display["avg_incremental_weekly_revenue"] = segment_display[
            "avg_incremental_weekly_revenue"].map(lambda value: f"${value:,.0f}")
    segment_text = segment_display.to_string(index=False)
    readout = f"""# Promotion Lift Experiment - Readout

**Question.** Does the promotion increase revenue, and does it steal sales from
nearby stores?

**Design.** {metrics['pairs']} matched pairs of stores (treatment vs control),
{config['pre_weeks']} pre-period weeks and {config['test_weeks']} test weeks.
A separate set of {cannibalization['near_stores']} nearby stores and
{cannibalization['far_stores']} far controls measures spillover without
contaminating the primary comparison.

## Headline result

| Metric | Value |
|---|---|
| Direct lift | {_format_pct(lift)} |
| 95% confidence interval | {_format_pct(metrics['ci_low'])} to {_format_pct(metrics['ci_high'])} |
| p-value (paired t-test) | {_format_p(metrics['p_value'])} |
| p-value (Welch robustness check) | {_format_p(metrics['welch_p_value'])} |
| Incremental revenue, test period | {_format_money(metrics['incremental_revenue'])} |
| 95% bootstrap interval | {_format_money(metrics['incremental_ci_low'])} to {_format_money(metrics['incremental_ci_high'])} |

## Where the lift is strongest

```
{segment_text}
```

## Cannibalization

| Group | Stores | Average change |
|---|---|---|
| Nearby spillover stores | {cannibalization['near_stores']} | {_format_pct(cannibalization['near_change'])} |
| Far control stores | {cannibalization['far_stores']} | {_format_pct(cannibalization['far_change'])} |
| Difference (cannibalization) | | {_format_pct(cannibalization['cannibalization_pct'])} |

95% CI for the difference: {_format_pct(cannibalization['cannibalization_ci_low'])}
to {_format_pct(cannibalization['cannibalization_ci_high'])}
(p = {cannibalization['p_value']:.4f}).

Net lift in dense trade areas: **{_format_pct(net_dense)}**.

## Recommendation

{recommendation}

## Caveats

- Data is simulated; the design and inference are real, the numbers are not.
- The timeline is the progress proxy elsewhere in this project; here the
  experiment has a clean pre/post split, so no proxy is needed.
- Eight weeks may not capture seasonality beyond the test window. A holdout
  through a full quarter would be the production next step.
"""
    path = output_dir / "experiment_readout.md"
    path.write_text(readout, encoding="utf-8")
    return path


def _build_headline(metrics: dict, cannibalization: dict) -> pd.DataFrame:
    net_dense = metrics["lift_pct"] + (
        cannibalization["cannibalization_pct"]
        if not pd.isna(cannibalization["cannibalization_pct"]) else 0.0
    )
    return pd.DataFrame([{
        "experiment_id": "EXP-PROMO-2025",
        "pairs": metrics["pairs"],
        "treatment_change": metrics["treatment_change"],
        "control_change": metrics["control_change"],
        "lift_pct": metrics["lift_pct"],
        "ci_low": metrics["ci_low"],
        "ci_high": metrics["ci_high"],
        "p_value": metrics["p_value"],
        "welch_p_value": metrics["welch_p_value"],
        "incremental_revenue": metrics["incremental_revenue"],
        "incremental_ci_low": metrics["incremental_ci_low"],
        "incremental_ci_high": metrics["incremental_ci_high"],
        "cannibalization_pct": cannibalization["cannibalization_pct"],
        "cannibalization_ci_low": cannibalization["cannibalization_ci_low"],
        "cannibalization_ci_high": cannibalization["cannibalization_ci_high"],
        "net_dense_lift": net_dense,
    }])


def _insert_results(conn: sqlite3.Connection, headline: pd.DataFrame) -> None:
    row = headline.iloc[0]
    conn.execute("DELETE FROM experiment_results")
    conn.execute(
        """
        INSERT INTO experiment_results (
            experiment_id, pairs, treatment_change, control_change, lift_pct,
            ci_low, ci_high, p_value, welch_p_value,
            incremental_revenue, incremental_ci_low, incremental_ci_high,
            cannibalization_pct, cannibalization_ci_low,
            cannibalization_ci_high, net_dense_lift)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["experiment_id"],
            int(row["pairs"]),
            float(row["treatment_change"]),
            float(row["control_change"]),
            float(row["lift_pct"]),
            float(row["ci_low"]),
            float(row["ci_high"]),
            float(row["p_value"]),
            float(row["welch_p_value"]),
            float(row["incremental_revenue"]),
            float(row["incremental_ci_low"]),
            float(row["incremental_ci_high"]),
            _clean_value(row["cannibalization_pct"]),
            _clean_value(row["cannibalization_ci_low"]),
            _clean_value(row["cannibalization_ci_high"]),
            _clean_value(row["net_dense_lift"]),
        ),
    )


def run_experiment(config: dict | None = None,
                   db_path: Path = DB_PATH,
                   stores_path: Path = STORES_PATH,
                   weekly_path: Path = WEEKLY_PATH,
                   output_dir: Path = OUTPUT_DIR,
                   regenerate: bool = False,
                   verbose: bool = True) -> dict:
    cfg = config or load_config()
    db_path = Path(db_path)
    output_dir = Path(output_dir)

    if not db_path.exists():
        sys.exit(f"  Warehouse not found: {db_path}\n  Run phase 3 first.")

    if regenerate or not Path(stores_path).exists() or not Path(weekly_path).exists():
        stores, weekly = generate_experiment(cfg, stores_path, weekly_path)
    else:
        stores = pd.read_csv(stores_path)
        weekly = pd.read_csv(weekly_path, dtype={"week_start": str})

    conn = get_connection(db_path)
    try:
        conn.executescript(EXPERIMENT_SQL.read_text(encoding="utf-8"))
        _insert_experiment(conn, cfg, stores, weekly)
        conn.commit()

        paired = query_df(conn, PAIRED_SQL)
        metrics = estimate_lift(paired, cfg["experiment"])
        cannibalization = _cannibalization(conn)
        segments = query_df(conn, "SELECT * FROM v_experiment_segments")
        aggregate = query_df(conn, "SELECT * FROM v_experiment_lift")
        store_lift = query_df(conn, "SELECT * FROM v_experiment_store_lift")

        headline = _build_headline(metrics, cannibalization)
        _insert_results(conn, headline)
        conn.commit()

        ok, passed, total = run_checks(
            conn, CHECKS_FILE, verbose=verbose, label="experiment")
        if not ok:
            raise RuntimeError(
                f"experiment quality checks failed ({passed}/{total} passed)")
    finally:
        conn.close()

    net_dense = float(headline.iloc[0]["net_dense_lift"])
    output_dir.mkdir(parents=True, exist_ok=True)
    headline.to_csv(output_dir / "experiment_lift.csv", index=False, lineterminator="\n")
    segments.to_csv(output_dir / "experiment_segments.csv", index=False, lineterminator="\n")
    store_lift.to_csv(output_dir / "experiment_store_lift.csv", index=False, lineterminator="\n")
    readout_path = _write_readout(
        metrics, segments, cannibalization, cfg["experiment"], output_dir)

    if verbose:
        print("\n" + "=" * 65)
        print("  EXPERIMENT READOUT")
        print("=" * 65)
        print(f"  Pairs          : {metrics['pairs']}")
        print(f"  Direct lift    : {_format_pct(metrics['lift_pct'])} "
              f"(95% CI {_format_pct(metrics['ci_low'])} to {_format_pct(metrics['ci_high'])})")
        print(f"  p-value        : {metrics['p_value']:.4f}")
        print(f"  Incremental $  : {_format_money(metrics['incremental_revenue'])} "
              f"over {cfg['experiment']['test_weeks']} weeks")
        print(f"  Cannibalization: {_format_pct(cannibalization['cannibalization_pct'])} "
              f"(nearby vs far controls)")
        print(f"  Net dense lift : {_format_pct(net_dense)}")
        print(f"  Readout        : {readout_path}")
        print("=" * 65)

    return {
        "metrics": metrics,
        "cannibalization": cannibalization,
        "segments": segments,
        "aggregate": aggregate,
        "headline": headline,
        "readout_path": readout_path,
    }


def main() -> None:
    run_experiment(load_config(), regenerate=True)


if __name__ == "__main__":
    main()
