import notify
from config import load_config
from db import get_connection, query_df


def _alerts(warehouse):
    conn = get_connection(warehouse)
    try:
        return query_df(conn, "SELECT * FROM v_alert_log_enriched")
    finally:
        conn.close()


def test_filter_alerts_by_severity(warehouse):
    alerts = _alerts(warehouse)

    critical_only = notify.filter_alerts(alerts, "CRITICAL")
    assert set(critical_only["alert_type"]) == {"CRITICAL"}

    all_alerts = notify.filter_alerts(alerts, "WARNING")
    assert len(all_alerts) >= len(critical_only)


def test_payload_mentions_critical_projects(warehouse):
    payload = notify.build_slack_payload(_alerts(warehouse), "CRITICAL")
    assert "PMO Burn Risk" in payload["text"]
    assert "TST-001" in payload["text"]


def test_dry_run_without_webhook(warehouse, monkeypatch, capsys):
    monkeypatch.delenv("PMO_SLACK_WEBHOOK_URL", raising=False)

    sent = notify.notify_alerts(_alerts(warehouse), load_config(), dry_run=None)

    assert sent is False
    assert "dry run" in capsys.readouterr().out


def test_send_slack_posts_payload(warehouse, monkeypatch):
    captured = {}

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    def fake_urlopen(request, timeout=10):
        captured["url"] = request.full_url
        captured["body"] = request.data.decode("utf-8")
        return FakeResponse()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("PMO_SLACK_WEBHOOK_URL", "https://example.test/hook")

    sent = notify.notify_alerts(_alerts(warehouse), load_config())

    assert sent is True
    assert captured["url"] == "https://example.test/hook"
    assert "PMO Burn Risk" in captured["body"]
