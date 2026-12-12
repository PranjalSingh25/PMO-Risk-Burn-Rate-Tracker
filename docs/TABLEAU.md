# Tableau dashboard build guide

The CSV extracts in `output/` are designed to be dropped straight into Tableau Desktop or Tableau Public. No database driver is required, and the three original Power BI files are unchanged.

Run this first:

```bash
python run_all.py --report --export-bi
```

## 1. Files and grain

| File | Grain | Primary key | Use |
|---|---|---|---|
| `bi_project_summary.csv` | one row per project | `project_id` | KPI cards, project table, scatter |
| `bi_monthly_burn.csv` | project × month | `project_id` + `month` | Burn trend line |
| `bi_alert_log.csv` | one row per alert event | `alert_id` | Alert history, severity mix |
| `bi_experiment_lift.csv` | one row per experiment | `experiment_id` | Headline lift, CI, cannibalization |
| `bi_experiment_segments.csv` | region × format | `region` + `store_format` | Segment bar chart |
| `bi_risk_scores.csv` | one row per project | `project_id` | Risk table, escalation queue |

If you prefer a live connection, install the SQLite ODBC driver and point Tableau at `data/pmo.db`; the same columns are exposed by `kpi_project_snapshot`, `v_monthly_burn`, `v_alert_log_enriched`, `experiment_results`, `v_experiment_segments` and `model_overrun_risk`.

## 2. Connect and relate

1. **Connect > Text file** and add `bi_project_summary.csv`.
2. Add the other files as separate connections on the same data source.
3. In the logical layer, relate:
   - `bi_project_summary.project_id` → `bi_monthly_burn.project_id`
   - `bi_project_summary.project_id` → `bi_alert_log.project_id`
   - `bi_project_summary.project_id` → `bi_risk_scores.project_id`
4. Leave the experiment files unrelated. They are a separate analysis with a different grain; forcing a relationship would duplicate rows.
5. Check types: `as_of_date`, `alert_date` and `month` as Date; all `*_usd`, `*_pct`, `risk_score`, `lift_pct` fields as Number (decimal).

## 3. Calculated fields

Create these on the relevant data source.

```tableau
// Portfolio
Projected Overrun $ = SUM([projected_overrun_usd])
Avg Health = AVG([health_score])
Projects = COUNTD([project_id])
Critical Events = COUNTD(IF [alert_type] = "CRITICAL" THEN [alert_id] END)
Warning Events = COUNTD(IF [alert_type] = "WARNING" THEN [alert_id] END)

Overrun Label =
IF [overrun_pct] >= 0 THEN "+" + STR(ROUND([overrun_pct] * 100, 1)) + "%"
ELSE STR(ROUND([overrun_pct] * 100, 1)) + "%"
END

Risk Color =
CASE [risk_band]
WHEN "HIGH" THEN "#ff4444"
WHEN "MEDIUM" THEN "#ffa500"
ELSE "#00ff7f"
END
```

```tableau
// Experiment
Lift % = [lift_pct] * 100
CI Label =
"+" + STR(ROUND([ci_low] * 100, 1)) + "% to +"
+ STR(ROUND([ci_high] * 100, 1)) + "%"

Incremental Revenue = [incremental_revenue]
Cannibalization % = [cannibalization_pct] * 100
Net Dense Lift % = ([lift_pct] + [cannibalization_pct]) * 100

Significant? =
IF [p_value] < 0.05 AND [ci_low] > 0 THEN "Yes" ELSE "No" END
```

```tableau
// Model
High Risk Projects = COUNTD(IF [risk_band] = "HIGH" THEN [project_id] END)
Modeled Risk % = [risk_score] * 100
```

## 4. Worksheets

### 4.1 KPI band

Four `Text` sheets, or one sheet with four `Measure Names`:

| Metric | Field | Format |
|---|---|---|
| Projects | `COUNTD(project_id)` | integer |
| Projected overrun | `SUM(projected_overrun_usd)` | currency, $k |
| Critical / warning events | `COUNTD(alert_id)` by `alert_type` | integer |
| Average health | `AVG(health_score)` | 1 decimal, suffix `/100` |

Place them across the top of the dashboard. Use a red mark for critical, amber for warning, green for health above 85.

### 4.2 Burn trend

- Rows: `SUM(planned_usd)` and `SUM(actual_usd)`
- Columns: `month` (continuous)
- Detail: `project_id`
- Marks: Line; make `Measure Names` a colour
- Add a reference line at zero variance, or switch to a dual axis with variance as bars.

Keep this to one project at a time with a `Project` filter, otherwise 7 × 49 rows turn into spaghetti. A parameter-driven filter is better than a filter card for a demo.

### 4.3 Project position

- Rows: `project_id`, `client`
- Columns: `overrun_pct`, `health_score`, `projected_overrun_usd`, `risk_score`
- Marks: Text or Bar
- Colour: `status_flag` (`CRITICAL` red, `WARNING` amber, `ON TRACK` green)
- Sort descending by `overrun_pct`.

Add `risk_band` as a pill next to the score so the current state and the forward-looking view sit side by side.

### 4.4 Experiment readout

Two sheets side by side:

**Headline cards.** A text sheet showing `Lift %`, `CI Label`, `Incremental Revenue`, `Cannibalization %`, `Net Dense Lift %`, and `Significant?`.

**Segment bars.**
- Rows: `region` + `store_format`
- Columns: `AVG(lift_pct)`
- Colour: divergence around the overall lift
- Label: `ROUND(AVG([lift_pct]) * 100, 1) + "%"`
- Sort descending. The story is urban > outlet, North/South > West.

Optional third sheet: a dot plot with `lift_pct` on the x-axis and `region` on the y-axis, sized by `pairs`, to show that the strongest segments are also the thinnest.

### 4.5 Escalation queue

- Rows: `project_id`, `top_driver`
- Columns: `risk_score`
- Colour: `risk_band`
- Sort descending by `risk_score`
- Add a reference line at the HIGH threshold (0.45) and at the base rate (0.22).

This is the sheet a PMO lead would actually use on Monday morning.

### 4.6 Alert history

- Rows: `alert_date`, `project_id`, `client`
- Columns: `alert_type`, `overrun_pct`, `projected_overrun_usd`
- Colour: `alert_type`
- Filter: last 90 days for the demo; remove the filter in the production view.

## 5. Dashboard layout

A 1200 × 900 dashboard works on a laptop and exports cleanly to PDF.

```
+--------------------------------------------------------------+
| Title: PMO Burn Risk | as of <date>                          |
+--------------------------------------------------------------+
| Projects | Projected overrun | Critical | Warnings | Health   |
+-----------------------------------+--------------------------+
| Burn trend (selected project)     | Project position table   |
|                                   |                          |
+-----------------------------------+--------------------------+
| Experiment lift cards             | Segment bars             |
+-----------------------------------+--------------------------+
| Escalation queue (model)          | Alert history            |
+--------------------------------------------------------------+
```

Formatting:

- Background `#0d1117`, containers `#161b22`, text `#c9d1d9`.
- Accent `#00d4ff`; positive `#00ff7f`; warning `#ffa500`; critical `#ff4444`.
- Remove gridlines and zero lines except where they carry meaning.
- Use `$k` for money and one decimal for percentages.
- Put the "simulated data" note in the footer. It is a portfolio piece, not a client report.

## 6. Interactivity

Keep it to three actions:

1. **Project selector** → filters burn trend, project table and alert history.
2. **Risk band highlight** → selecting a band filters the escalation queue.
3. **Segment highlight** → selecting a segment shows its lift and pair count in a tooltip.

Avoid parameter-heavy "what-if" controls in a 7-minute demo. They add clicks and rarely change the decision.

## 7. Publishing

- **Tableau Public:** publish the dashboard, enable the data extract, and keep the CSV download optional. Do not publish a local file path.
- **PDF:** `File > Print to PDF` at 1200 × 900 for the portfolio attachment.
- **Screenshot:** capture at 2× scale for the README. The existing `dashboard_screenshot.png` is the Power BI version; consider replacing it with the combined Tableau view.

## 8. Power BI equivalent

`POWERBI_SETUP.md` covers the original three-file dashboard. The new extracts can be added as a second page:

- `bi_project_summary` → KPI cards, status matrix, risk column
- `bi_monthly_burn` → burn trend
- `bi_experiment_lift` + `bi_experiment_segments` → experiment page
- `bi_risk_scores` → escalation table

The DAX measures in `POWERBI_SETUP.md` still apply; add `SUM(bi_project_summary[projected_overrun_usd])` and `AVERAGE(bi_risk_scores[risk_score])` for the new cards.
