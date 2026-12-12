# When does a deployment portfolio go off budget?

**An integrated PMO analytics case study: SQL warehouse, promotion experiment, and overrun-risk model**

> All data in this project is simulated. The methods, the code and the decision logic are real; the numbers are not client data.

## Executive summary

A hardware deployment PMO running seven concurrent rollouts had three questions that a spreadsheet could not answer reliably:

1. **Where are we now?** Which projects are over budget, by how much, and what will they finish at?
2. **Did the promotion work?** Did a store-level promotion lift revenue, and did it steal sales from nearby stores?
3. **Who needs attention next?** Which projects are likely to finish materially over budget, before the overrun is obvious?

I built a single SQLite warehouse and three layers on top of it:

- **Descriptive:** SQL views compute burn rate, overrun, earned-value metrics, health scores and alerts. A 14-check portfolio gate and nine experiment checks run on every build.
- **Causal:** a matched-pair promotion test (50 pairs plus 40 spillover stores) with a paired t-test, a Welch robustness check, a bootstrap confidence interval and a cannibalization estimate.
- **Predictive:** a logistic-regression propensity model trained on 120 historical projects, using only the first 25% of each timeline, to rank projects by the probability of finishing more than 4% over budget.

**Headline results**

| Layer | Result |
|---|---|
| Portfolio | $6.71M planned vs $6.88M actual to date; $173.8k projected completion overrun; 1 critical and 4 warning events |
| Experiment | **+8.20% direct lift** (95% CI +6.92% to +9.48%, p < 0.001); **$84.6k incremental revenue** over 8 weeks; **−2.65% cannibalization** at nearby stores; **+5.56% net** in dense markets |
| Model | **ROC AUC 0.871**, PR AUC 0.731, Brier 0.134 (22.5% base rate); top quartile of projects had a **66.7%** material-overrun rate vs **0%** in the bottom quartile |

The recommendation is not "roll everything out" or "escalate everything." It is to **segment the rollout by market density, keep the threshold alerts for current breaches, and use the model as the queue for the next review** rather than as an automatic verdict.

---

## 1. Situation

The operating context is a robotics deployment PMO: each project installs a fleet of autonomous mobile robots at a client site, runs for four to eight months, and bills against a daily planned budget. Costs arrive as daily telemetry, not as clean monthly invoices. The PMO's weekly ritual was to export spreadsheets, reconcile them by hand, and discover overruns after they had already happened.

Three decisions were being made badly:

- **Monitoring:** status was a colour in a spreadsheet, not a reproducible rule.
- **Growth:** promotions were judged on total sales, which cannot separate a real lift from a shift between stores.
- **Prioritisation:** every project got the same weekly attention, so the quiet risks were reviewed last.

The project replaces each with an auditable, repeatable method.

## 2. Data and architecture

The repo generates its own data, so the whole pipeline runs offline:

| Dataset | Grain | Size | Role |
|---|---|---|---|
| Live portfolio | project × day | 7 projects, 1,399 rows | Monitoring and scoring |
| Historical portfolio | project × day | 120 projects, 22,802 rows | Model training |
| Experiment | store × week | 140 stores, 2,240 rows | Causal readout |

**Warehouse design.** `data/pmo.db` is a star schema: `dim_projects` and `dim_date` feed `fact_daily_telemetry`; derived `dim_alert_log` and `kpi_project_snapshot` store the outputs. Thresholds live in `dim_settings`, so a policy change is an `UPDATE`, not a code change. All business logic lives in SQL views built with CTEs and window functions:

```sql
SUM(actual_daily_spend_usd) OVER (
    PARTITION BY project_id
    ORDER BY date
    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
) AS cumulative_actual_usd
```

Python is used for the things SQL is bad at: simulation, statistical inference, model fitting and file export. The build validates every SQL-derived metric against an independent pandas baseline (money within $0.02, percentages within 0.01); the only known difference is a 0.1-point health-score rounding difference because SQLite rounds half-up and numpy rounds half-to-even.

**Quality gate.** Fourteen zero-row checks cover orphan facts, missing days, stale snapshots, implausible burn rates, alerts outside project windows and reconciliation to source counts. A failing check stops the pipeline before any dashboard file is published. Nine more checks cover the experiment design (pair balance, complete pre/post periods, spillover references).

## 3. Findings

### 3.1 Portfolio: the overrun is real but concentrated

At the snapshot date, the portfolio is 2.6% over plan in aggregate, but the average hides the tail:

| Project | Client | Overrun | Projected completion overrun | Health |
|---|---|---:|---:|---:|
| AMR-006 | Unilever, Rotterdam | +3.6% | $24.9k | 82 |
| AMR-004 | Bosch, Stuttgart | +2.9% | $22.2k | 85 |
| AMR-007 | Foxconn, Shenzhen | +2.8% | $39.5k | 86 |
| AMR-002 | Coca-Cola, Atlanta | +2.6% | $19.5k | 87 |
| AMR-005 | Amazon, Dallas | +2.3% | $28.3k | 88 |
| AMR-001 | Ford, Michigan | +2.1% | $17.9k | 89 |
| AMR-003 | DHL, Singapore | +2.1% | $21.6k | 90 |

The important number is not the final 2.6%. It is the path: **AMR-003 crossed 11.2% early in the project** before recovering, and four other projects crossed the 5% warning line. A snapshot at completion would have shown all seven as "on track." The alert log preserves the events, which is why the dashboard shows both current position and history.

Earned-value columns make the same point in schedule terms: CPI is 0.97–0.98 across the portfolio and SPI is pinned at 1.00 because timeline is the only progress proxy available. That proxy is an explicit assumption; swap in a real percent-complete feed and the same view formulas still apply.

### 3.2 Experiment: a real lift, partly cannibalised

**Design.** 50 treatment stores were matched to 50 control stores on format, region and baseline revenue. Twenty nearby stores and twenty far controls measured spillover without contaminating the primary comparison. The test ran for 8 pre-weeks and 8 test-weeks.

**Result.**

| Metric | Estimate | 95% interval |
|---|---:|---:|
| Treatment change | +9.92% | — |
| Control change | +1.72% | — |
| **Direct lift** | **+8.20%** | +6.92% to +9.48% |
| Incremental revenue, 8 weeks | **$84,649** | $69,801 to $100,395 |
| Cannibalization (near vs far) | **−2.65%** | −4.37% to −0.92% |
| **Net lift, dense markets** | **+5.56%** | — |

The paired t-test gives p ≈ 2.3 × 10⁻¹⁷; a Welch test that does not assume equal variances gives p ≈ 5.1 × 10⁻²¹. The conclusion survives both.

The segment view matters more than the average:

| Segment | Pairs | Lift | Incremental revenue / week |
|---|---:|---:|---:|
| North, Urban | 2 | +12.9% | $22,670 |
| South, Urban | 4 | +11.8% | $11,827 |
| North, Outlet | 3 | +10.0% | $8,718 |
| East, Suburban | 5 | +9.4% | $9,554 |
| South, Outlet | 3 | +4.8% | $6,381 |

The lift is strongest in urban formats, where footfall and basket size are largest, and weakest in outlets. The cannibalization estimate is negative and its interval excludes zero, so the promotion is not revenue-neutral for nearby stores: roughly a quarter of the gross lift is redistributed rather than created. In dense trade areas the net is still positive, but the rollout case is weaker than the headline suggests.

### 3.3 Model: an early-warning queue, not a crystal ball

**Question.** At 25% of a project's timeline, which projects will finish more than 4% over budget?

**Setup.** 120 historical projects, 12 features (11 numeric plus region) measured only in the first quarter of the timeline: early and average overrun, spend variance, spike days, shipping delays, hardware share, fleet size, planned daily spend, duration, average daily actual and burn trend. Logistic regression with median imputation, standard scaling, one-hot encoding and balanced class weights. Five-fold stratified cross-validation; the model is refit on all data for scoring.

**Why 4%?** The historical median final overrun is 2.6% and the 5% warning line is crossed by only 11% of projects. A 4% label captures 22.5% of projects — enough positives to learn from, and early enough to be useful.

**Performance.**

| Metric | Value |
|---|---:|
| ROC AUC | 0.871 |
| PR AUC | 0.731 |
| Brier score | 0.134 |
| Base rate | 22.5% |
| Material-overrun rate, top quartile | 66.7% |
| Material-overrun rate, bottom quartile | 0.0% |

The ranking is the product. A PMO that reviews the top quartile first would have seen two-thirds of the eventual material overruns; the bottom quartile contained none.

**What drives the score.** Early overrun level (odds ratio 11.3), absolute daily spend variance (1.8), hardware cost share (1.5), average daily actual spend (0.7), and spike days (0.4). The last two are protective in the fitted model, which is a useful reminder that these are conditional associations, not causal effects.

**Live scoring.** Scored retrospectively at the same cutoff, the watchlist puts AMR-006 at 0.79 (HIGH); its actual final overrun was 3.6%, just under the 4% line. AMR-004 is MEDIUM at 0.35; the rest are LOW. The live portfolio is too small and too benign to validate the model — none of the seven finished above 4% — so the honest claim is "plausible ranking on a small out-of-sample set," not "validated predictor." The model's evidence is the cross-validated historical result.

**Deliberate exclusions.** Early maximum overrun was excluded because it nearly encodes the outcome (AUC 0.985): a project that has already crossed 10% is a threshold alert, not a forecast. Keeping it would have produced a better-looking number and a worse model.

## 4. Recommendations

**1. Keep the rule engine and the model separate.**
Threshold alerts answer "is it breached now?" The model answers "who is likely to breach next?" Collapsing them into one score hides the fact that a current breach needs action today, while a high model score needs a conversation this week. In the live data, AMR-003 was caught by the rule on day one; the model would have been the wrong tool for that job.

**2. Roll out by density, not by average.**
The direct lift is strong enough to justify rollout, but the cannibalization interval excludes zero. Start with urban formats in North and South, where lift is 11–13%, and hold outlets for a second wave. Measure net revenue, not gross, and keep the far-control group for a full quarter to test seasonality.

**3. Put the model in the weekly review, not the escalation policy.**
Use the top quartile as the default review list and the HIGH band as a trigger for a human check. Do not auto-escalate on a probability: the model is trained on simulated history and its live sample is seven projects. Recalibrate after two quarters of real outcomes, and track precision at the top-10 rather than AUC alone.

## 5. How the analysis holds up

- **Reproducible:** one command rebuilds data, warehouse, experiment, model, report and BI extracts; the quality gate fails the build on bad data.
- **Tested:** 41 pytest tests cover config, cleaning, schema constraints, SQL-vs-pandas parity, alert thresholds, saved queries, the experiment, the model, exports, the HTML report and the CLI.
- **Versioned:** deterministic seeds make every number in this document reproducible.
- **Honest about limits:** simulated data, a 7-project live sample, a timeline-based EVM proxy, one 8-week test window, and a model that ranks rather than forecasts a dollar figure.

## 6. What I would do next

**Next 30 days:** replace the timeline EVM proxy with a real percent-complete field; add project-level cost categories so the model can separate hardware, labor and logistics; run the experiment readout past finance for a net-margin view.

**Next 60 days:** recalibrate the risk model on real outcomes; add a precision-at-k dashboard; move the warehouse to Postgres and schedule the pipeline; add row-level access for regional PMs.

**Next 90 days:** test a second promotion wave in outlets with a longer holdout; add a simple cost-to-serve model; write the PMO operating cadence around the alert log and the weekly risk queue.

## Appendix: reproduce it

```bash
pip install -r requirements.txt
python run_all.py --report --export-bi
pytest
```

Outputs live in `output/`: the three original Power BI CSVs, six BI extracts, the experiment readout, model metrics and risk scores, and a single-file HTML report. The warehouse is `data/pmo.db`; the training warehouse is `data/history.db`. Both are rebuilt on every run and are gitignored.

| Question | Where to look |
|---|---|
| How is burn rate calculated? | `sql/02_views.sql` |
| What does the experiment conclude? | `output/experiment_readout.md` |
| How good is the model? | `output/model_metrics.json` |
| How do I rebuild the dashboard? | `docs/TABLEAU.md`, `POWERBI_SETUP.md` |
| How do I demo this in 7 minutes? | `docs/DEMO.md` |
