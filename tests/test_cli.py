import pytest

import run_all


def test_parser_defaults():
    args = run_all.build_parser().parse_args([])
    assert args.critical is None
    assert args.warning is None
    assert args.skip_generate is False
    assert args.report is False
    assert args.notify is False
    assert args.skip_experiment is False
    assert args.skip_model is False
    assert args.export_bi is False


def test_parser_reads_flags():
    args = run_all.build_parser().parse_args(
        ["--critical", "0.08", "--warning", "0.04", "--skip-generate", "--report"])

    assert args.critical == 0.08
    assert args.warning == 0.04
    assert args.skip_generate is True
    assert args.report is True


def test_parser_reads_new_phase_flags():
    args = run_all.build_parser().parse_args(
        ["--skip-experiment", "--skip-model", "--export-bi"])

    assert args.skip_experiment is True
    assert args.skip_model is True
    assert args.export_bi is True


def test_help_exits_cleanly():
    with pytest.raises(SystemExit) as excinfo:
        run_all.build_parser().parse_args(["--help"])
    assert excinfo.value.code == 0


def test_invalid_config_returns_2(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("projects: []\n", encoding="utf-8")

    assert run_all.main(["--config", str(bad)]) == 2
