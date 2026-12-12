import pandas as pd

import report
from config import load_config


def test_build_report_writes_html(warehouse, tmp_path):
    target = tmp_path / "report.html"

    path = report.build_report(
        config=load_config(), db_path=warehouse, output_path=target)

    assert path == target
    text = path.read_text(encoding="utf-8")
    assert "PMO Burn Risk Report" in text
    assert "TST-001" in text
    assert "TST-002" in text
    assert "<!DOCTYPE html>" in text


def test_report_escapes_html(warehouse):
    summary, alerts = report._load_frames(warehouse)
    summary.loc[0, "client"] = "<script>alert(1)</script>"

    document = report._render(summary, alerts, 10)

    assert "<script>alert(1)</script>" not in document
    assert "&lt;script&gt;" in document


def test_report_renders_experiment_and_risk_sections(warehouse):
    summary, alerts = report._load_frames(warehouse)

    experiment = pd.DataFrame([{
        "pairs": 50, "lift_pct": 0.082, "ci_low": 0.069, "ci_high": 0.095,
        "p_value": 0.0001, "incremental_revenue": 84649.0,
    }])
    segments = pd.DataFrame([{
        "region": "North", "store_format": "Urban", "pairs": 5,
        "lift_pct": 0.10, "avg_incremental_weekly_revenue": 12000.0,
    }])
    cannibalization = pd.DataFrame([{"cannibalization_pct": -0.026}])
    risk = pd.DataFrame([{
        "project_id": "TST-001", "risk_score": 0.91, "risk_band": "HIGH",
        "actual_material_overrun": 1, "top_driver": "+avg_overrun_pct",
    }])
    model_metrics = pd.DataFrame([
        {"metric_name": "roc_auc", "metric_value": 0.91},
        {"metric_name": "pr_auc", "metric_value": 0.77},
        {"metric_name": "brier", "metric_value": 0.13},
        {"metric_name": "cutoff_pct", "metric_value": 0.25},
        {"metric_name": "top_quartile_overrun_rate", "metric_value": 0.67},
        {"metric_name": "bottom_quartile_overrun_rate", "metric_value": 0.0},
    ])

    document = report._render(
        summary, alerts, 10, experiment, segments, cannibalization, risk,
        "2024-12-31", model_metrics)

    assert "Promotion experiment" in document
    assert "Escalation priority (model)" in document
    assert "ROC AUC 0.910" in document
    assert "TST-001" in document
    assert "2024-12-31" in document

