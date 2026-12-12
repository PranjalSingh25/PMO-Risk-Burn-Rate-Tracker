"""
PMO Burn Risk Tracker - entry point.

Runs the six phases, the optional quality gate, the promotion
experiment, the overrun-risk model, the HTML report, Tableau/Power BI
exports and Slack notification. CLI flags override environment variables,
which override config/pmo.yaml.
"""

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR / "scripts"))

from config import apply_cli_overrides, load_config  # noqa: E402
from generate_data import main as phase1  # noqa: E402
from pipeline import run_pipeline as phase2  # noqa: E402
from alerts import run_alerts as phase3  # noqa: E402
from sql_report import run_sql_report as phase4  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_all.py",
        description=(
            "Simulate telemetry, clean it, load the SQLite warehouse, "
            "run burn-rate alerts, the data quality gate and optional outputs."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--config", metavar="PATH",
                        help="YAML config file (default: config/pmo.yaml)")
    parser.add_argument("--critical", type=float, metavar="RATIO",
                        help="critical overrun threshold, e.g. 0.10")
    parser.add_argument("--warning", type=float, metavar="RATIO",
                        help="warning overrun threshold, e.g. 0.05")
    parser.add_argument("--project", metavar="ID",
                        help="only print this project in phases 3 and 4")
    parser.add_argument("--skip-generate", action="store_true",
                        help="reuse the existing raw/clean CSV files")
    parser.add_argument("--no-validate", action="store_true",
                        help="skip the SQL-vs-pandas parity check")
    parser.add_argument("--skip-quality", action="store_true",
                        help="skip the data quality gate")
    parser.add_argument("--report", action="store_true",
                        help="write the standalone HTML report")
    parser.add_argument("--notify", action="store_true",
                        help="send the Slack digest (dry-run without a webhook)")
    parser.add_argument("--skip-experiment", action="store_true",
                        help="skip the promotion experiment phase")
    parser.add_argument("--skip-model", action="store_true",
                        help="skip the overrun-risk model phase")
    parser.add_argument("--export-bi", action="store_true",
                        help="write Tableau/Power BI ready extracts")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        config = apply_cli_overrides(load_config(args.config),
                                     args.critical, args.warning)
    except ValueError as exc:
        print(f"Config error: {exc}")
        return 2

    print("=" * 65)
    print("  PMO TRACKER: Burn-Rate & Risk Alert System")
    print("=" * 65)
    print(f"  Projects   : {len(config['projects'])}")
    print(f"  Thresholds : CRITICAL > {config['thresholds']['critical_overrun']:.0%}, "
          f"WARNING > {config['thresholds']['warning_overrun']:.0%}")

    if not args.skip_generate:
        print("\n-- Phase 1: Data Simulation --")
        phase1(config)

        print("\n-- Phase 2: Processing Pipeline --")
        phase2()
    else:
        print("\n-- Phases 1-2 skipped (reusing existing CSVs) --")

    print("\n-- Phase 3: SQL Warehouse, Burn-Rate Engine & Alerts --")
    metrics, alerts, summary = phase3(
        config, project=args.project, validate=not args.no_validate)

    if not args.skip_quality:
        from data_quality import run_quality_checks

        print("\n-- Data Quality Gate --")
        if not run_quality_checks():
            print("\n  Quality gate failed - stopping before publish.")
            return 1

    print("\n-- Phase 4: SQL Report --")
    phase4()

    if not args.skip_experiment:
        print("\n-- Phase 5: Promotion Experiment --")
        from experiment import run_experiment
        run_experiment(config)

    if not args.skip_model:
        print("\n-- Phase 6: Overrun-Risk Model --")
        from risk_model import run_risk_model
        run_risk_model(config)

    if args.report:
        from report import build_report
        build_report(config, summary=summary, alerts=alerts)

    if args.export_bi:
        from export_bi import export_bi
        export_bi(config)

    if args.notify:
        from notify import notify_alerts
        notify_alerts(alerts, config)

    print("\n" + "=" * 65)
    print("  All phases complete.")
    print("  Output files in /output/ -- import to Power BI or Tableau")
    print("  Warehouse: /data/pmo.db -- open in DB Browser for SQLite")
    print("=" * 65)
    return 0


if __name__ == "__main__":
    sys.exit(main())
