from pipeline import run_pipeline

RAW_COLUMNS = [
    "date", "project_id", "client", "region", "fleet_size",
    "deployment_status", "planned_daily_spend_usd", "actual_daily_spend_usd",
    "hw_cost_actual_usd", "hw_cost_planned_usd", "labor_hours",
    "shipping_delay_days", "cumulative_planned_usd", "cumulative_actual_usd",
    "is_spike_day",
]


def test_pipeline_cleans_enriches_and_validates(tmp_path, clean_dataset):
    raw = clean_dataset[RAW_COLUMNS].copy()
    raw.loc[0, "labor_hours"] = None
    raw.loc[1, "actual_daily_spend_usd"] = 50000.0

    raw_path = tmp_path / "raw.csv"
    clean_path = tmp_path / "clean.csv"
    raw.to_csv(raw_path, index=False)

    df = run_pipeline(raw_path, clean_path)

    assert clean_path.exists()
    assert df["labor_hours"].isnull().sum() == 0
    assert df["actual_daily_spend_usd"].max() < 50000

    for column in (
        "cumulative_actual_usd", "cumulative_planned_usd",
        "month", "week", "day_of_week", "is_weekend",
        "pct_timeline_elapsed", "daily_spend_variance_usd",
    ):
        assert column in df.columns

    for _, group in df.groupby("project_id"):
        ordered = group.sort_values("date")
        assert ordered["cumulative_actual_usd"].is_monotonic_increasing
        assert ordered["cumulative_planned_usd"].is_monotonic_increasing
