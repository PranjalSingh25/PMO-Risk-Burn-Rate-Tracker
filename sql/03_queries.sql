-- ============================================================
--  PMO Burn Risk Tracker - Demo Queries
--
--  Business questions answered from the warehouse. Each block
--  is run by scripts/sql_report.py, one statement at a time.
-- ============================================================

-- name: 1. Portfolio snapshot - ranked overruns
SELECT
    project_id,
    client,
    region,
    ROUND(pct_timeline_elapsed * 100, 1) AS timeline_pct,
    status_flag,
    ROUND(overrun_pct * 100, 2)          AS overrun_pct,
    projected_overrun_usd,
    health_score,
    RANK() OVER (ORDER BY overrun_pct DESC) AS overrun_rank
FROM (
    SELECT
        s.project_id,
        s.client,
        s.region,
        s.pct_timeline_elapsed,
        s.overrun_pct,
        s.projected_overrun_usd,
        s.health_score,
        CASE
            WHEN s.is_critical_overrun = 1 THEN 'CRITICAL'
            WHEN s.is_warning_overrun  = 1 THEN 'WARNING'
            ELSE 'ON TRACK'
        END AS status_flag
    FROM v_project_latest s
)
ORDER BY overrun_rank;

-- name: 2. Monthly burn trend with month-over-month change
SELECT
    project_id,
    month,
    planned_usd,
    actual_usd,
    variance_usd,
    ROUND(overrun_pct * 100, 2) AS overrun_pct,
    mom_change_usd
FROM v_monthly_burn
ORDER BY project_id, month;

-- name: 3. 7-day rolling actual spend vs plan (worst project)
WITH worst AS (
    SELECT project_id
    FROM v_project_latest
    ORDER BY overrun_pct DESC
    LIMIT 1
)
SELECT
    m.date,
    m.actual_daily_spend_usd,
    m.planned_daily_spend_usd,
    ROUND(AVG(m.actual_daily_spend_usd) OVER (
        ORDER BY m.date
        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS rolling_7d_avg_actual
FROM v_daily_metrics m
JOIN worst w USING (project_id)
ORDER BY m.date;

-- name: 4. Alert history - who tripped what, and when
SELECT
    alert_type,
    project_id,
    client,
    region,
    alert_date,
    deployment_status,
    overrun_pct,
    overrun_usd,
    projected_overrun_usd,
    health_score
FROM v_alert_log_enriched
ORDER BY CASE alert_type WHEN 'CRITICAL' THEN 0 ELSE 1 END, overrun_usd DESC;

-- name: 5. Pareto - cumulative share of projected overrun
WITH ranked AS (
    SELECT
        project_id,
        client,
        projected_overrun_usd,
        SUM(projected_overrun_usd) OVER (
            ORDER BY projected_overrun_usd DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_overrun,
        SUM(projected_overrun_usd) OVER () AS total_overrun
    FROM v_project_latest
)
SELECT
    project_id,
    client,
    projected_overrun_usd,
    ROUND(100.0 * running_overrun / NULLIF(total_overrun, 0), 1) AS cumulative_share_pct
FROM ranked
ORDER BY projected_overrun_usd DESC;
