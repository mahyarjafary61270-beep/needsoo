"""Unit tests for Stage e features: diagnostics redaction, favorites, and sorting."""

from pathlib import Path

from phoenix.diagnostics import build_diagnostics_report, redact_secrets
from phoenix.secrets_store import SecretsStore
from phoenix.windscribe_api import ProxyLocation


def test_redact_secrets_removes_credentials_and_tokens() -> None:
    """Verify passwords, session hashes, bearer tokens, and URLs are redacted."""
    raw = (
        '{"username": "alice", "password": "MySecretPassword123", '
        '"session_auth_hash": "abc123session", "proxy_password": "pwp"} '
        "Authorization: Bearer tok_super_secret "
        "https://proxyuser:proxypass@de-fra.example.net:443"
    )
    cleaned = redact_secrets(raw)
    assert "MySecretPassword123" not in cleaned
    assert "abc123session" not in cleaned
    assert "pwp" not in cleaned
    assert "tok_super_secret" not in cleaned
    assert "proxypass" not in cleaned
    assert "[REDACTED]" in cleaned


def test_build_diagnostics_report_redacts_logs(tmp_path: Path) -> None:
    """Verify diagnostics report includes metadata and redacts log files."""
    app_log = tmp_path / "phoenix.log"
    engine_log = tmp_path / "engine.log"
    app_log.write_text("INFO token=secret_tok_999\n", encoding="utf-8")
    engine_log.write_text("INFO connected via https://u:p@host:443\n", encoding="utf-8")

    report = build_diagnostics_report(
        status="Protected",
        public_ip="1.2.3.4",
        selected_location="Germany — Frankfurt",
        app_log_path=app_log,
        engine_log_path=engine_log,
    )
    assert "Phoenix Diagnostics" in report
    assert "secret_tok_999" not in report
    assert "u:p" not in report
    assert "1.2.3.4" in report


def test_favorites_and_last_location_persistence(tmp_path: Path) -> None:
    """Verify favorites and last_location_id persist cleanly in prefs.json."""
    store = SecretsStore(data_dir=tmp_path)
    store.save_prefs(favorites=["DE-10", "NL-20"], last_location_id="NL-20")

    loaded = store.load_prefs()
    assert loaded["favorites"] == ["DE-10", "NL-20"]
    assert loaded["last_location_id"] == "NL-20"


def test_latency_sorting_order() -> None:
    """Verify locations sort fastest-first, placing untested/timeout last."""
    locs = [
        ProxyLocation("1", "Slow", "US", "NYC", "a.net", latency_ms=320),
        ProxyLocation("2", "Untested", "UK", "LON", "b.net", latency_ms=None),
        ProxyLocation("3", "Fast", "DE", "FRA", "c.net", latency_ms=45),
    ]
    sorted_locs = sorted(
        locs,
        key=lambda l: (l.latency_ms is None, l.latency_ms or 999999, l.name),
    )
    assert [l.location_id for l in sorted_locs] == ["3", "1", "2"]
