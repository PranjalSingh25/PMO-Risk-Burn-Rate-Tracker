# PRD — Deployment PMO Burn-Rate, Experiment and Risk Tracker

| Field | Value |
|---|---|
| Product | PMO Risk, Burn-Rate and Experimentation Platform |
| Repository | `PMO-Risk-Burn-Rate-Tracker` |
| Author | Pranjal Singh |
| Status | Portfolio PRD, written retrospectively on 21 December 2026 from the repository's verified outputs |
| Evidence base | `README.md`, `CASE_STUDY.md`, `sql/`, `scripts/`, `output/` in this repository |

**Note on timing.** This document states the problem, users, requirements, edge cases and success metrics in a product-spec format. The build predates the document and every figure below comes from the repository. **All data is simulated; the methods, SQL and decision logic are real.**

---

## 1. Problem

A programme management office (PMO) running several hardware rollouts at once lives in spreadsheets. It spends hours a week pasting cost data together, and by the time an overrun shows up it has already happened. The same cost data never answers two other questions the portfolio actually cares about:

1. **Where are we and where will we finish?** Daily burn against plan, and the projected completion overrun.
2. **Did the promotion work?** Incremental revenue, or just money moved from a nearby store?
3. **Who needs attention next?** Which projects are likely to finish materially over budget.

## 2. Goals and non-goals

**Goals**
- One pipeline that answers all three questions from the same data, rebuilt by one command.
- Every metric computed in SQL views, not in spreadsheet formulas or ad-hoc pandas.
- An alert that routes to a named owner with a next date, not a colour on a dashboard.
- An experiment readout that checks for cannibalisation before recommending a rollout.
- A risk score that is honest about how much evidence sits behind it.

**Non-goals**
- A production SaaS or a scheduler. SQLite and a local run are the delivery target.
- Real client data. Every project in the data is simulated.
- A general-purpose BI platform. The HTML report and BI extracts are one-way outputs.

## 3. Users and jobs

| User | Job to be done | What they get |
|---|---|---|
| **PMO / portfolio lead** (primary) | See overrun while there is time to act | Daily alert, projected final spend, health score, watchlist |
| **Project manager** (secondary) | Know what is expected of them and by when | Owner-routed alert with a next date |
| **Portfolio / growth owner** (secondary) | Decide whether to roll out the promotion | Experiment readout with lift, interval and cannibalisation |
| **Finance lead** (secondary) | Compare projects on earned value | KPI snapshot with CPI, SPI, EAC, VAC, ETC |
| **Executive** (tertiary) | One summary, no spreadsheet | KPI summary CSV and HTML report |

## 4. User stories

| # | Story | Acceptance |
|---|---|---|
| U1 | As a PMO lead, I want daily burn against plan per project, so I see overrun before completion | `burn_rate = cumulative_actual / cumulative_planned` in SQL views over 7 projects, 1,399 daily rows |
| U2 | As a PMO lead, I want thresholds tuned without editing code, so the portfolio can recalibrate | CRITICAL > 10% and WARNING > 5% live in `dim_settings`; overridable by config, env or CLI |
| U3 | As a project manager, I want the alert to tell me what to do next, so it is a register and not a dashboard | Alert log routed to a named owner with a next date |
| U4 | As a finance lead, I want projected final spend and earned-value metrics, so projects are comparable | EV = BAC × pct_timeline; CPI, SPI, EAC, VAC, ETC persisted to the KPI snapshot |
| U5 | As a portfolio owner, I want the promotion tested against nearby and far stores, so I know if the lift is incremental | Matched-pair design, paired t-test, Welch check, bootstrap CI, cannibalisation estimate |
| U6 | As a portfolio owner, I want the readout to end in a decision, so I know where to roll out | Recommendation: roll out by density, not nationally |
| U7 | As a PMO lead, I want a ranked watchlist of projects likely to finish over budget | Logistic model on 120 historical projects, ROC AUC 0.871 cross-validated |
| U8 | As a data owner, I want bad data to stop the pipeline before it reaches the BI files | Zero-row quality gate on 14 portfolio and 9 experiment checks, non-zero exit on failure |
| U9 | As an executive, I want the snapshot without a database tool | Single-file offline HTML report, six Tableau/Power BI extracts, Slack digest |

## 5. Requirements

**Functional**
- **Simulation:** ~1,400 daily rows; 7 concurrent deployments across 3 regions (APAC, EMEA, North America); ~4% missing rows; 15–45% supply-cost spikes; 3–14 day shipping delays.
- **Pipeline:** fill nulls with project medians; cap >3σ outliers; normalise text; derive month, week, timeline %; validate with assertions; reconcile SQL against an independent pandas implementation (money within $0.02, percentages within 0.01).
- **SQL warehouse (SQLite):** star schema `dim_projects`, `dim_date`, `fact_daily_telemetry`, `dim_alert_log`, `kpi_project_snapshot`, plus experiment tables and `model_overrun_risk`; DDL with primary keys, foreign keys, `CHECK` constraints, `UNIQUE(project_id, date)`, indexes; analytical views with CTEs and window functions.
- **Alerts:** `burn_rate`, `overrun = burn_rate − 1`, projected final spend = `cumulative_actual / pct_timeline_elapsed`, health score (starts 100; −5 per 1% over budget, max −50; −3 per delay day, max −30; floor 0); `INSERT … SELECT` into the alert log.
- **Experiment:** 50 matched pairs (100 stores) plus 40 spillover stores (20 near, 20 far), 8 pre-weeks and 8 test-weeks; per-store and segment lift (region × format); bootstrap CI for incremental revenue; cannibalisation = nearby-store change − far-control change.
- **Risk model:** features at the 25% timeline cutoff; label `material_overrun = 1` if the project finishes more than 4% over budget; logistic regression with median imputation, scaling, one-hot encoding and balanced class weights; five-fold stratified cross-validation; refit on all 120 projects and score the 7 live projects retrospectively.
- **Outputs:** HTML report, 6 BI extracts at dashboard-friendly grain, Slack digest with dry-run default.

**Non-functional**
- One command rebuilds everything; no external API, database server or cloud account.
- 41 pytest tests; CI runs full pipeline, both quality gates and tests on Python 3.10, 3.11 and 3.12.

## 6. Edge cases and how the product handles them

| Edge case | Handling |
|---|---|
| ~4% missing daily rows | Filled with project-median values by the pipeline |
| Supply-cost spikes (15–45%) and shipping delays (3–14 days) | Present in the data by design; delay days feed the health score |
| Outliers beyond 3σ | Capped before loading |
| Health-score mismatch between SQLite and numpy | Accepted rounding difference (0.1); documented |
| `early_max_overrun` nearly encodes the outcome (AUC 0.985) | Excluded from the classifier; label is a completion outcome, not "ever breached" |
| Duplicate `early_burn_rate` column | Excluded as a linear copy of `early_overrun_pct` |
| Timeline % used as earned value | Declared assumption; swap in a real % complete feed without changing the view formulas |
| Live sample is 7 projects and none finished >4% over | Watchlist is a plausible retrospective ranking, not a validated production model; the evidence is the cross-validated historical result |
| Cannibalisation in nearby stores | Measured; negative here means adjacent stores did slightly better; rollout recommended by density because net lift in sparse markets is lower |
| Slack webhook not set | Dry-run: prints the exact message, posts nothing |
| Bad data before BI export | Quality gate returns rows = violation; pipeline exits non-zero |

## 7. Wireframe — HTML report

```
+---------------------------------------------------------------------------+
|  PMO BURN RISK — portfolio report                        [offline HTML]   |
+---------------------------------------------------------------------------+
|  [ Planned $6.71M ]  [ Actual $6.88M ]  [ Projected overrun $173.8k ]     |
+---------------------------------------------------------------------------+
|  Project status          |  Risk watchlist                                 |
|  AMR-003  CRITICAL 11.2% |  AMR-006  0.79  HIGH                            |
|  ...                     |  AMR-004  0.35  MEDIUM                          |
+--------------------------+-------------------------------------------------+
|  Overrun bars by project |  Alert history (owner, next date)               |
+--------------------------+-------------------------------------------------+
|  Experiment readout      |  Model escalation queue                         |
|  +8.20% lift             |  ranked by probability                          |
|  (95% CI +6.92%..+9.48%) |                                                 |
|  $84.6k incremental      |                                                 |
+---------------------------------------------------------------------------+
```

## 8. Success metrics

| Metric | Target | Outcome |
|---|---|---|
| SQL warehouse | Every metric computed in SQL | 7 projects, 1,399 daily rows, $6.71M planned vs $6.88M actual, $173.8k projected overrun |
| Data quality | Gate blocks bad data | 14/14 portfolio checks, 9/9 experiment checks |
| Experiment | Lift, interval and cannibalisation reported | +8.20% (95% CI +6.92% to +9.48%), $84.6k incremental revenue, −2.65% cannibalisation, +5.56% net in dense markets |
| Risk model | Rank the top quartile above the bottom | ROC AUC 0.871, PR AUC 0.731, Brier 0.134; top quartile 66.7% vs 0% bottom |
| Reliability | Tests and CI | 41 tests, CI on Python 3.10–3.12 |
| Delivery | Usable by a non-analyst | Single-file HTML report, 6 BI extracts, Slack digest |

## 9. Risks and limitations (stated, not hidden)

- All data is simulated. The methods are real; the results are not evidence about any real portfolio.
- The live risk scores come from 7 projects, none of which finished above 4% over budget. The cross-validated result on 120 historical projects is the real evidence.
- Earned value uses timeline as a proxy for physical progress.
- The experiment is one wave over 8 test weeks; a full-quarter holdout would be stronger.

## 10. What would come next

- Real percent-complete tracking instead of the timeline proxy.
- A model recalibrated on real outcomes with precision-at-k monitoring.
- A second experiment wave with a full-quarter holdout.
- Postgres and a scheduler for production; Docker for one-command setup; role-based access for regional PMs.
