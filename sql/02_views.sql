-- ============================================================
--  PMO Burn Risk Tracker - Analytical Views
--
--  All burn-rate math lives here, expressed as portable SQL:
--  CTEs, conditional aggregation, window functions
--  (SUM ... OVER, ROW_NUMBER, LAG, rolling frames).
-- ============================================================

DROP VIEW IF EXISTS v_alert_log_enriched;
DROP VIEW IF EXISTS v_project_latest;
DROP VIEW IF EXISTS v_alert_candidates;
DROP VIEW IF EXISTS v_monthly_burn;
DROP VIEW IF EXISTS v_daily_metrics;

-- ------------------------------------------------------------
--  v_daily_metrics
--  Daily grain with running totals, burn rate, overrun,
--  projected final spend and a 0-100 health score.
--
--  Thresholds are read from dim_settings (not hard-coded) so
--  thresholds can be tuned with a single UPDATE.
-- ------------------------------------------------------------

CREATE VIEW v_daily_metrics AS
WITH cfg AS (
    SELECT
        MAX(CASE WHEN setting_key = 'critical_overrun_threshold' THEN setting_value END) AS critical_threshold,
        MAX(CASE WHEN setting_key = 'warning_overrun_threshold'  THEN setting_value END) AS warning_threshold
    FROM dim_settings
),
base AS (
    SELECT
        f.project_id,
        f.date,
        f.deployment_status,
        f.planned_daily_spend_usd,
        f.actual_daily_spend_usd,
        f.hw_cost_actual_usd,
        f.hw_cost_planned_usd,
        f.labor_hours,
        f.shipping_delay_days,
        f.is_spike_day,
        d.month,
        d.iso_week AS week,
        d.day_of_week,
        d.is_weekend,
        p.client,
        p.region,
        p.fleet_size,
        p.start_date,
        p.end_date,
        p.total_planned_usd,
        CAST(julianday(f.date) - julianday(p.start_date) AS INTEGER) + 1 AS days_elapsed,
        CAST(julianday(p.end_date) - julianday(p.start_date) AS INTEGER) + 1 AS project_duration_days
    FROM fact_daily_telemetry f
    JOIN dim_projects p USING (project_id)
    JOIN dim_date     d ON d.date_key = f.date
),
running AS (
    SELECT
        b.*,
        ROUND(SUM(b.planned_daily_spend_usd) OVER (
            PARTITION BY b.project_id
            ORDER BY b.date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS cumulative_planned_usd,
        ROUND(SUM(b.actual_daily_spend_usd) OVER (
            PARTITION BY b.project_id
            ORDER BY b.date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS cumulative_actual_usd
    FROM base b
),
scored AS (
    SELECT
        r.*,
        ROUND(r.days_elapsed * 1.0 / r.project_duration_days, 4) AS pct_timeline_elapsed,
        ROUND(r.cumulative_actual_usd / r.cumulative_planned_usd, 4) AS burn_rate_pct,
        ROUND(ROUND(r.cumulative_actual_usd / r.cumulative_planned_usd, 4) - 1.0, 4) AS overrun_pct
    FROM running r
),
costed AS (
    SELECT
        s.*,
        ROUND(s.cumulative_actual_usd / NULLIF(s.pct_timeline_elapsed, 0), 2) AS projected_final_spend_usd
    FROM scored s
),
earned AS (
    -- Earned value uses the timeline as the progress proxy (no separate
    -- "% complete" field exists in the telemetry).
    SELECT
        c.*,
        ROUND(c.total_planned_usd * c.pct_timeline_elapsed, 2) AS earned_value_usd
    FROM costed c
),
evm AS (
    SELECT
        e.*,
        ROUND(e.earned_value_usd / NULLIF(e.cumulative_actual_usd, 0), 4) AS cpi,
        ROUND(e.earned_value_usd / NULLIF(e.cumulative_planned_usd, 0), 4) AS spi
    FROM earned e
),
forecast AS (
    SELECT
        v.*,
        ROUND(v.total_planned_usd / NULLIF(v.cpi, 0), 2) AS eac_usd
    FROM evm v
)
SELECT
    c.project_id,
    c.date,
    c.client,
    c.region,
    c.fleet_size,
    c.deployment_status,
    c.planned_daily_spend_usd,
    c.actual_daily_spend_usd,
    c.hw_cost_actual_usd,
    c.hw_cost_planned_usd,
    c.labor_hours,
    c.shipping_delay_days,
    c.cumulative_planned_usd,
    c.cumulative_actual_usd,
    c.is_spike_day,
    c.month,
    c.week,
    c.day_of_week,
    c.is_weekend,
    ROUND(c.actual_daily_spend_usd - c.planned_daily_spend_usd, 2) AS daily_spend_variance_usd,
    c.start_date AS project_start_date,
    c.end_date   AS project_end_date,
    c.total_planned_usd,
    c.days_elapsed,
    c.project_duration_days,
    c.pct_timeline_elapsed,
    c.burn_rate_pct,
    c.overrun_pct,
    CASE WHEN c.overrun_pct > cfg.critical_threshold THEN 1 ELSE 0 END AS is_critical_overrun,
    CASE WHEN c.overrun_pct > cfg.warning_threshold
          AND c.overrun_pct <= cfg.critical_threshold THEN 1 ELSE 0 END AS is_warning_overrun,
    c.projected_final_spend_usd,
    ROUND(c.projected_final_spend_usd - c.total_planned_usd, 2) AS projected_overrun_usd,
    c.earned_value_usd,
    c.cpi,
    c.spi,
    c.eac_usd,
    ROUND(c.total_planned_usd - c.eac_usd, 2) AS vac_usd,
    ROUND(MAX(c.eac_usd - c.cumulative_actual_usd, 0.0), 2) AS etc_usd,
    -- health score: -5 per 1% over budget (max -50), -3 per delay day (max -30)
    ROUND(MAX(
        100.0
        - MIN(MAX(c.overrun_pct, 0.0) * 100.0 * 5.0, 50.0)
        - MIN(c.shipping_delay_days * 3.0, 30.0),
        0.0), 1) AS health_score
FROM forecast c
CROSS JOIN cfg;

-- ------------------------------------------------------------
--  v_project_latest - latest row per project (ROW_NUMBER)
-- ------------------------------------------------------------

CREATE VIEW v_project_latest AS
WITH ranked AS (
    SELECT
        m.*,
        ROW_NUMBER() OVER (PARTITION BY m.project_id ORDER BY m.date DESC) AS rn
    FROM v_daily_metrics m
)
SELECT
    project_id, date, client, region, fleet_size, deployment_status,
    planned_daily_spend_usd, actual_daily_spend_usd,
    hw_cost_actual_usd, hw_cost_planned_usd, labor_hours,
    shipping_delay_days, cumulative_planned_usd, cumulative_actual_usd,
    is_spike_day, month, week, day_of_week, is_weekend,
    daily_spend_variance_usd, project_start_date, project_end_date,
    total_planned_usd, days_elapsed, project_duration_days,
    pct_timeline_elapsed, burn_rate_pct, overrun_pct,
    is_critical_overrun, is_warning_overrun,
    projected_final_spend_usd, projected_overrun_usd,
    earned_value_usd, cpi, spi, eac_usd, vac_usd, etc_usd,
    health_score
FROM ranked
WHERE rn = 1;

-- ------------------------------------------------------------
--  v_alert_candidates - first row each project crossed a
--  threshold, per alert type. Feeds dim_alert_log.
-- ------------------------------------------------------------

CREATE VIEW v_alert_candidates AS
WITH flagged AS (
    SELECT
        m.*,
        CASE
            WHEN m.is_critical_overrun = 1 THEN 'CRITICAL'
            WHEN m.is_warning_overrun  = 1 THEN 'WARNING'
        END AS alert_type
    FROM v_daily_metrics m
),
ranked AS (
    SELECT
        f.*,
        ROW_NUMBER() OVER (
            PARTITION BY f.project_id, f.alert_type
            ORDER BY f.date) AS rn
    FROM flagged f
    WHERE f.alert_type IS NOT NULL
)
SELECT *
FROM ranked
WHERE rn = 1;

-- ------------------------------------------------------------
--  v_alert_log_enriched - alert events joined back to the dim
-- ------------------------------------------------------------

CREATE VIEW v_alert_log_enriched AS
SELECT
    a.alert_id,
    a.alert_type,
    a.project_id,
    p.client,
    p.region,
    a.alert_date,
    a.deployment_status,
    a.overrun_pct,
    a.overrun_usd,
    a.projected_overrun_usd,
    a.health_score
FROM dim_alert_log a
JOIN dim_projects p USING (project_id)
ORDER BY CASE a.alert_type WHEN 'CRITICAL' THEN 0 ELSE 1 END, a.project_id;

-- ------------------------------------------------------------
--  v_monthly_burn - monthly rollup with month-over-month change
-- ------------------------------------------------------------

CREATE VIEW v_monthly_burn AS
WITH monthly AS (
    SELECT
        project_id,
        substr(date, 1, 7) AS month,
        ROUND(SUM(planned_daily_spend_usd), 2) AS planned_usd,
        ROUND(SUM(actual_daily_spend_usd), 2)  AS actual_usd
    FROM fact_daily_telemetry
    GROUP BY project_id, substr(date, 1, 7)
)
SELECT
    m.project_id,
    p.client,
    m.month,
    m.planned_usd,
    m.actual_usd,
    ROUND(m.actual_usd - m.planned_usd, 2) AS variance_usd,
    ROUND(m.actual_usd / m.planned_usd - 1.0, 4) AS overrun_pct,
    ROUND(m.actual_usd - LAG(m.actual_usd) OVER (
        PARTITION BY m.project_id ORDER BY m.month), 2) AS mom_change_usd
FROM monthly m
JOIN dim_projects p USING (project_id);
