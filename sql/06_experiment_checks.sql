-- ============================================================
--  Promotion Experiment - Data Quality Checks
--
--  Every statement returns rows that VIOLATE the rule.
--  Zero rows = healthy.
-- ============================================================

-- name: experiment metadata missing
SELECT 1 AS missing_experiment
WHERE NOT EXISTS (SELECT 1 FROM dim_experiment);

-- name: inference results missing
SELECT 1 AS missing_results
WHERE NOT EXISTS (SELECT 1 FROM experiment_results);

-- name: store count does not match the configured design
SELECT COUNT(*) AS stores,
       SUM(CASE WHEN role IN ('treatment', 'control') THEN 1 ELSE 0 END) AS paired_stores,
       SUM(CASE WHEN role LIKE 'spillover%' THEN 1 ELSE 0 END) AS spillover_stores
FROM dim_stores
HAVING COUNT(*) <> (SELECT expected_pairs * 2 + expected_spillover FROM dim_experiment)
    OR SUM(CASE WHEN role IN ('treatment', 'control') THEN 1 ELSE 0 END)
       <> (SELECT expected_pairs * 2 FROM dim_experiment)
    OR SUM(CASE WHEN role LIKE 'spillover%' THEN 1 ELSE 0 END)
       <> (SELECT expected_spillover FROM dim_experiment);

-- name: pairs without exactly one treatment and one control
SELECT pair_id,
       SUM(CASE WHEN role = 'treatment' THEN 1 ELSE 0 END) AS treatments,
       SUM(CASE WHEN role = 'control' THEN 1 ELSE 0 END) AS controls
FROM dim_stores
WHERE pair_id IS NOT NULL
GROUP BY pair_id
HAVING treatments <> 1 OR controls <> 1;

-- name: stores without a complete pre and test period
SELECT s.store_id, s.role,
       COUNT(f.week_no) AS weeks,
       SUM(CASE WHEN f.phase = 'pre' THEN 1 ELSE 0 END) AS pre_weeks,
       SUM(CASE WHEN f.phase = 'test' THEN 1 ELSE 0 END) AS test_weeks
FROM dim_stores s
LEFT JOIN fact_experiment_weekly f USING (store_id)
GROUP BY s.store_id, s.role
HAVING weeks <> (SELECT pre_weeks + test_weeks FROM dim_experiment)
    OR pre_weeks <> (SELECT pre_weeks FROM dim_experiment)
    OR test_weeks <> (SELECT test_weeks FROM dim_experiment);

-- name: weekly rows outside the experiment window
SELECT f.store_id, f.week_no
FROM fact_experiment_weekly f
WHERE f.week_no < 1
   OR f.week_no > (SELECT pre_weeks + test_weeks FROM dim_experiment);

-- name: negative revenue or transactions
SELECT store_id, week_start, revenue_usd, transactions
FROM fact_experiment_weekly
WHERE revenue_usd < 0 OR transactions < 0;

-- name: spillover store points at a non-treatment store
SELECT s.store_id, s.role, s.nearby_treatment_id, n.role AS nearby_role
FROM dim_stores s
LEFT JOIN dim_stores n ON n.store_id = s.nearby_treatment_id
WHERE s.role = 'spillover_near'
  AND (n.role IS NULL OR n.role <> 'treatment');

-- name: nearby control missing from cannibalization view
SELECT near_stores, far_stores
FROM v_cannibalization
WHERE near_stores <> (SELECT expected_spillover / 2 FROM dim_experiment)
   OR far_stores <> (SELECT expected_spillover / 2 FROM dim_experiment);
