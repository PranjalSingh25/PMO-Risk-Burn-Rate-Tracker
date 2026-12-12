import shutil

import pandas as pd

from config import load_config
from db import get_connection, query_df
from experiment import run_experiment
from generate_experiment import generate_experiment


def _copy_warehouse(source, tmp_path):
    target = tmp_path / "pmo.db"
    shutil.copy(source, target)
    return target


def test_generator_is_deterministic(tmp_path):
    config = load_config()

    stores_a, weekly_a = generate_experiment(
        config, tmp_path / "stores_a.csv", tmp_path / "weekly_a.csv")
    stores_b, weekly_b = generate_experiment(
        config, tmp_path / "stores_b.csv", tmp_path / "weekly_b.csv")

    pd.testing.assert_frame_equal(stores_a, stores_b)
    pd.testing.assert_frame_equal(weekly_a, weekly_b)


def test_generator_builds_a_balanced_design(tmp_path):
    config = load_config()
    cfg = config["experiment"]
    stores, weekly = generate_experiment(
        config, tmp_path / "stores.csv", tmp_path / "weekly.csv")

    assert len(stores) == cfg["pairs"] * 2 + cfg["spillover_stores"]
    counts = stores["role"].value_counts().to_dict()
    assert counts["treatment"] == cfg["pairs"]
    assert counts["control"] == cfg["pairs"]
    assert counts["spillover_near"] == cfg["spillover_stores"] // 2
    assert counts["spillover_far"] == cfg["spillover_stores"] // 2

    assert len(weekly) == len(stores) * (cfg["pre_weeks"] + cfg["test_weeks"])
    weeks_per_store = weekly.groupby("store_id")["week_no"].count()
    assert (weeks_per_store == cfg["pre_weeks"] + cfg["test_weeks"]).all()
    assert set(weekly["phase"]) == {"pre", "test"}


def test_experiment_end_to_end(warehouse, tmp_path):
    config = load_config()
    db_path = _copy_warehouse(warehouse, tmp_path)

    result = run_experiment(
        config,
        db_path=db_path,
        stores_path=tmp_path / "stores.csv",
        weekly_path=tmp_path / "weekly.csv",
        output_dir=tmp_path,
        regenerate=True,
        verbose=False,
    )

    metrics = result["metrics"]
    assert metrics["pairs"] == config["experiment"]["pairs"]
    assert 0.02 < metrics["lift_pct"] < 0.15
    assert metrics["ci_low"] > 0
    assert metrics["p_value"] < 0.05
    assert result["cannibalization"]["cannibalization_pct"] < 0
    assert result["headline"].iloc[0]["net_dense_lift"] > 0

    conn = get_connection(db_path)
    try:
        stores = query_df(conn, "SELECT COUNT(*) AS n FROM dim_stores").iloc[0, 0]
        weekly = query_df(conn, "SELECT COUNT(*) AS n FROM fact_experiment_weekly").iloc[0, 0]
        results = query_df(conn, "SELECT COUNT(*) AS n FROM experiment_results").iloc[0, 0]
    finally:
        conn.close()

    assert stores == config["experiment"]["pairs"] * 2 + config["experiment"]["spillover_stores"]
    assert weekly == stores * (config["experiment"]["pre_weeks"] + config["experiment"]["test_weeks"])
    assert results == 1

    assert (tmp_path / "experiment_lift.csv").exists()
    assert (tmp_path / "experiment_segments.csv").exists()
    assert (tmp_path / "experiment_store_lift.csv").exists()
    assert (tmp_path / "experiment_readout.md").exists()


def test_readout_contains_a_recommendation(warehouse, tmp_path):
    config = load_config()
    db_path = _copy_warehouse(warehouse, tmp_path)

    run_experiment(
        config,
        db_path=db_path,
        stores_path=tmp_path / "stores.csv",
        weekly_path=tmp_path / "weekly.csv",
        output_dir=tmp_path,
        regenerate=True,
        verbose=False,
    )

    text = (tmp_path / "experiment_readout.md").read_text(encoding="utf-8")
    assert "Recommendation" in text
    assert "Cannibalization" in text
    assert "95% confidence interval" in text
