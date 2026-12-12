"""
Configuration loading for the PMO tracker.

Precedence (highest first): CLI flags -> environment variables -> YAML.
The defaults below match the original hard-coded values, so a missing
config file still produces the same dataset and alerts.
"""

import os
from datetime import datetime
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config" / "pmo.yaml"

DEFAULT_THRESHOLDS = {
    "critical_overrun": 0.10,
    "warning_overrun": 0.05,
}

DEFAULT_NOTIFY = {
    "channel": "slack",
    "min_severity": "CRITICAL",
    "webhook_env": "PMO_SLACK_WEBHOOK_URL",
}

DEFAULT_REPORT = {
    "output_path": "output/pmo_report.html",
    "max_alerts": 10,
}

DEFAULT_EXPERIMENT = {
    "seed": 42,
    "pairs": 50,
    "spillover_stores": 40,
    "pre_weeks": 8,
    "test_weeks": 8,
    "base_lift": 0.08,
    "cannibalization": -0.025,
    "start_date": "2025-01-06",
}

DEFAULT_MODEL = {
    "history_projects": 120,
    "seed": 7,
    "cutoff_pct": 0.25,
    "material_overrun_pct": 0.04,
    "cv_folds": 5,
    "risk_high": 0.45,
    "risk_low": 0.22,
}

REQUIRED_PROJECT_FIELDS = (
    "project_id", "client", "start_date", "end_date",
    "planned_daily_budget", "fleet_size", "region",
)


class ConfigError(ValueError):
    """Raised when the configuration file is missing or invalid."""


def _merge(base: dict, override: dict | None) -> dict:
    merged = dict(base)
    if override:
        merged.update({k: v for k, v in override.items() if v is not None})
    return merged


def _parse_date(value: str, field: str, project_id: str) -> datetime:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d")
    except (TypeError, ValueError) as exc:
        raise ConfigError(
            f"project {project_id}: {field} must be YYYY-MM-DD, got {value!r}"
        ) from exc


def _validate(config: dict) -> dict:
    projects = config.get("projects")
    if not projects:
        raise ConfigError("config must define at least one project")

    seen = set()
    for project in projects:
        missing = [field for field in REQUIRED_PROJECT_FIELDS if field not in project]
        if missing:
            raise ConfigError(
                f"project {project.get('project_id', '?')} is missing: {', '.join(missing)}"
            )

        project_id = project["project_id"]
        if project_id in seen:
            raise ConfigError(f"duplicate project_id: {project_id}")
        seen.add(project_id)

        start = _parse_date(project["start_date"], "start_date", project_id)
        end = _parse_date(project["end_date"], "end_date", project_id)
        if end <= start:
            raise ConfigError(f"project {project_id}: end_date must be after start_date")

        if float(project["planned_daily_budget"]) <= 0:
            raise ConfigError(f"project {project_id}: planned_daily_budget must be > 0")
        if int(project["fleet_size"]) <= 0:
            raise ConfigError(f"project {project_id}: fleet_size must be > 0")

    thresholds = config["thresholds"]
    warning = float(thresholds["warning_overrun"])
    critical = float(thresholds["critical_overrun"])
    if not 0 < warning < critical < 1:
        raise ConfigError(
            "thresholds require 0 < warning_overrun < critical_overrun < 1 "
            f"(got warning={warning}, critical={critical})"
        )

    experiment = config["experiment"]
    if int(experiment["pairs"]) <= 0:
        raise ConfigError("experiment.pairs must be > 0")
    if int(experiment["spillover_stores"]) < 0:
        raise ConfigError("experiment.spillover_stores cannot be negative")
    if int(experiment["spillover_stores"]) % 2:
        raise ConfigError("experiment.spillover_stores must be even (near/far split)")
    if int(experiment["pre_weeks"]) <= 0 or int(experiment["test_weeks"]) <= 0:
        raise ConfigError("experiment pre_weeks and test_weeks must be > 0")
    if not 0 < float(experiment["base_lift"]) < 1:
        raise ConfigError("experiment.base_lift must be between 0 and 1")
    if not -1 < float(experiment["cannibalization"]) < 0:
        raise ConfigError("experiment.cannibalization must be between -1 and 0")
    _parse_date(experiment["start_date"], "start_date", "experiment")

    model = config["model"]
    if int(model["history_projects"]) < 30:
        raise ConfigError("model.history_projects must be >= 30 for cross-validation")
    if not 0.05 <= float(model["cutoff_pct"]) <= 0.5:
        raise ConfigError("model.cutoff_pct must be between 0.05 and 0.5")
    if not 0 < float(model["material_overrun_pct"]) < 1:
        raise ConfigError("model.material_overrun_pct must be between 0 and 1")
    if int(model["cv_folds"]) < 3:
        raise ConfigError("model.cv_folds must be >= 3")
    high = float(model["risk_high"])
    low = float(model["risk_low"])
    if not 0 < low < high < 1:
        raise ConfigError(
            "model risk bands require 0 < risk_low < risk_high < 1 "
            f"(got low={low}, high={high})"
        )

    return config


def load_config(path: str | Path | None = None, use_env: bool = True) -> dict:
    """Load the YAML config, fill defaults, and validate it."""
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise ConfigError(f"config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"config file must contain a mapping: {config_path}")

    config = {
        "projects": raw.get("projects"),
        "thresholds": _merge(DEFAULT_THRESHOLDS, raw.get("thresholds")),
        "notify": _merge(DEFAULT_NOTIFY, raw.get("notify")),
        "report": _merge(DEFAULT_REPORT, raw.get("report")),
        "experiment": _merge(DEFAULT_EXPERIMENT, raw.get("experiment")),
        "model": _merge(DEFAULT_MODEL, raw.get("model")),
    }

    if use_env:
        if os.getenv("PMO_CRITICAL_THRESHOLD"):
            config["thresholds"]["critical_overrun"] = float(os.environ["PMO_CRITICAL_THRESHOLD"])
        if os.getenv("PMO_WARNING_THRESHOLD"):
            config["thresholds"]["warning_overrun"] = float(os.environ["PMO_WARNING_THRESHOLD"])

    return _validate(config)


def apply_cli_overrides(config: dict, critical: float | None = None,
                        warning: float | None = None) -> dict:
    """Apply parsed CLI flags on top of a loaded config."""
    if critical is not None:
        config["thresholds"]["critical_overrun"] = float(critical)
    if warning is not None:
        config["thresholds"]["warning_overrun"] = float(warning)
    return _validate(config)


def resolve_path(value: str | Path) -> Path:
    """Resolve a config path relative to the repository root."""
    path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path
