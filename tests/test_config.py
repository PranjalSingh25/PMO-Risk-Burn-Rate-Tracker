import pytest
import yaml

from config import ConfigError, apply_cli_overrides, load_config


def _project(**overrides):
    project = {
        "project_id": "T-1",
        "client": "Test Client",
        "start_date": "2024-01-01",
        "end_date": "2024-01-10",
        "planned_daily_budget": 100,
        "fleet_size": 2,
        "region": "APAC",
    }
    project.update(overrides)
    return project


def _write(tmp_path, data) -> str:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return str(path)


def test_default_config_loads():
    config = load_config()
    assert len(config["projects"]) == 7
    assert config["thresholds"]["critical_overrun"] == 0.10
    assert config["thresholds"]["warning_overrun"] == 0.05
    assert config["experiment"]["pairs"] == 50
    assert config["experiment"]["spillover_stores"] == 40
    assert config["model"]["cutoff_pct"] == 0.25
    assert config["model"]["material_overrun_pct"] == 0.04
    assert 0 < config["model"]["risk_low"] < config["model"]["risk_high"] < 1


def test_env_overrides_thresholds(monkeypatch):
    monkeypatch.setenv("PMO_CRITICAL_THRESHOLD", "0.2")
    config = load_config()
    assert config["thresholds"]["critical_overrun"] == 0.2


def test_cli_overrides_win(monkeypatch):
    monkeypatch.setenv("PMO_CRITICAL_THRESHOLD", "0.2")
    config = apply_cli_overrides(load_config(), critical=0.15, warning=0.07)
    assert config["thresholds"]["critical_overrun"] == 0.15
    assert config["thresholds"]["warning_overrun"] == 0.07


def test_missing_projects_rejected(tmp_path):
    path = _write(tmp_path, {"thresholds": {}})
    with pytest.raises(ConfigError, match="at least one project"):
        load_config(path)


def test_duplicate_project_ids_rejected(tmp_path):
    path = _write(tmp_path, {"projects": [_project(), _project()]})
    with pytest.raises(ConfigError, match="duplicate project_id"):
        load_config(path)


def test_inverted_thresholds_rejected(tmp_path):
    path = _write(tmp_path, {
        "projects": [_project()],
        "thresholds": {"critical_overrun": 0.05, "warning_overrun": 0.10},
    })
    with pytest.raises(ConfigError, match="warning_overrun"):
        load_config(path)


def test_bad_dates_rejected(tmp_path):
    path = _write(tmp_path, {"projects": [_project(end_date="2023-12-31")]})
    with pytest.raises(ConfigError, match="end_date"):
        load_config(path)


def test_invalid_material_overrun_rejected(tmp_path):
    path = _write(tmp_path, {
        "projects": [_project()],
        "model": {"material_overrun_pct": 1.5},
    })
    with pytest.raises(ConfigError, match="material_overrun_pct"):
        load_config(path)
