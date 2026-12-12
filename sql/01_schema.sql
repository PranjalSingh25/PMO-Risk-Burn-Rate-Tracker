-- ============================================================
--  PMO Burn Risk Tracker - SQLite Warehouse Schema
--  Star schema: dim_projects + dim_date -> fact_daily_telemetry
--  Derived: dim_alert_log, kpi_project_snapshot, dim_settings
--
--  SQLite is exercised as a real relational store here: primary
--  keys, foreign keys, CHECK constraints, uniqueness and indexes.
-- ============================================================

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS kpi_project_snapshot;
DROP TABLE IF EXISTS dim_alert_log;
DROP TABLE IF EXISTS fact_daily_telemetry;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_projects;
DROP TABLE IF EXISTS dim_settings;

-- ------------------------------------------------------------
--  Dimensions
-- ------------------------------------------------------------

CREATE TABLE dim_projects (
    project_id        TEXT    PRIMARY KEY,
    client            TEXT    NOT NULL,
    region            TEXT    NOT NULL,
    fleet_size        INTEGER NOT NULL CHECK (fleet_size > 0),
    start_date        TEXT    NOT NULL CHECK (date(start_date) IS NOT NULL),
    end_date          TEXT    NOT NULL CHECK (date(end_date) IS NOT NULL),
    total_planned_usd REAL    NOT NULL CHECK (total_planned_usd > 0),
    CHECK (end_date >= start_date)
);

CREATE TABLE dim_date (
    date_key    TEXT    PRIMARY KEY,                 -- ISO date: YYYY-MM-DD
    year        INTEGER NOT NULL,
    month       TEXT    NOT NULL,                    -- YYYY-MM
    iso_week    INTEGER NOT NULL CHECK (iso_week BETWEEN 1 AND 53),
    day_of_week TEXT    NOT NULL,
    is_weekend  INTEGER NOT NULL CHECK (is_weekend IN (0, 1))
);

CREATE TABLE dim_settings (
    setting_key   TEXT PRIMARY KEY,
    setting_value REAL NOT NULL
);

INSERT INTO dim_settings (setting_key, setting_value) VALUES
    ('critical_overrun_threshold', 0.10),
    ('warning_overrun_threshold',  0.05);

-- ------------------------------------------------------------
--  Fact table - one row per project per day
-- ------------------------------------------------------------

CREATE TABLE fact_daily_telemetry (
    project_id              TEXT    NOT NULL,
    date                    TEXT    NOT NULL CHECK (date(date) IS NOT NULL),
    deployment_status       TEXT    NOT NULL,
    planned_daily_spend_usd REAL    NOT NULL CHECK (planned_daily_spend_usd >= 0),
    actual_daily_spend_usd  REAL    NOT NULL CHECK (actual_daily_spend_usd >= 0),
    hw_cost_actual_usd      REAL    NOT NULL CHECK (hw_cost_actual_usd >= 0),
    hw_cost_planned_usd     REAL    NOT NULL CHECK (hw_cost_planned_usd >= 0),
    labor_hours             REAL    NOT NULL CHECK (labor_hours >= 0),
    shipping_delay_days     INTEGER NOT NULL CHECK (shipping_delay_days >= 0),
    is_spike_day            INTEGER NOT NULL CHECK (is_spike_day IN (0, 1)),

    PRIMARY KEY (project_id, date),
    FOREIGN KEY (project_id) REFERENCES dim_projects (project_id),
    FOREIGN KEY (date)       REFERENCES dim_date (date_key)
);

CREATE INDEX idx_fact_project_date ON fact_daily_telemetry (project_id, date);
CREATE INDEX idx_fact_date         ON fact_daily_telemetry (date);
CREATE INDEX idx_fact_status       ON fact_daily_telemetry (deployment_status);

-- ------------------------------------------------------------
--  Derived tables written by the SQL layer
-- ------------------------------------------------------------

CREATE TABLE dim_alert_log (
    alert_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_type            TEXT    NOT NULL CHECK (alert_type IN ('CRITICAL', 'WARNING')),
    project_id            TEXT    NOT NULL,
    alert_date            TEXT    NOT NULL,
    deployment_status     TEXT    NOT NULL,
    overrun_pct           REAL    NOT NULL,          -- percent, e.g. 12.81
    overrun_usd           REAL    NOT NULL,
    projected_overrun_usd REAL    NOT NULL,
    health_score          REAL    NOT NULL CHECK (health_score BETWEEN 0 AND 100),

    FOREIGN KEY (project_id) REFERENCES dim_projects (project_id)
);

CREATE INDEX idx_alert_project ON dim_alert_log (project_id, alert_date);

CREATE TABLE kpi_project_snapshot (
    project_id                TEXT    PRIMARY KEY,
    as_of_date                TEXT    NOT NULL,
    deployment_status         TEXT    NOT NULL,
    pct_timeline_elapsed      REAL    NOT NULL CHECK (pct_timeline_elapsed BETWEEN 0 AND 1),
    cumulative_planned_usd    REAL    NOT NULL,
    cumulative_actual_usd     REAL    NOT NULL,
    overrun_pct               REAL    NOT NULL,
    projected_final_spend_usd REAL,
    projected_overrun_usd     REAL,
    earned_value_usd          REAL,
    cpi                       REAL,
    spi                       REAL,
    eac_usd                   REAL,
    vac_usd                   REAL,
    etc_usd                   REAL,
    health_score              REAL    NOT NULL CHECK (health_score BETWEEN 0 AND 100),
    status_flag               TEXT    NOT NULL CHECK (status_flag IN ('CRITICAL', 'WARNING', 'ON TRACK')),

    FOREIGN KEY (project_id) REFERENCES dim_projects (project_id)
);
