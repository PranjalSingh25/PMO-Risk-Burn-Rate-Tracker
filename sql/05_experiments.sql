-- ============================================================
--  PMO Burn Risk Tracker - Promotion Experiment Mart
--
--  Second analysis domain in the same warehouse:
--    dim_experiment + dim_stores -> fact_experiment_weekly
--
--  Design: 50 matched pairs (treatment + control) plus 20
--  spillover-only stores. Ten sit near a treated store and ten
--  are far controls, so cannibalization is measured separately
--  from the primary paired lift estimate.
-- ============================================================

DROP VIEW IF EXISTS v_cannibalization;
DROP VIEW IF EXISTS v_experiment_segments;
DROP VIEW IF EXISTS v_experiment_lift;
DROP VIEW IF EXISTS v_experiment_store_lift;
DROP TABLE IF EXISTS experiment_results;
DROP TABLE IF EXISTS fact_experiment_weekly;
DROP TABLE IF EXISTS dim_stores;
DROP TABLE IF EXISTS dim_experiment;

CREATE TABLE dim_experiment (
    experiment_id     TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    start_date        TEXT NOT NULL CHECK (date(start_date) IS NOT NULL),
    pre_weeks         INTEGER NOT NULL CHECK (pre_weeks > 0),
    test_weeks        INTEGER NOT NULL CHECK (test_weeks > 0),
    expected_pairs    INTEGER NOT NULL CHECK (expected_pairs > 0),
    expected_spillover INTEGER NOT NULL CHECK (expected_spillover >= 0)
);

-- Inference results written by scripts/experiment.py (scipy).
CREATE TABLE experiment_results (
    experiment_id            TEXT PRIMARY KEY,
    pairs                    INTEGER NOT NULL,
    treatment_change         REAL NOT NULL,
    control_change           REAL NOT NULL,
    lift_pct                 REAL NOT NULL,
    ci_low                   REAL NOT NULL,
    ci_high                  REAL NOT NULL,
    p_value                  REAL NOT NULL CHECK (p_value BETWEEN 0 AND 1),
    welch_p_value            REAL NOT NULL CHECK (welch_p_value BETWEEN 0 AND 1),
    incremental_revenue      REAL NOT NULL,
    incremental_ci_low       REAL NOT NULL,
    incremental_ci_high      REAL NOT NULL,
    cannibalization_pct      REAL,
    cannibalization_ci_low   REAL,
    cannibalization_ci_high  REAL,
    net_dense_lift           REAL,
    FOREIGN KEY (experiment_id) REFERENCES dim_experiment (experiment_id)
);

CREATE TABLE dim_stores (
    store_id                TEXT PRIMARY KEY,
    pair_id                 TEXT,
    role                    TEXT NOT NULL CHECK (
                                role IN ('treatment', 'control',
                                         'spillover_near', 'spillover_far')),
    store_format            TEXT NOT NULL,
    region                  TEXT NOT NULL,
    size_sqft               INTEGER NOT NULL CHECK (size_sqft > 0),
    baseline_weekly_revenue REAL NOT NULL CHECK (baseline_weekly_revenue > 0),
    nearby_treatment_id     TEXT,

    CHECK (
        (role IN ('treatment', 'control') AND pair_id IS NOT NULL)
        OR (role IN ('spillover_near', 'spillover_far') AND pair_id IS NULL)
    ),
    CHECK (
        (role = 'spillover_near' AND nearby_treatment_id IS NOT NULL)
        OR (role <> 'spillover_near' AND nearby_treatment_id IS NULL)
    ),
    FOREIGN KEY (nearby_treatment_id) REFERENCES dim_stores (store_id)
);

CREATE UNIQUE INDEX idx_pair_role ON dim_stores (pair_id, role)
    WHERE pair_id IS NOT NULL;
CREATE INDEX idx_store_role ON dim_stores (role);
CREATE INDEX idx_store_nearby ON dim_stores (nearby_treatment_id);

CREATE TABLE fact_experiment_weekly (
    store_id    TEXT NOT NULL,
    week_start  TEXT NOT NULL CHECK (date(week_start) IS NOT NULL),
    week_no     INTEGER NOT NULL CHECK (week_no > 0),
    phase       TEXT NOT NULL CHECK (phase IN ('pre', 'test')),
    revenue_usd REAL NOT NULL CHECK (revenue_usd >= 0),
    transactions INTEGER NOT NULL CHECK (transactions >= 0),

    PRIMARY KEY (store_id, week_start),
    FOREIGN KEY (store_id) REFERENCES dim_stores (store_id)
);

CREATE INDEX idx_experiment_phase ON fact_experiment_weekly (phase);

-- ------------------------------------------------------------
--  Per-store pre/post change
-- ------------------------------------------------------------

CREATE VIEW v_experiment_store_lift AS
WITH phase_avg AS (
    SELECT
        store_id,
        AVG(CASE WHEN phase = 'pre'  THEN revenue_usd END) AS pre_avg,
        AVG(CASE WHEN phase = 'test' THEN revenue_usd END) AS test_avg,
        SUM(CASE WHEN phase = 'pre'  THEN 1 ELSE 0 END) AS pre_weeks,
        SUM(CASE WHEN phase = 'test' THEN 1 ELSE 0 END) AS test_weeks
    FROM fact_experiment_weekly
    GROUP BY store_id
)
SELECT
    s.store_id,
    s.pair_id,
    s.role,
    s.store_format,
    s.region,
    s.size_sqft,
    s.baseline_weekly_revenue,
    s.nearby_treatment_id,
    ROUND(p.pre_avg, 2) AS pre_avg_revenue,
    ROUND(p.test_avg, 2) AS test_avg_revenue,
    ROUND(p.test_avg / NULLIF(p.pre_avg, 0) - 1.0, 4) AS pct_change,
    p.pre_weeks,
    p.test_weeks
FROM dim_stores s
JOIN phase_avg p USING (store_id);

-- ------------------------------------------------------------
--  Paired difference-in-differences lift
-- ------------------------------------------------------------

CREATE VIEW v_experiment_lift AS
WITH paired AS (
    SELECT
        t.pair_id,
        t.store_id AS treatment_store_id,
        c.store_id AS control_store_id,
        t.pct_change AS treatment_change,
        c.pct_change AS control_change,
        t.pre_avg_revenue AS treatment_pre_avg,
        t.test_avg_revenue AS treatment_test_avg,
        c.pre_avg_revenue AS control_pre_avg,
        c.test_avg_revenue AS control_test_avg
    FROM v_experiment_store_lift t
    JOIN v_experiment_store_lift c
      ON c.pair_id = t.pair_id
     AND c.role = 'control'
    WHERE t.role = 'treatment'
),
incremental AS (
    SELECT
        p.*,
        p.treatment_change - p.control_change AS pair_lift,
        p.treatment_test_avg
            - p.treatment_pre_avg * (p.control_test_avg / NULLIF(p.control_pre_avg, 0))
            AS incremental_weekly_revenue
    FROM paired p
)
SELECT
    e.experiment_id,
    e.name,
    COUNT(*) AS pairs,
    ROUND(AVG(i.treatment_change), 4) AS treatment_change,
    ROUND(AVG(i.control_change), 4) AS control_change,
    ROUND(AVG(i.pair_lift), 4) AS lift_pct,
    ROUND(AVG(i.incremental_weekly_revenue), 2) AS incremental_weekly_revenue,
    ROUND(AVG(i.incremental_weekly_revenue) * e.test_weeks, 2) AS incremental_revenue
FROM incremental i
CROSS JOIN dim_experiment e
GROUP BY e.experiment_id, e.name, e.test_weeks;

-- ------------------------------------------------------------
--  Lift by region and store format
-- ------------------------------------------------------------

CREATE VIEW v_experiment_segments AS
WITH paired AS (
    SELECT
        t.pair_id,
        t.region,
        t.store_format,
        t.pct_change - c.pct_change AS pair_lift,
        t.test_avg_revenue
            - t.pre_avg_revenue * (c.test_avg_revenue / NULLIF(c.pre_avg_revenue, 0))
            AS incremental_weekly_revenue
    FROM v_experiment_store_lift t
    JOIN v_experiment_store_lift c
      ON c.pair_id = t.pair_id
     AND c.role = 'control'
    WHERE t.role = 'treatment'
)
SELECT
    region,
    store_format,
    COUNT(*) AS pairs,
    ROUND(AVG(pair_lift), 4) AS lift_pct,
    ROUND(AVG(incremental_weekly_revenue), 2) AS avg_incremental_weekly_revenue
FROM paired
GROUP BY region, store_format
ORDER BY lift_pct DESC;

-- ------------------------------------------------------------
--  Cannibalization: nearby spillover stores vs far controls
-- ------------------------------------------------------------

CREATE VIEW v_cannibalization AS
WITH changes AS (
    SELECT
        store_id,
        role,
        pct_change
    FROM v_experiment_store_lift
    WHERE role IN ('spillover_near', 'spillover_far')
)
SELECT
    SUM(CASE WHEN role = 'spillover_near' THEN 1 ELSE 0 END) AS near_stores,
    SUM(CASE WHEN role = 'spillover_far'  THEN 1 ELSE 0 END) AS far_stores,
    ROUND(AVG(CASE WHEN role = 'spillover_near' THEN pct_change END), 4) AS near_change,
    ROUND(AVG(CASE WHEN role = 'spillover_far'  THEN pct_change END), 4) AS far_change,
    ROUND(
        AVG(CASE WHEN role = 'spillover_near' THEN pct_change END)
        - AVG(CASE WHEN role = 'spillover_far' THEN pct_change END),
        4) AS cannibalization_pct
FROM changes;
