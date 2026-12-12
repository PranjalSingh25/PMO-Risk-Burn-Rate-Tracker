"""
Overrun-risk propensity model.

Training data comes from a simulated historical portfolio (data/history.db)
because seven live projects are nowhere near enough to fit a classifier.
Features are measured after the first 25% of each project, and the label is
whether the project finishes more than 4% over its approved budget
(configurable in config/pmo.yaml). That makes the model an early-warning
ranker, not a guarantee of the final number.

Live projects are scored retrospectively at the same cutoff so the demo is
honest: no future information is used, and the actual outcome is carried
alongside the prediction for comparison.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from config import load_config
from db import BASE_DIR, DB_PATH, build_database, get_connection, query_df
from generate_history import HISTORY_CLEAN_PATH, generate_history

HISTORY_DB_PATH = BASE_DIR / "data" / "history.db"
FEATURES_SQL = BASE_DIR / "sql" / "07_features.sql"
OUTPUT_DIR = BASE_DIR / "output"

NUMERIC_FEATURES = [
    # early_burn_rate is a linear copy of early_overrun_pct (overrun = burn - 1),
    # so keeping both would only destabilise the coefficients.
    "early_overrun_pct",
    "avg_overrun_pct",
    # max_overrun_pct is deliberately excluded: the early maximum nearly
    # encodes the outcome and makes the model look better than it is.
    "avg_abs_variance_usd",
    "spike_days",
    "max_delay_days",
    "avg_daily_actual",
    "hw_share",
    "fleet_size",
    "planned_daily_spend_usd",
    "project_duration_days",
    "burn_trend",
]
CATEGORICAL_FEATURES = ["region"]

MODEL_VERSION = "logreg-v1"


def ensure_feature_views(db_path: Path, cutoff_pct: float,
                         material_overrun_pct: float = 0.04) -> None:
    conn = get_connection(Path(db_path))
    try:
        conn.execute(
            "INSERT OR REPLACE INTO dim_settings (setting_key, setting_value) "
            "VALUES ('model_cutoff_pct', ?)",
            (float(cutoff_pct),),
        )
        conn.execute(
            "INSERT OR REPLACE INTO dim_settings (setting_key, setting_value) "
            "VALUES ('model_material_overrun_pct', ?)",
            (float(material_overrun_pct),),
        )
        conn.executescript(FEATURES_SQL.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def load_training_frame(db_path: Path) -> pd.DataFrame:
    conn = get_connection(Path(db_path))
    try:
        frame = query_df(conn, "SELECT * FROM v_model_training")
    finally:
        conn.close()

    frame["material_overrun"] = frame["material_overrun"].astype(int)
    return frame


def build_model(seed: int = 7) -> Pipeline:
    numeric = Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
    ])
    categorical = Pipeline([
        ("impute", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    preprocess = ColumnTransformer(
        [
            ("numeric", numeric, NUMERIC_FEATURES),
            ("categorical", categorical, CATEGORICAL_FEATURES),
        ],
        verbose_feature_names_out=False,
    )
    return Pipeline([
        ("preprocess", preprocess),
        ("classifier", LogisticRegression(
            class_weight="balanced", max_iter=1000, random_state=seed)),
    ])


def evaluate_model(frame: pd.DataFrame, cv_folds: int, seed: int) -> tuple[Pipeline, dict]:
    X = frame[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    y = frame["material_overrun"].to_numpy(dtype=int)

    if len(np.unique(y)) < 2:
        raise ValueError("training data contains only one outcome class")

    model = build_model(seed)
    cv = StratifiedKFold(n_splits=cv_folds, shuffle=True, random_state=seed)
    probabilities = cross_val_predict(
        model, X, y, cv=cv, method="predict_proba")[:, 1]

    metrics = {
        "roc_auc": float(roc_auc_score(y, probabilities)),
        "pr_auc": float(average_precision_score(y, probabilities)),
        "brier": float(brier_score_loss(y, probabilities)),
        "positive_rate": float(y.mean()),
        "trained_projects": int(len(frame)),
        "cv_folds": int(cv_folds),
    }

    order = np.argsort(probabilities)
    quartile = max(1, len(y) // 4)
    metrics["bottom_quartile_overrun_rate"] = float(y[order[:quartile]].mean())
    metrics["top_quartile_overrun_rate"] = float(y[order[-quartile:]].mean())

    model.fit(X, y)
    return model, metrics


def _clean_feature_name(name: str) -> str:
    if name.startswith("numeric__"):
        return name.split("__", 1)[1]
    if name.startswith("categorical__"):
        name = name.split("__", 1)[1]
    for field in CATEGORICAL_FEATURES:
        if name.startswith(field + "_"):
            return f"{field}={name[len(field) + 1:]}"
    return name


def _top_coefficients(model: Pipeline, limit: int = 6) -> list[dict]:
    preprocess = model.named_steps["preprocess"]
    classifier = model.named_steps["classifier"]
    names = [_clean_feature_name(n) for n in preprocess.get_feature_names_out()]
    coefficients = classifier.coef_[0]

    order = np.argsort(np.abs(coefficients))[::-1][:limit]
    return [
        {
            "feature": names[index],
            "coefficient": float(coefficients[index]),
            "odds_ratio": float(np.exp(coefficients[index])),
        }
        for index in order
    ]


def score_projects(model: Pipeline, features: pd.DataFrame, config: dict) -> pd.DataFrame:
    X = features[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    probabilities = model.predict_proba(X)[:, 1]

    preprocess = model.named_steps["preprocess"]
    classifier = model.named_steps["classifier"]
    transformed = preprocess.transform(X)
    contributions = np.asarray(transformed) * classifier.coef_[0]
    names = [_clean_feature_name(n) for n in preprocess.get_feature_names_out()]

    model_cfg = config["model"]
    high = float(model_cfg["risk_high"])
    low = float(model_cfg["risk_low"])

    rows = []
    for position, row in enumerate(features.itertuples(index=False)):
        best = int(np.argmax(np.abs(contributions[position])))
        sign = "+" if contributions[position, best] >= 0 else "-"
        score = float(probabilities[position])
        rows.append({
            "project_id": row.project_id,
            "risk_score": round(score, 4),
            "risk_band": "HIGH" if score >= high else ("LOW" if score < low else "MEDIUM"),
            "actual_material_overrun": int(getattr(row, "material_overrun", 0)),
            "top_driver": f"{sign}{names[best]}",
            "model_version": MODEL_VERSION,
            "scored_at": datetime.now().strftime("%Y-%m-%d"),
        })

    return pd.DataFrame(rows).sort_values("risk_score", ascending=False).reset_index(drop=True)


def write_risk_scores(db_path: Path, scores: pd.DataFrame) -> None:
    conn = get_connection(Path(db_path))
    try:
        conn.execute("DROP TABLE IF EXISTS model_overrun_risk")
        conn.execute("""
            CREATE TABLE model_overrun_risk (
                project_id            TEXT PRIMARY KEY,
                risk_score            REAL NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
                risk_band             TEXT NOT NULL CHECK (risk_band IN ('HIGH', 'MEDIUM', 'LOW')),
                actual_material_overrun INTEGER NOT NULL CHECK (actual_material_overrun IN (0, 1)),
                top_driver            TEXT NOT NULL,
                model_version         TEXT NOT NULL,
                scored_at             TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES dim_projects (project_id)
            )
        """)
        conn.executemany(
            """
            INSERT INTO model_overrun_risk (
                project_id, risk_score, risk_band, actual_material_overrun,
                top_driver, model_version, scored_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row.project_id, float(row.risk_score), row.risk_band,
                    int(row.actual_material_overrun), row.top_driver,
                    row.model_version, row.scored_at,
                )
                for row in scores.itertuples(index=False)
            ],
        )
        conn.commit()
    finally:
        conn.close()


def write_model_metrics(db_path: Path, metrics: dict) -> None:
    keys = [
        "roc_auc", "pr_auc", "brier", "positive_rate", "cv_folds",
        "cutoff_pct", "material_overrun_pct",
        "top_quartile_overrun_rate", "bottom_quartile_overrun_rate",
    ]
    conn = get_connection(Path(db_path))
    try:
        conn.execute("DROP TABLE IF EXISTS model_metrics")
        conn.execute("""
            CREATE TABLE model_metrics (
                metric_name  TEXT PRIMARY KEY,
                metric_value REAL NOT NULL,
                model_version TEXT NOT NULL
            )
        """)
        conn.executemany(
            "INSERT INTO model_metrics (metric_name, metric_value, model_version) "
            "VALUES (?, ?, ?)",
            [
                (key, float(metrics[key]), metrics["model_version"])
                for key in keys if key in metrics
            ],
        )
        conn.commit()
    finally:
        conn.close()


def run_risk_model(config: dict | None = None,
                   history_db: Path = HISTORY_DB_PATH,
                   pmo_db: Path = DB_PATH,
                   output_dir: Path = OUTPUT_DIR,
                   regenerate: bool = False,
                   verbose: bool = True) -> dict:
    cfg = config or load_config()
    history_db = Path(history_db)
    pmo_db = Path(pmo_db)
    output_dir = Path(output_dir)
    model_cfg = cfg["model"]
    cutoff = float(model_cfg["cutoff_pct"])

    if not pmo_db.exists():
        sys.exit(f"  Warehouse not found: {pmo_db}\n  Run phase 3 first.")

    if regenerate or not history_db.exists() or not HISTORY_CLEAN_PATH.exists():
        if verbose:
            print("\n  Building historical training warehouse...")
        generate_history(cfg)
        build_database(
            clean_path=HISTORY_CLEAN_PATH, db_path=history_db, validate=False)

    ensure_feature_views(history_db, cutoff, float(model_cfg["material_overrun_pct"]))
    ensure_feature_views(pmo_db, cutoff, float(model_cfg["material_overrun_pct"]))

    training = load_training_frame(history_db)
    if verbose:
        print(f"\n  Training projects : {len(training)}")
        print(f"  Material overruns : {training['material_overrun'].mean():.1%}")
        print(f"  Cutoff            : {cutoff:.0%} of each timeline")

    model, metrics = evaluate_model(
        training, int(model_cfg["cv_folds"]), int(model_cfg["seed"]))

    live = load_training_frame(pmo_db)
    scores = score_projects(model, live, cfg)

    metrics.update({
        "model_version": MODEL_VERSION,
        "label": "finishes more than material_overrun_pct over budget",
        "cutoff_pct": cutoff,
        "material_overrun_pct": float(model_cfg["material_overrun_pct"]),
        "scored_projects": int(len(scores)),
        "high_risk": int((scores["risk_band"] == "HIGH").sum()),
        "top_coefficients": _top_coefficients(model),
    })

    write_risk_scores(pmo_db, scores)
    write_model_metrics(pmo_db, metrics)

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "model_metrics.json").write_text(
        json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    scores.to_csv(
        output_dir / "project_risk_scores.csv", index=False, lineterminator="\n")

    if verbose:
        print("\n" + "=" * 65)
        print("  OVERRUN-RISK MODEL")
        print("=" * 65)
        print(f"  ROC AUC (5-fold CV) : {metrics['roc_auc']:.3f}")
        print(f"  PR AUC              : {metrics['pr_auc']:.3f}")
        print(f"  Brier score         : {metrics['brier']:.3f}")
        print("\n  Live project ranking:")
        print(scores[["project_id", "risk_score", "risk_band", "actual_material_overrun"]]
              .to_string(index=False))
        print("\n  Strongest signals:")
        for item in metrics["top_coefficients"][:5]:
            print(f"    {item['feature']:<28} OR {item['odds_ratio']:.2f}")
        print("=" * 65)

    return {
        "model": model,
        "metrics": metrics,
        "scores": scores,
        "training": training,
    }


def main() -> None:
    run_risk_model(load_config(), regenerate=True)


if __name__ == "__main__":
    main()
