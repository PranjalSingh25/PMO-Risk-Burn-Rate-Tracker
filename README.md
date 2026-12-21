# PMO Burn Risk Tracker

[![CI](https://github.com/PranjalSingh25/PMO-Risk-Burn-Rate-Tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/PranjalSingh25/PMO-Risk-Burn-Rate-Tracker/actions/workflows/ci.yml)

Tracks budget burn across hardware deployment projects, tests whether a promotion actually created revenue, and flags the projects most likely to finish over budget. Built as a portfolio project for a robotics deployment PMO use case.

**All data is simulated. The methods, SQL and decision logic are real.**

## At a glance

| Layer | What it answers | Result |
|---|---|---|
| SQL warehouse | Where are we now? | 7 projects, 1,399 daily rows, $6.71M planned vs $6.88M actual, $173.8k projected completion overrun |
| Data quality | Can we trust it? | 14/14 portfolio checks, 9/9 experiment checks |
| Experiment | Did the promotion work? | **+8.20% lift** (95% CI +6.92% to +9.48%), **$84.6k incremental revenue**, **−2.65% cannibalization**, **+5.56% net** in dense markets |
| Risk model | Who needs attention next? | **ROC AUC 0.871**, PR AUC 0.731, Brier 0.134; top quartile **66.7%** material overrun vs **0%** bottom |
| Delivery | Can someone use it? | Single-file HTML report, six Tableau/Power BI extracts, Slack digest, 41 tests, CI on Python 3.10–3.12 |

## The problem

Hardware deployment PMOs running several concurrent rollouts spend hours every week aggregating cost data from spreadsheets. By the time an overrun is visible, it has already happened. The same data rarely supports two other questions: whether a promotion created incremental revenue or just moved it between stores, and which projects are likely to breach next.

This repo answers all three from one reproducible pipeline.

## How it works

```
generate_data / generate_history / generate_experiment
        |
        v
pipeline (clean, enrich, validate)
        |
        v
SQLite star schema + SQL views + alert engine
        |
        +--> SQL business report
        +--> promotion experiment (scipy)
        +--> overrun-risk model (scikit-learn)
        +--> HTML report + BI extracts + Slack digest
```

One command rebuilds everything:

```bash
pip install -r requirements.txt
python run_all.py --report --export-bi
```

No external APIs, no database server, no cloud account.

## Quick start

Run the full pipeline, report and BI extracts:

```bash
python run_all.py --report --export-bi
```

Run the phases individually:

```bash
python scripts/generate_data.py
python scripts/pipeline.py
python scripts/alerts.py        # builds data/pmo.db
python scripts/sql_report.py
python scripts/experiment.py    # adds experiment tables + readout
python scripts/risk_model.py    # builds data/history.db and scores projects
python scripts/export_bi.py
```

## CLI

`run_all.py` orchestrates everything. CLI flags override environment variables, which override `config/pmo.yaml`.

```bash
python run_all.py                          # full run, default config
python run_all.py --skip-generate          # reuse existing CSVs
python run_all.py --critical 0.08 --warning 0.04
python run_all.py --project AMR-003        # focus terminal output
python run_all.py --no-validate            # skip pandas parity check
python run_all.py --skip-quality           # skip the quality gate
python run_all.py --report                 # write output/pmo_report.html
python run_all.py --notify                 # send Slack digest (or dry-run)
python run_all.py --skip-experiment        # skip phase 5
python run_all.py --skip-model             # skip phase 6
python run_all.py --export-bi              # write Tableau/Power BI extracts
```

Environment overrides: `PMO_CRITICAL_THRESHOLD`, `PMO_WARNING_THRESHOLD`, `PMO_SLACK_WEBHOOK_URL`.

## Project structure

```
PMO Burn Risk/
  config/
    pmo.yaml                  # projects, thresholds, experiment, model, notify
  scripts/
    config.py                 # YAML loader + validation + env/CLI overrides
    generate_data.py          # Phase 1: simulates the live daily telemetry
    generate_history.py       # Phase 6a: simulates 120 historical projects
    generate_experiment.py    # Phase 5a: matched-pair store experiment
    pipeline.py               # Phase 2: cleans, normalizes, validates
    db.py                     # Phase 3a: builds the SQLite star schema
    alerts.py                 # Phase 3b: burn-rate SQL, alert engine, exports
    data_quality.py           # zero-row quality gate (portfolio + experiment)
    sql_report.py             # Phase 4: runs the saved business SQL
    experiment.py             # Phase 5b: inference, bootstrap, readout, CSVs
    risk_model.py             # Phase 6b: features, CV, scoring, metrics
    export_bi.py              # Tableau / Power BI extracts
    notify.py                 # Slack digest (dry-run without a webhook)
    report.py                 # self-contained HTML report
    sqlfile.py                # shared .sql '-- name:' parser
  sql/
    01_schema.sql             # DDL: dimensions, fact table, constraints, indexes
    02_views.sql              # analytical views (CTEs + window functions)
    03_queries.sql            # business questions answered in SQL
    04_checks.sql             # portfolio quality checks (zero rows = healthy)
    05_experiments.sql        # experiment tables and lift views
    06_experiment_checks.sql  # experiment design checks
    07_features.sql           # model feature views at the timeline cutoff
  data/
    raw_telemetry.csv         # dirty output from phase 1
    clean_telemetry.csv       # processed master from phase 2
    experiment_stores.csv     # experiment store design (generated)
    experiment_weekly.csv     # experiment store-week panel (generated)
    historical_raw.csv        # historical training data, dirty (generated)
    historical_clean.csv      # historical training data, clean (generated)
    pmo.db                    # live SQLite warehouse (gitignored)
    history.db                # training SQLite warehouse (gitignored)
  output/
    fact_daily_telemetry.csv      # Power BI fact table
    dim_alert_log.csv             # alert events
    kpi_executive_summary.csv     # one row per project + EVM metrics
    experiment_lift.csv           # headline experiment estimates
    experiment_segments.csv       # lift by region x format
    experiment_store_lift.csv     # per-store pre/post change
    experiment_readout.md         # written experiment readout
    model_metrics.json            # AUC, PR, Brier, coefficients
    project_risk_scores.csv       # live risk ranking
    bi_*.csv                      # Tableau / Power BI extracts
    pmo_report.html               # standalone HTML report
  docs/
    TABLEAU.md                    # dashboard build guide
    DEMO.md                       # seven-minute demo script
    application/                  # resume, cover letter, interview stories
  tests/                          # 41 pytest tests
  .github/workflows/ci.yml
  run_all.py                      # CLI entry point
  CASE_STUDY.md                   # integrated consulting brief
  POWERBI_SETUP.md                # Power BI dashboard instructions
  README.md
```

The SQLite warehouses and the generated experiment/history CSVs are
gitignored; every run rebuilds them deterministically. The telemetry
inputs in `data/` and all result files in `output/` are tracked.

## What each phase does

### Phase 1 — Data simulation

Generates ~1,400 rows of daily telemetry for 7 concurrent deployments across 3 regions (APAC, EMEA, North America). Each project has a client, fleet size, duration and daily budget. The data includes random nulls (~4% of rows), supply-chain spikes (15–45% cost surges on random days) and shipping delays (3–14 days during procurement).

Projects range from an 8-unit Coca-Cola warehouse rollout to a 30-unit Amazon fulfillment center.

The generator reseeds at the start of every run, so standalone phase runs and `run_all.py` produce the same file regardless of import order.

### Phase 2 — Processing pipeline

Reads the raw CSV, fills nulls with project-median values, caps statistical outliers (>3 sigma), normalizes text, enriches with derived columns (month, week, timeline %) and validates with assertions. Outputs a clean master dataset.

### Phase 3 — SQL warehouse, burn rate and alerts

Loads the clean telemetry into `data/pmo.db` (SQLite), then computes every metric in SQL views — no pandas maths:

- `burn_rate = cumulative_actual / cumulative_planned`
- Overrun = `burn_rate - 1.0`
- CRITICAL alert: overrun > 10%
- WARNING alert: overrun > 5%
- Projected final spend: `cumulative_actual / pct_timeline_elapsed`

Health score (0–100):

- Starts at 100
- −5 points per 1% over budget (max −50)
- −3 points per shipping delay day (max −30)
- Floor at 0

The alert log and KPI snapshot are inserted into the warehouse with `INSERT ... SELECT` from those views. Python only formats the terminal alerts and exports the three original Power BI CSVs. Alert thresholds live in `dim_settings`, so they can be tuned with a config/CLI change instead of editing code.

### Phase 4 — SQL report

Runs the saved business queries in `sql/03_queries.sql` and prints the answers:

- portfolio snapshot with overruns ranked (`RANK`)
- monthly burn trend with month-over-month change (`LAG`)
- 7-day rolling spend vs plan for the worst project (window frame)
- alert history joined to project details
- Pareto of projected overruns

### Phase 5 — Promotion experiment

`generate_experiment.py` creates 50 matched pairs (100 stores) plus 40 spillover stores (20 near a treated store, 20 far controls), with 8 pre-weeks and 8 test-weeks.

`experiment.py` loads the panel into the warehouse, builds the per-store lift views, runs the inference and writes the readout:

- paired t-test on treatment-minus-control change
- Welch t-test as a robustness check
- bootstrap confidence interval for incremental revenue
- cannibalization = nearby-store change minus far-control change
- segment cut by region and store format

Result: **+8.20% direct lift** (95% CI +6.92% to +9.48%), **$84,649 incremental revenue** over the test period, **−2.65% cannibalization**, **+5.56% net** in dense markets. The recommendation is to roll out by density, not nationally.

The written readout is `output/experiment_readout.md`; the numbers are in `output/experiment_lift.csv` and `output/experiment_segments.csv`.

### Phase 6 — Overrun-risk model

`generate_history.py` creates 120 historical projects with varied cost profiles, spike frequency, regions, fleet sizes and durations. `risk_model.py`:

1. builds `data/history.db` and computes features at the **25% timeline cutoff**
2. labels a project `material_overrun = 1` if it finishes more than **4% over budget**
3. trains a logistic regression with median imputation, scaling, one-hot encoding and balanced class weights
4. evaluates with five-fold stratified cross-validation
5. refits on all 120 projects and scores the seven live projects retrospectively at the same cutoff

The label is deliberately a completion outcome, not "ever breached." Early maximum overrun was excluded because it nearly encodes the outcome (AUC 0.985); the duplicate `early_burn_rate` was excluded because it is a linear copy of `early_overrun_pct`.

| Metric | Value |
|---|---:|
| ROC AUC | 0.871 |
| PR AUC | 0.731 |
| Brier score | 0.134 |
| Base rate | 22.5% |
| Top-quartile material-overrun rate | 66.7% |
| Bottom-quartile material-overrun rate | 0.0% |

Live watchlist: AMR-006 at 0.79 (HIGH), AMR-004 at 0.35 (MEDIUM), the rest LOW. The live sample is seven projects and none finished above 4%, so the honest claim is a plausible retrospective ranking, not a validated production model. The evidence is the cross-validated historical result.

Outputs: `output/model_metrics.json`, `output/project_risk_scores.csv`, and the `model_overrun_risk` table in `data/pmo.db`.

## SQL and data modeling

```
dim_projects ---< fact_daily_telemetry >--- dim_date
       ^                    |
       |                    v
dim_alert_log      kpi_project_snapshot

dim_experiment ---< dim_stores ---< fact_experiment_weekly
model_overrun_risk (scored output)
```

What is in the SQL layer:

- `sql/01_schema.sql` — star schema DDL with primary keys, foreign keys, `CHECK` constraints, `UNIQUE(project_id, date)` and indexes.
- `sql/02_views.sql` — analytical views built with CTEs and window functions: running totals, burn rate, overrun, projected spend, health score, latest row per project, and first-threshold alerts.
- `sql/03_queries.sql` — the business queries listed in phase 4.
- `sql/04_checks.sql` — portfolio quality checks, one per rule.
- `sql/05_experiments.sql` — experiment tables, per-store lift, segment lift and cannibalization views.
- `sql/06_experiment_checks.sql` — experiment design checks.
- `sql/07_features.sql` — model feature views, cutoff and label logic.

The scored outputs are `model_overrun_risk` (one row per project) and
`model_metrics` (cross-validation evidence), both written by phase 6.

Running totals in SQL replace a pandas `cumsum`:

```sql
SUM(actual_daily_spend_usd) OVER (
    PARTITION BY project_id
    ORDER BY date
    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
) AS cumulative_actual_usd
```

Every build validates the SQL output against an independent pandas re-implementation of the original math (money within $0.02, percentages within 0.01). Health scores can differ by 0.1 because SQLite rounds half-up while numpy rounds half-to-even.

Open `data/pmo.db` in [DB Browser for SQLite](https://sqlitebrowser.org/) to browse the schema and run the views yourself.

## Earned value metrics (EVM)

`v_daily_metrics` also derives earned-value columns, persisted to the KPI snapshot and exported to `kpi_executive_summary.csv`:

- `EV = BAC × pct_timeline_elapsed` (timeline is the progress proxy)
- `CPI = EV / AC`, `SPI = EV / PV`
- `EAC = BAC / CPI`, `VAC = BAC - EAC`, `ETC = max(EAC - AC, 0)`

The timeline proxy is an explicit assumption: there is no independent percent-complete field in the telemetry, so schedule progress is used as the earned-value baseline. Swap in a real `% complete` feed and the same view formulas still apply.

## Data quality gate

`scripts/data_quality.py` runs every check in `sql/04_checks.sql` and `sql/06_experiment_checks.sql`. Each check returns the rows that violate it, so zero rows means healthy. The gate also reconciles fact row counts and project counts against the clean CSV.

```bash
python scripts/data_quality.py
```

`run_all.py` runs the gate automatically and stops with a non-zero exit code if any check fails, so bad data never reaches the BI files.

## Slack notifications

```bash
export PMO_SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
python run_all.py --notify
```

Without the environment variable the notifier prints the exact message it would send (dry run), so local runs and CI never post to Slack. Severity filtering and the env var name are configured in `config/pmo.yaml` under `notify`.

## HTML report

```bash
python run_all.py --report
```

Writes `output/pmo_report.html`: a single-file dashboard with KPI cards, project status, EVM metrics, overrun bars, alert history, the experiment readout and the model escalation queue. Inline CSS, no JavaScript or CDN, so it opens offline.

## Tableau and Power BI

The three original CSVs stay unchanged and Power BI-compatible. `--export-bi` adds six extracts at a dashboard-friendly grain:

| File | Grain |
|---|---|
| `bi_project_summary.csv` | project |
| `bi_monthly_burn.csv` | project × month |
| `bi_alert_log.csv` | alert event |
| `bi_experiment_lift.csv` | experiment |
| `bi_experiment_segments.csv` | region × format |
| `bi_risk_scores.csv` | project |

See `docs/TABLEAU.md` for calculated fields, worksheet layouts and a dashboard specification. `POWERBI_SETUP.md` covers the original Power BI build, including how to read the SQLite warehouse through ODBC.

## Tests and CI

```bash
pip install -r requirements-dev.txt
pytest
```

41 tests cover config validation, pipeline cleaning, SQL schema constraints, threshold-driven alert classification, SQL-vs-pandas parity, data quality checks, all saved queries, the experiment generator and readout, the model features and scoring, BI exports, Slack payloads, the HTML report and CLI parsing.

GitHub Actions runs the full pipeline, both quality gates and the tests on Python 3.10, 3.11 and 3.12 for every push and pull request, and uploads the outputs as artifacts.

## Sample alert output

```
CRITICAL - AMR-003 (DHL - Singapore Hub)
    Region    : APAC
    Date      : 2024-03-10
    Status    : Planning
    Burn Rate : 11.2% over budget
    Overrun   : $580
    Projected : $131,663 total overrun at completion
    Health    : 50.0/100
  >> Escalate to PMO Director + Finance Lead
```

## Dashboard preview

![PMO Dashboard](dashboard_screenshot.png)

The screenshot is the Power BI version. The HTML report and the Tableau extracts are the offline and rebuildable alternatives.

## Documentation

| Document | What it covers |
|---|---|
| `CASE_STUDY.md` | Integrated consulting brief: findings, recommendations, limitations, 30/60/90 plan |
| `docs/PRD.md` | Product requirements: problem, users, user stories, edge cases and success metrics |
| `docs/DEMO.md` | Seven-minute demo script with expected numbers and fallbacks |
| `docs/TABLEAU.md` | Tableau dashboard build guide and calculated fields |
| `POWERBI_SETUP.md` | Power BI setup, DAX measures and theme |
| `docs/application/README.md` | Application positioning and submission checklist |
| `docs/application/resume_bullets.md` | Tailored resume bullets |
| `docs/application/cover_letter.md` | One-page cover letter with track preference |
| `docs/application/interview_stories.md` | STAR stories, 90-second intro and likely questions |

## Tech stack

- Python 3.10+, pandas, NumPy, PyYAML
- SciPy for hypothesis tests and confidence intervals
- scikit-learn for the propensity model
- SQLite (stdlib `sqlite3`) — star schema, views, window functions
- pytest + GitHub Actions
- Tableau / Power BI Desktop for visualization
- CSV for data exchange

## What this is missing

If I were to keep building this:

- Real percent-complete tracking instead of the timeline EVM proxy
- A model recalibrated on real outcomes, with precision-at-k monitoring
- A second experiment wave in outlets with a full-quarter holdout
- Postgres and a scheduler for production deployment
- Docker packaging for one-command setup
- Role-based access for regional PMs

Pull requests welcome.

## Note

This project uses entirely simulated data. No real client information is represented.
