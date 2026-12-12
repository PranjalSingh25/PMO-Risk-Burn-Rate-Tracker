# Resume bullets

Tailored for **Associate Consultant, Launch Program 2027 – India (R-287684)**.
Primary track: **Performance Analytics**. Secondary: **Business Experimentation**.

## Project entry

**PMO Burn Risk & Experimentation Platform** — Python, SQL, scikit-learn, Tableau/Power BI
*Independent project · [Month Year] – [Month Year] · [Repository link]*

- Built a SQLite star-schema warehouse over 1,399 daily telemetry rows for a 7-project, $6.7M hardware deployment portfolio; computed burn rate, overrun, earned-value (CPI/SPI/EAC), health scores and threshold alerts entirely in SQL using CTEs and window functions.
- Replaced a manual spreadsheet review with a reproducible four-phase pipeline (`generate → clean → warehouse/alerts → SQL report`) plus a 14-check data quality gate that blocks publication on orphan facts, missing days, stale snapshots or reconciliation failures.
- Designed and analysed a matched-pair promotion experiment across 140 stores (50 pairs + 40 spillover controls, 8 pre/8 test weeks): measured **+8.20% direct lift** (95% CI +6.92% to +9.48%, p < 0.001) and **$84,649 incremental revenue**, then quantified **−2.65% cannibalization** at nearby stores, reducing the dense-market net lift to **+5.56%**.
- Trained a logistic-regression propensity model on 120 historical projects using only the first 25% of each timeline; achieved **ROC AUC 0.871**, PR AUC 0.731 and Brier 0.134, with a **66.7%** material-overrun rate in the top quartile versus **0%** in the bottom.
- Translated model output into an escalation queue (HIGH/MEDIUM/LOW bands) and a rollout recommendation segmented by format and region; documented limitations, excluded leaky features, and defined a 30/60/90-day validation plan.
- Packaged the analysis as a single-file HTML dashboard, six Tableau/Power BI extracts and a written case study; covered the pipeline with 41 pytest tests and a GitHub Actions matrix across Python 3.10–3.12.

## Shorter version (three bullets)

- Built an end-to-end PMO analytics platform in SQL and Python: star schema, burn-rate and earned-value views, threshold alerts, 14-check quality gate and executive dashboard for a $6.7M simulated deployment portfolio.
- Ran a 140-store matched-pair experiment that found **+8.20% lift** and **$84,649 incremental revenue**, but **−2.65% cannibalization**, changing the recommendation from "roll out" to "roll out by density."
- Trained and validated an early-warning overrun model (**AUC 0.871**) that concentrates two-thirds of material overruns in the top quartile; documented the leakage trade-off and the limits of a seven-project live sample.

## Skills block

**Analytics:** SQL (SQLite; CTEs, window functions, star schema, data quality checks), Python (pandas, NumPy, SciPy, scikit-learn), Excel, Tableau, Power BI.
**Methods:** A/B and matched-pair experimentation, hypothesis testing, confidence intervals, bootstrap, logistic regression, cross-validation, calibration, earned-value management (EVM), KPI design.
**Consulting:** structured problem solving, hypothesis-driven analysis, stakeholder-ready writing, recommendation development, implementation planning.

## Keyword coverage (ATS)

SQL, Python, pandas, NumPy, SciPy, scikit-learn, Tableau, Power BI, data modeling, star schema, ETL, data quality, KPI, dashboard, experimentation, A/B testing, causal inference, matched pairs, statistical significance, confidence interval, logistic regression, predictive modeling, risk analytics, earned value, PMO, consulting, stakeholder communication, Git, GitHub Actions, pytest.

## Notes

- Keep the numbers exactly as above unless you rerun the pipeline; the canonical values are in `output/experiment_lift.csv` and `output/model_metrics.json`.
- The project uses **simulated data**. Do not write "managed a $6.7M portfolio" or "delivered $84k in revenue." Write "built and validated on a simulated portfolio" or "modelled a $6.7M portfolio."
- If space is tight, drop the fifth bullet first and keep the experiment and model results. Those are the differentiators.
- Do not list the Forage simulation as work experience. If you complete it, put it under "Professional Development" with the completion date.
