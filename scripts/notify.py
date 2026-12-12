"""
Slack notifications for burn-risk alerts.

The webhook URL is read from an environment variable (never committed).
With no URL configured the notifier runs in dry-run mode and prints the
exact message it would send, which keeps local runs and CI safe.
"""

import json
import os
import urllib.request

import pandas as pd

from config import load_config

SEVERITY_ORDER = {"WARNING": 1, "CRITICAL": 2}


def filter_alerts(alerts: pd.DataFrame, min_severity: str = "CRITICAL") -> pd.DataFrame:
    """Return only alerts at or above the configured severity."""
    if alerts is None or alerts.empty:
        return alerts

    severity = str(min_severity).upper()
    if severity not in SEVERITY_ORDER:
        raise ValueError(f"unknown severity: {min_severity!r}")

    ranks = alerts["alert_type"].str.upper().map(SEVERITY_ORDER).fillna(0)
    return alerts[ranks >= SEVERITY_ORDER[severity]]


def build_slack_payload(alerts: pd.DataFrame, min_severity: str = "CRITICAL") -> dict:
    selected = filter_alerts(alerts, min_severity)

    lines = [f"*PMO Burn Risk - {len(selected)} alert(s)*"]
    if selected.empty:
        lines.append("No alerts at this severity. All projects within tolerance.")
    for row in selected.itertuples():
        lines.append(
            f"\u2022 *{row.alert_type}* `{row.project_id}` {row.client} - "
            f"{row.overrun_pct:.1f}% over, ${row.overrun_usd:,.0f}"
        )

    return {"text": "\n".join(lines)}


def send_slack(webhook_url: str, payload: dict, timeout: int = 10) -> int:
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status


def notify_alerts(alerts: pd.DataFrame, config: dict | None = None,
                  dry_run: bool | None = None) -> bool:
    """Send a Slack digest. Returns True when a message was delivered."""
    cfg = config or load_config()
    notify_cfg = cfg.get("notify", {})

    min_severity = notify_cfg.get("min_severity", "CRITICAL")
    env_name = notify_cfg.get("webhook_env", "PMO_SLACK_WEBHOOK_URL")
    webhook_url = os.environ.get(env_name)

    payload = build_slack_payload(alerts, min_severity)

    if dry_run is None:
        dry_run = not webhook_url

    if dry_run:
        print(f"\n  [notify] dry run (set {env_name} to send):")
        print("  " + payload["text"].replace("\n", "\n  "))
        return False

    status = send_slack(webhook_url, payload)
    print(f"\n  [notify] Slack webhook returned HTTP {status}")
    return True
