import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from config import load_config
from db import build_database, get_connection, query_df
from generate_history import generate_history
from risk_model import (
    NUMERIC_FEATURES,
    ensure_feature_views,
    evaluate_model,
    load_training_frame,
    score_projects,
    write_model_metrics,
    write_risk_scores,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    config = load_config()
    config["model"]["history_projects"] = 60
    config["model"]["seed"] = 11
    config["model"]["cv_folds"] = 4

    work = tmp_path_factory.mktemp("history")
    clean_path = work / "historical_clean.csv"
    raw_path = work / "historical_raw.csv"
    generate_history(config, raw_path=raw_path, clean_path=clean_path)

    db_path = work / "history.db"
    build_database(clean_path=clean_path, db_path=db_path, validate=False)
    ensure_feature_views(db_path, config["model"]["cutoff_pct"])
    return db_path, config


@pytest.fixture(scope="module")
def trained(history):
    db_path, config = history
    frame = load_training_frame(db_path)
    model, metrics = evaluate_model(
        frame, config["model"]["cv_folds"], config["model"]["seed"])
    return model, metrics, frame, config


def test_training_features_do_not_leak_the_future(history):
    db_path, config = history
    frame = load_training_frame(db_path)
    cutoff = float(config["model"]["cutoff_pct"])

    assert len(frame) == config["model"]["history_projects"]
    assert set(frame["material_overrun"].unique()) <= {0, 1}
    assert frame["early_burn_rate"].notna().all()
    assert (frame["early_days"] >= 1).all()
    assert (frame["early_days"] <= np.ceil(frame["project_duration_days"] * cutoff)).all()
    assert (frame["early_pct_timeline"] <= cutoff + 1 / frame["project_duration_days"] + 1e-9).all()


def test_model_quality_is_credible(trained):
    _, metrics, _, _ = trained

    assert 0.60 < metrics["roc_auc"] < 1.0
    assert 0.0 < metrics["pr_auc"] <= 1.0
    assert 0.0 <= metrics["brier"] <= 1.0
    assert metrics["top_quartile_overrun_rate"] > metrics["bottom_quartile_overrun_rate"]
    assert metrics["trained_projects"] == 60


def test_scoring_writes_valid_bands(warehouse, tmp_path, trained):
    model, _, _, config = trained
    db_path = tmp_path / "pmo.db"
    shutil.copy(warehouse, db_path)

    ensure_feature_views(db_path, config["model"]["cutoff_pct"])
    live = load_training_frame(db_path)
    scores = score_projects(model, live, config)

    assert len(scores) == len(live)
    assert scores["risk_score"].between(0, 1).all()
    assert set(scores["risk_band"]) <= {"HIGH", "MEDIUM", "LOW"}
    assert (scores["top_driver"].str.len() > 0).all()

    write_risk_scores(db_path, scores)
    write_model_metrics(db_path, {
        "model_version": "test",
        "roc_auc": 0.8,
        "pr_auc": 0.7,
        "brier": 0.2,
        "cutoff_pct": 0.25,
        "material_overrun_pct": 0.04,
    })
    conn = get_connection(db_path)
    try:
        stored = query_df(conn, "SELECT * FROM model_overrun_risk")
        metrics = query_df(conn, "SELECT * FROM model_metrics")
    finally:
        conn.close()

    assert len(stored) == len(scores)
    assert stored["risk_score"].between(0, 1).all()
    assert set(metrics["metric_name"]) >= {"roc_auc", "pr_auc", "brier"}


def test_model_is_deterministic(history):
    db_path, config = history
    frame = load_training_frame(db_path)

    _, first = evaluate_model(frame, 4, 11)
    _, second = evaluate_model(frame, 4, 11)

    assert first["roc_auc"] == pytest.approx(second["roc_auc"])
    assert first["brier"] == pytest.approx(second["brier"])


def test_feature_columns_are_present(history):
    db_path, _ = history
    frame = load_training_frame(db_path)

    for column in NUMERIC_FEATURES:
        assert column in frame.columns
