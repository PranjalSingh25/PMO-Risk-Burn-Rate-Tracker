-- ============================================================
--  Overrun-Risk Model - Feature Layer
--
--  Runs against either the training warehouse (data/history.db)
--  or the live warehouse (data/pmo.db). Features are computed
--  only from the first N% of each project timeline, so the
--  outcome cannot leak into the predictors.
-- ============================================================

DROP VIEW IF EXISTS v_model_training;
DROP VIEW IF EXISTS v_project_outcomes;
DROP VIEW IF EXISTS v_project_early_features;

INSERT OR IGNORE INTO dim_settings (setting_key, setting_value)
VALUES ('model_cutoff_pct', 0.25);

INSERT OR IGNORE INTO dim_settings (setting_key, setting_value)
VALUES ('model_material_overrun_pct', 0.04);

CREATE VIEW v_project_early_features AS
WITH params AS (
    SELECT COALESCE(
        MAX(CASE WHEN setting_key = 'model_cutoff_pct' THEN setting_value END),
        0.25) AS cutoff
    FROM dim_settings
),
ranked AS (
    SELECT
        m.*,
        ROW_NUMBER() OVER (PARTITION BY m.project_id ORDER BY m.date) AS rn,
        COUNT(*) OVER (PARTITION BY m.project_id) AS n_days
    FROM v_daily_metrics m
),
early AS (
    SELECT r.*
    FROM ranked r
    CROSS JOIN params p
    WHERE r.rn <= MAX(1, CAST(r.n_days * p.cutoff AS INTEGER))
),
with_n AS (
    SELECT e.*, MAX(e.rn) OVER (PARTITION BY e.project_id) AS early_n
    FROM early e
),
aggregated AS (
    SELECT
        project_id,
        MAX(early_n) AS early_days,
        MAX(pct_timeline_elapsed) AS early_pct_timeline,
        AVG(overrun_pct) AS avg_overrun_pct,
        MAX(overrun_pct) AS max_overrun_pct,
        AVG(ABS(daily_spend_variance_usd)) AS avg_abs_variance_usd,
        SUM(is_spike_day) AS spike_days,
        MAX(shipping_delay_days) AS max_delay_days,
        AVG(actual_daily_spend_usd) AS avg_daily_actual,
        SUM(hw_cost_actual_usd) / NULLIF(SUM(actual_daily_spend_usd), 0) AS hw_share,
        MAX(fleet_size) AS fleet_size,
        MAX(region) AS region,
        MAX(total_planned_usd) AS total_planned_usd,
        MAX(planned_daily_spend_usd) AS planned_daily_spend_usd,
        MAX(project_duration_days) AS project_duration_days,
        AVG(CASE WHEN rn > early_n / 2.0 THEN daily_spend_variance_usd END)
            - AVG(CASE WHEN rn <= early_n / 2.0 THEN daily_spend_variance_usd END)
            AS burn_trend
    FROM with_n
    GROUP BY project_id
),
latest AS (
    SELECT * FROM (
        SELECT
            w.*,
            ROW_NUMBER() OVER (PARTITION BY w.project_id ORDER BY w.rn DESC) AS rev
        FROM with_n w
    )
    WHERE rev = 1
)
SELECT
    a.project_id,
    a.early_days,
    a.early_pct_timeline,
    l.burn_rate_pct AS early_burn_rate,
    l.overrun_pct AS early_overrun_pct,
    a.avg_overrun_pct,
    a.max_overrun_pct,
    a.avg_abs_variance_usd,
    a.spike_days,
    a.max_delay_days,
    a.avg_daily_actual,
    a.hw_share,
    a.fleet_size,
    a.region,
    a.total_planned_usd,
    a.planned_daily_spend_usd,
    a.project_duration_days,
    a.burn_trend
FROM aggregated a
JOIN latest l USING (project_id);

CREATE VIEW v_project_outcomes AS
WITH daily AS (
    SELECT
        project_id,
        MAX(is_critical_overrun) AS ever_critical,
        MAX(overrun_pct) AS max_overrun_pct
    FROM v_daily_metrics
    GROUP BY project_id
),
threshold AS (
    SELECT COALESCE(
        MAX(CASE WHEN setting_key = 'model_material_overrun_pct'
                 THEN CAST(setting_value AS REAL) END),
        0.04) AS material_pct
    FROM dim_settings
)
SELECT
    d.project_id,
    d.ever_critical,
    d.max_overrun_pct,
    l.overrun_pct AS final_overrun_pct,
    l.health_score AS final_health_score,
    CASE WHEN l.overrun_pct > (SELECT material_pct FROM threshold)
         THEN 1 ELSE 0 END AS material_overrun
FROM daily d
JOIN v_project_latest l USING (project_id);

CREATE VIEW v_model_training AS
SELECT
    f.*,
    o.ever_critical,
    o.material_overrun,
    o.final_overrun_pct,
    o.final_health_score
FROM v_project_early_features f
JOIN v_project_outcomes o USING (project_id);
