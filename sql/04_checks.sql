-- ============================================================
--  PMO Burn Risk Tracker - Data Quality Checks
--
--  Every statement returns the rows that VIOLATE the rule.
--  Zero rows = healthy. scripts/data_quality.py runs them all
--  and fails the build when anything comes back.
-- ============================================================

-- name: non-positive planned daily spend
SELECT project_id, date, planned_daily_spend_usd
FROM fact_daily_telemetry
WHERE planned_daily_spend_usd <= 0;

-- name: negative actual spend
SELECT project_id, date, actual_daily_spend_usd
FROM fact_daily_telemetry
WHERE actual_daily_spend_usd < 0;

-- name: negative costs or hours
SELECT project_id, date, hw_cost_actual_usd, hw_cost_planned_usd, labor_hours
FROM fact_daily_telemetry
WHERE hw_cost_actual_usd < 0
   OR hw_cost_planned_usd < 0
   OR labor_hours < 0;

-- name: orphan fact rows (no project dimension)
SELECT f.project_id, f.date
FROM fact_daily_telemetry f
LEFT JOIN dim_projects p USING (project_id)
WHERE p.project_id IS NULL;

-- name: projects with missing or extra daily rows
SELECT
    p.project_id,
    CAST(julianday(p.end_date) - julianday(p.start_date) AS INTEGER) + 1 AS expected_days,
    COUNT(f.date) AS fact_days
FROM dim_projects p
LEFT JOIN fact_daily_telemetry f USING (project_id)
GROUP BY p.project_id
HAVING COUNT(f.date) <> CAST(julianday(p.end_date) - julianday(p.start_date) AS INTEGER) + 1;

-- name: planned totals disagree with project dimension
SELECT
    f.project_id,
    ROUND(SUM(f.planned_daily_spend_usd), 2) AS fact_total_usd,
    p.total_planned_usd
FROM fact_daily_telemetry f
JOIN dim_projects p USING (project_id)
GROUP BY f.project_id
HAVING ABS(SUM(f.planned_daily_spend_usd) - p.total_planned_usd) > 0.05;

-- name: projects missing from KPI snapshot
SELECT p.project_id
FROM dim_projects p
LEFT JOIN kpi_project_snapshot s USING (project_id)
WHERE s.project_id IS NULL;

-- name: snapshot stale versus latest fact date
SELECT
    s.project_id,
    s.as_of_date,
    MAX(f.date) AS latest_fact_date
FROM kpi_project_snapshot s
JOIN fact_daily_telemetry f USING (project_id)
GROUP BY s.project_id
HAVING s.as_of_date <> MAX(f.date);

-- name: alerts outside the project window
SELECT a.project_id, a.alert_date, p.start_date, p.end_date
FROM dim_alert_log a
JOIN dim_projects p USING (project_id)
WHERE a.alert_date < p.start_date
   OR a.alert_date > p.end_date;

-- name: implausible burn rate
SELECT project_id, date, burn_rate_pct
FROM v_daily_metrics
WHERE burn_rate_pct <= 0
   OR burn_rate_pct > 5;

-- name: snapshot metrics out of range
SELECT project_id, pct_timeline_elapsed, health_score, cpi, spi
FROM kpi_project_snapshot
WHERE pct_timeline_elapsed < 0
   OR pct_timeline_elapsed > 1
   OR health_score < 0
   OR health_score > 100
   OR cpi IS NULL
   OR spi IS NULL
   OR cpi <= 0
   OR spi <= 0;

-- name: negative totals in the KPI snapshot
SELECT project_id, cumulative_planned_usd, cumulative_actual_usd, eac_usd, etc_usd
FROM kpi_project_snapshot
WHERE cumulative_planned_usd <= 0
   OR cumulative_actual_usd < 0
   OR eac_usd <= 0
   OR etc_usd < -0.01;
