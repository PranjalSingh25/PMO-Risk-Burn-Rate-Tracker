"""
Self-contained HTML report.

Renders a single-file dashboard (inline CSS, no JavaScript, no CDN) from
the SQLite warehouse, so the project demos without Power BI or network.
"""

import html
from pathlib import Path

import pandas as pd

from alerts import ALERTS_SQL, SUMMARY_SQL
from config import load_config, resolve_path
from db import DB_PATH, get_connection, query_df

STATUS_COLORS = {
    "CRITICAL": "#ff4444",
    "WARNING": "#ffa500",
    "ON TRACK": "#00ff7f",
}


def _money(value) -> str:
    if pd.isna(value):
        return "-"
    return f"${value:,.0f}"


def _pct(value) -> str:
    if pd.isna(value):
        return "-"
    return f"{value * 100:+.2f}%"


def _p_value(value) -> str:
    if pd.isna(value):
        return "-"
    if value < 0.001:
        return "<0.001"
    return f"{value:.3f}"


def _bar(value: float, max_abs: float, color: str) -> str:
    width = 0 if not max_abs else min(abs(value) / max_abs, 1.0) * 100
    return (
        '<div class="bar-track">'
        f'<div class="bar-fill" style="width:{width:.1f}%;background:{color}"></div>'
        "</div>"
    )


def _load_frames(db_path: Path):
    conn = get_connection(Path(db_path))
    try:
        summary = query_df(conn, SUMMARY_SQL)
        alerts = query_df(conn, ALERTS_SQL)
    finally:
        conn.close()
    return summary, alerts


def _safe_frame(conn, sql: str):
    try:
        return query_df(conn, sql)
    except Exception:
        return None


def _load_extras(db_path: Path):
    """Load optional experiment/model sections, tolerating older warehouses."""
    conn = get_connection(Path(db_path))
    try:
        experiment = _safe_frame(conn, "SELECT * FROM experiment_results")
        segments = _safe_frame(conn, "SELECT * FROM v_experiment_segments ORDER BY lift_pct DESC")
        cannibalization = _safe_frame(conn, "SELECT * FROM v_cannibalization")
        risk = _safe_frame(
            conn, "SELECT * FROM model_overrun_risk ORDER BY risk_score DESC")
        as_of = _safe_frame(
            conn, "SELECT MAX(as_of_date) AS as_of_date FROM kpi_project_snapshot")
        model_metrics = _safe_frame(
            conn, "SELECT metric_name, metric_value FROM model_metrics")
    finally:
        conn.close()
    as_of_date = None
    if as_of is not None and not as_of.empty and pd.notna(as_of.iloc[0, 0]):
        as_of_date = str(as_of.iloc[0, 0])
    return experiment, segments, cannibalization, risk, as_of_date, model_metrics


def _render(summary: pd.DataFrame, alerts: pd.DataFrame, max_alerts: int,
            experiment: pd.DataFrame | None = None,
            segments: pd.DataFrame | None = None,
            cannibalization: pd.DataFrame | None = None,
            risk: pd.DataFrame | None = None,
            as_of: str | None = None,
            model_metrics: pd.DataFrame | None = None) -> str:
    critical = int((summary["status_flag"] == "CRITICAL").sum())
    warning = int((summary["status_flag"] == "WARNING").sum())
    total_projected = float(summary["projected_overrun_usd"].sum()) if not summary.empty else 0.0
    avg_health = float(summary["health_score"].mean()) if not summary.empty else 0.0
    max_overrun = float(summary["overrun_pct"].abs().max()) if not summary.empty else 0.0

    cards = [
        ("Projects", str(len(summary)), "#00d4ff"),
        ("Critical now", str(critical), STATUS_COLORS["CRITICAL"]),
        ("Warnings now", str(warning), STATUS_COLORS["WARNING"]),
        ("Alerts logged", str(len(alerts)), "#ffa500"),
        ("Projected overrun", _money(total_projected), "#ffd700"),
        ("Avg health", f"{avg_health:.1f}/100", "#00ff7f"),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{html.escape(label)}</div>'
        f'<div class="value" style="color:{color}">{html.escape(value)}</div></div>'
        for label, value, color in cards
    )

    rows = []
    for row in summary.itertuples():
        status = row.status_flag
        color = STATUS_COLORS.get(status, "#c9d1d9")
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(row.project_id))}</td>"
            f"<td>{html.escape(str(row.client))}</td>"
            f"<td><span class=\"pill\" style=\"border-color:{color};color:{color}\">"
            f"{html.escape(status)}</span></td>"
            f"<td>{row.overrun_pct * 100:+.1f}%"
            f"{_bar(row.overrun_pct, max_overrun, color if row.overrun_pct > 0 else '#00ff7f')}</td>"
            f"<td>{row.health_score:.0f}</td>"
            f"<td>{row.cpi:.2f}</td>"
            f"<td>{row.spi:.2f}</td>"
            f"<td>{_money(row.eac_usd)}</td>"
            f"<td>{_money(row.projected_overrun_usd)}</td>"
            "</tr>"
        )

    alert_rows = []
    for row in alerts.head(max_alerts).itertuples():
        color = STATUS_COLORS.get(row.alert_type, "#c9d1d9")
        alert_rows.append(
            "<tr>"
            f"<td><span class=\"pill\" style=\"border-color:{color};color:{color}\">"
            f"{html.escape(str(row.alert_type))}</span></td>"
            f"<td>{html.escape(str(row.project_id))}</td>"
            f"<td>{html.escape(str(row.client))}</td>"
            f"<td>{html.escape(str(row.alert_date))}</td>"
            f"<td>{row.overrun_pct:.1f}%</td>"
            f"<td>{_money(row.overrun_usd)}</td>"
            f"<td>{_money(row.projected_overrun_usd)}</td>"
            "</tr>"
        )
    if not alert_rows:
        alert_rows.append('<tr><td colspan="7">No alerts recorded.</td></tr>')

    experiment_html = ""
    if experiment is not None and not experiment.empty:
        row = experiment.iloc[0]
        cann = cannibalization.iloc[0] if cannibalization is not None and not cannibalization.empty else None
        cann_pct = cann["cannibalization_pct"] if cann is not None else None

        experiment_cards = "".join(
            f'<div class="card"><div class="label">{html.escape(label)}</div>'
            f'<div class="value" style="color:{color}">{html.escape(value)}</div></div>'
            for label, value, color in [
                ("Direct lift", _pct(row["lift_pct"]), "#00ff7f"),
                ("95% CI", f'{_pct(row["ci_low"])} to {_pct(row["ci_high"])}', "#00d4ff"),
                ("p-value", _p_value(row["p_value"]), "#ffd700"),
                ("Incremental revenue", _money(row["incremental_revenue"]), "#00ff7f"),
                ("Cannibalization", _pct(cann_pct) if cann_pct is not None else "-", "#ffa500"),
            ]
        )

        segment_rows = []
        if segments is not None and not segments.empty:
            for segment in segments.itertuples():
                segment_rows.append(
                    "<tr>"
                    f"<td>{html.escape(str(segment.region))}</td>"
                    f"<td>{html.escape(str(segment.store_format))}</td>"
                    f"<td>{int(segment.pairs)}</td>"
                    f"<td>{_pct(segment.lift_pct)}</td>"
                    f"<td>{_money(segment.avg_incremental_weekly_revenue)}</td>"
                    "</tr>"
                )
        if not segment_rows:
            segment_rows.append('<tr><td colspan="5">No segment data.</td></tr>')

        experiment_html = f"""
  <h2>Promotion experiment</h2>
  <div class="note">
    {int(row["pairs"])} matched pairs, pre/post design. Cannibalization compares
    nearby spillover stores with far controls, not the paired controls.
  </div>
  <div class="cards">{experiment_cards}</div>
  <table>
    <thead><tr>
      <th>Region</th><th>Format</th><th>Pairs</th><th>Lift</th><th>Incremental / week</th>
    </tr></thead>
    <tbody>{''.join(segment_rows)}</tbody>
  </table>
"""

    risk_html = ""
    if risk is not None and not risk.empty:
        band_colors = {"HIGH": "#ff4444", "MEDIUM": "#ffa500", "LOW": "#00ff7f"}
        risk_rows = []
        for item in risk.itertuples():
            color = band_colors.get(item.risk_band, "#c9d1d9")
            actual = "Yes" if int(item.actual_material_overrun) == 1 else "No"
            risk_rows.append(
                "<tr>"
                f"<td>{html.escape(str(item.project_id))}</td>"
                f"<td>{item.risk_score:.2f}</td>"
                f"<td><span class=\"pill\" style=\"border-color:{color};color:{color}\">"
                f"{html.escape(str(item.risk_band))}</span></td>"
                f"<td>{html.escape(actual)}</td>"
                f"<td>{html.escape(str(item.top_driver))}</td>"
                "</tr>"
            )

        metrics_note = (
            "Logistic regression trained on 120 simulated historical projects, "
            "scored at the 25% timeline cutoff. The target is finishing more than "
            "4% over budget. None of the seven live projects finished above 4%, so "
            "the live column checks false positives; the evidence is the "
            "cross-validated result."
        )
        if model_metrics is not None and not model_metrics.empty:
            values = dict(zip(
                model_metrics["metric_name"], model_metrics["metric_value"]))
            if {"roc_auc", "pr_auc", "brier"} <= values.keys():
                top = values.get("top_quartile_overrun_rate")
                bottom = values.get("bottom_quartile_overrun_rate")
                quartiles = (
                    f" Top quartile {top:.0%} vs bottom {bottom:.0%}."
                    if top is not None and bottom is not None else ""
                )
                metrics_note = (
                    "Logistic regression trained on 120 simulated historical "
                    f"projects, scored at the {values.get('cutoff_pct', 0.25):.0%} "
                    "timeline cutoff. Cross-validated "
                    f"ROC AUC {values['roc_auc']:.3f}, PR AUC {values['pr_auc']:.3f}, "
                    f"Brier {values['brier']:.3f}.{quartiles} None of the seven live "
                    "projects finished above the 4% materiality line, so the live "
                    "column checks false positives; the evidence is the "
                    "cross-validated result."
                )

        risk_html = f"""
  <h2>Escalation priority (model)</h2>
  <div class="note">{metrics_note}</div>
  <table>
    <thead><tr>
      <th>Project</th><th>Risk score</th><th>Band</th><th>Actual overrun?</th><th>Top driver</th>
    </tr></thead>
    <tbody>{''.join(risk_rows)}</tbody>
  </table>
"""

    if as_of is None:
        if "as_of_date" in summary.columns:
            as_of = str(summary["as_of_date"].max())
        elif "alert_date" in alerts.columns and not alerts.empty:
            as_of = str(alerts["alert_date"].max())
        else:
            as_of = "n/a"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PMO Burn Risk Report</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 32px; background: #0d1117; color: #c9d1d9;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
  }}
  h1 {{ margin: 0 0 4px; font-size: 26px; color: #ffffff; }}
  .sub {{ color: #8b949e; margin-bottom: 28px; }}
  .cards {{ display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 28px; }}
  .card {{
    background: #161b22; border: 1px solid #30363d; border-radius: 10px;
    padding: 16px 20px; min-width: 150px;
  }}
  .card .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: #8b949e; }}
  .card .value {{ font-size: 28px; font-weight: 700; margin-top: 6px; }}
  h2 {{ font-size: 18px; margin: 28px 0 12px; color: #ffffff; }}
  table {{ width: 100%; border-collapse: collapse; background: #161b22; border-radius: 10px; overflow: hidden; }}
  th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #21262d; font-size: 14px; }}
  th {{ color: #8b949e; font-weight: 600; text-transform: uppercase; font-size: 12px; letter-spacing: .06em; }}
  tr:last-child td {{ border-bottom: none; }}
  .pill {{ border: 1px solid; border-radius: 999px; padding: 2px 10px; font-size: 12px; }}
  .bar-track {{ background: #21262d; height: 8px; border-radius: 4px; margin-top: 6px; overflow: hidden; }}
  .bar-fill {{ height: 100%; }}
  .note {{ color: #8b949e; font-size: 13px; margin: -4px 0 14px; max-width: 900px; line-height: 1.5; }}
</style>
</head>
<body>
  <h1>PMO Burn Risk Report</h1>
  <div class="sub">Warehouse as of {html.escape(as_of)} - project portfolio, promotion experiment and risk model</div>
  <div class="cards">{cards_html}</div>

  <h2>Project position</h2>
  <table>
    <thead><tr>
      <th>Project</th><th>Client</th><th>Status</th><th>Overrun</th>
      <th>Health</th><th>CPI</th><th>SPI</th><th>EAC</th><th>Projected overrun</th>
    </tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
{risk_html}{experiment_html}
  <h2>Alert history</h2>
  <table>
    <thead><tr>
      <th>Type</th><th>Project</th><th>Client</th><th>Date</th>
      <th>Overrun</th><th>Overrun $</th><th>Projected $</th>
    </tr></thead>
    <tbody>{''.join(alert_rows)}</tbody>
  </table>
</body>
</html>
"""


def build_report(config: dict | None = None,
                 summary: pd.DataFrame | None = None,
                 alerts: pd.DataFrame | None = None,
                 db_path: Path = DB_PATH,
                 output_path: str | Path | None = None) -> Path:
    cfg = config or load_config()
    report_cfg = cfg.get("report", {})
    target = Path(output_path) if output_path else resolve_path(
        report_cfg.get("output_path", "output/pmo_report.html"))
    max_alerts = int(report_cfg.get("max_alerts", 10))

    if summary is None or alerts is None:
        db_summary, db_alerts = _load_frames(db_path)
        summary = db_summary if summary is None else summary
        alerts = db_alerts if alerts is None else alerts

    extras = _load_extras(db_path)
    document = _render(summary, alerts, max_alerts, *extras)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")

    print(f"\n  [report] Wrote {target}")
    return target


if __name__ == "__main__":
    build_report()
