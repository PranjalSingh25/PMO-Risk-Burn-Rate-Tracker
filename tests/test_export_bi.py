import pandas as pd

from config import load_config
from export_bi import export_bi


def test_export_bi_writes_core_files(warehouse, tmp_path):
    paths = export_bi(load_config(), db_path=warehouse, output_dir=tmp_path, verbose=False)

    assert paths["project_summary"].exists()
    assert paths["monthly_burn"].exists()
    assert paths["alerts"].exists()
    assert paths["experiment_lift"].exists()
    assert paths["experiment_segments"].exists()
    assert paths["risk_scores"].exists()

    summary = pd.read_csv(paths["project_summary"])
    assert len(summary) == 2
    assert "project_id" in summary.columns

    monthly = pd.read_csv(paths["monthly_burn"])
    assert not monthly.empty
