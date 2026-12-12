# Seven-minute demo script

The demo is designed to run offline, from a clean terminal, with no cloud account and no slides. Every number below is reproduced by one command.

## Pre-flight (do this 10 minutes before)

```bash
cd "PMO Burn Risk"
pip install -r requirements.txt
python run_all.py --report --export-bi
pytest -q
```

Check that these exist and open quickly:

- `output/pmo_report.html` — the fallback dashboard
- `output/experiment_readout.md` — the experiment one-pager
- `output/model_metrics.json` — model evidence
- `data/pmo.db` — open in DB Browser for SQLite, with `sql/02_views.sql` visible in an editor
- `output/bi_project_summary.csv` — Tableau/Power BI source

Close Slack notifications and set the browser zoom to 110–125%. If you will show Tableau, open the workbook before the call so the extract is cached.

**Expected terminal landmarks**

| Moment | What you should see |
|---|---|
| Phase 3 | `1,399 fact rows, 7 projects, 5 alerts` |
| Quality gate | `14/14 checks passed` |
| Experiment | `Direct lift +8.20%`, `Incremental $84,649`, `Cannibalization -2.65%` |
| Model | `ROC AUC 0.871`, `PR AUC 0.731`, `AMR-006 0.79 HIGH` |
| Report | `output/pmo_report.html` |

## The script

### 0:00–0:40 — Hook

> "A PMO with seven hardware deployments was managing $6.7 million of planned spend in spreadsheets. By the time anyone saw an overrun, it had already happened. I rebuilt the monitoring layer in SQL, then added two things the spreadsheet could not do: a causal test of a promotion, and a model that ranks projects before they breach."

Open `output/pmo_report.html`. Point at the KPI band: **7 projects, $173.8k projected overrun, 1 critical, 4 warnings, 86.8 average health**.

### 0:40–1:40 — Architecture

> "One SQLite warehouse, three layers. The star schema is projects and dates around daily telemetry. Every metric is a SQL view, not pandas: running totals, burn rate, overrun, projected final spend, earned value, health score and first-threshold alerts."

Show the tree in the README or the `How It Works` block. Emphasise:

- SQL is the source of truth; Python handles simulation, inference and export.
- Thresholds live in `dim_settings`, so policy changes are data changes.
- The build validates SQL against an independent pandas baseline.

### 1:40–2:40 — SQL proof

Open `sql/02_views.sql` and scroll to the running total:

```sql
SUM(actual_daily_spend_usd) OVER (
    PARTITION BY project_id
    ORDER BY date
    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
) AS cumulative_actual_usd
```

> "This is the core of the project. Burn rate is cumulative actual over cumulative planned. The alert view uses `ROW_NUMBER` and `LAG` to find the first crossing of each threshold. The snapshot is an `INSERT ... SELECT`, so the dashboard and the database cannot disagree."

If asked about EVM: `EV = BAC × pct_timeline_elapsed`; CPI and SPI follow from that. The timeline proxy is an explicit assumption.

### 2:40–3:30 — Quality gate

Run or scroll to the gate output:

```
[PASS] project: orphan fact rows (no project dimension)
...
Quality gate: 14/14 checks passed
```

> "Bad data stops the publish. The gate checks orphan facts, missing days, stale snapshots, implausible burn rates, alerts outside project windows and reconciliation to the source row count. That is the difference between a dashboard and a report you can defend."

### 3:30–5:00 — Experiment

Open `output/experiment_readout.md`.

> "The promotion question was not 'did sales go up?' It was 'did sales go up, and did we just move them from the store next door?' Fifty matched pairs, eight pre-weeks, eight test-weeks, plus twenty nearby and twenty far control stores for spillover."

Point at the table:

- **+8.20% direct lift**, 95% CI +6.92% to +9.48%
- **$84,649 incremental revenue** over eight weeks, bootstrap CI $69.8k–$100.4k
- **−2.65% cannibalization**, CI −4.37% to −0.92%
- **+5.56% net** in dense markets

> "The lift is real and statistically strong. The cannibalization interval excludes zero, so a quarter of the gross lift is redistribution, not creation. That changes the rollout: start with urban formats in North and South, where lift is 11–13%, and hold outlets."

If asked why not just compare treatment to control: "The paired design removes store-level baseline differences; the Welch test checks we are not relying on equal variances; the bootstrap checks the revenue estimate is not driven by a few spikes."

### 5:00–6:15 — Model

Open `output/model_metrics.json` or the model section of the report.

> "The model asks a narrower question: at 25% of a project's timeline, which projects will finish more than 4% over budget? I trained on 120 simulated historical projects, using only the first quarter of each timeline, so there is no future leakage."

Point at:

- **ROC AUC 0.871**, PR AUC 0.731, Brier 0.134
- **Top quartile: 66.7% material overrun; bottom quartile: 0%**
- Live watchlist: **AMR-006 0.79 HIGH**, AMR-004 0.35 MEDIUM, the rest LOW

> "The ranking is the product. A PMO that reviews the top quartile first sees two-thirds of the eventual overruns. I excluded early maximum overrun on purpose: it nearly encodes the outcome and would have pushed AUC to 0.985 while teaching nothing."

Be explicit about the limitation:

> "Seven live projects is not a validation set. The honest claim is that the method is sound and the historical cross-validation is strong; the live scores are a watchlist, not a verdict."

### 6:15–7:00 — Close

> "The recommendation is three things: keep the threshold alerts for current breaches, roll out the promotion by density rather than average, and put the model in the weekly review as a queue, not an escalation policy. The whole thing rebuilds with one command, 41 tests pass, and the dashboard opens offline."

## Three-minute version

If the interviewer is time-boxed:

1. **30s:** problem and one-command pipeline.
2. **45s:** SQL warehouse + quality gate (show `14/14`).
3. **60s:** experiment headline (`+8.2%`, `$84.6k`, `−2.65%` cannibalization).
4. **45s:** model headline (`AUC 0.871`, top quartile `66.7%` vs `0%`).

Skip the code walkthrough and the Tableau workbook.

## Twelve-minute deep dive

Add:

- Open `sql/03_queries.sql` and run one query live in DB Browser (`LAG` month-over-month burn).
- Walk through `scripts/experiment.py`: `ttest_rel`, `ttest_ind(equal_var=False)`, bootstrap.
- Walk through `scripts/risk_model.py`: `ColumnTransformer`, `StratifiedKFold`, `cross_val_predict`.
- Show `sql/04_checks.sql` and explain the zero-row convention.
- Show `tests/` and run a single test by name.

## Likely questions

**"Why SQLite?"**
Zero setup, standard library, and the SQL is portable. The star schema and window functions move to Postgres with minor type changes. For a portfolio piece, reproducibility beats infrastructure.

**"Why a logistic regression, not XGBoost?"**
With 120 rows and 27 positives, interpretability and calibration matter more than a small AUC gain. Logistic regression gives coefficients, probabilities and a transparent baseline. A gradient-boosted model is the next experiment, not the first.

**"Is 0.871 AUC good?"**
For a 22.5% base rate, yes, and the quartile lift is the business-relevant check: 66.7% vs 0%. But the live sample is seven projects, so I present it as cross-validated historical evidence, not production accuracy.

**"Did you leak the future?"**
No. Features stop at 25% of each timeline. The label is the final overrun. Early maximum overrun was excluded because it is effectively the outcome for projects that already breached.

**"Why is cannibalization negative?"**
Nearby stores grew 2.65% less than far controls. The interval excludes zero, so the effect is distinguishable from noise. It does not mean the promotion destroys revenue; it means some of the gross lift is redirected.

**"What would you do with real data?"**
Replace the timeline EVM proxy with percent-complete, add cost categories, recalibrate on real outcomes, and track precision at the top 10 rather than AUC. Also test the promotion through a full quarter to capture seasonality.

**"What is the biggest weakness?"**
The live portfolio is too small and too benign to validate the model, and the experiment is simulated. The methods are production-shaped; the evidence is historical and synthetic. I would not put the model in an escalation policy without two quarters of real outcomes.

## Fallbacks

| If this fails | Do this |
|---|---|
| Tableau will not open | Use `output/pmo_report.html`; it has the same four stories |
| Projector is small | Zoom the HTML to 125%; use the KPI band and one table per section |
| No internet | Everything runs offline; the demo is designed for it |
| A phase fails | Run `python run_all.py --report --export-bi` again; the DBs rebuild from CSVs |
| Time is cut to 3 minutes | Use the three-minute version above |

## After the demo

Send the repo link, `CASE_STUDY.md`, and the PDF of the report. If the interviewer asks for a writing sample, send the case study, not the README. If they ask for code, point at `sql/02_views.sql`, `scripts/experiment.py` and `scripts/risk_model.py` in that order.
