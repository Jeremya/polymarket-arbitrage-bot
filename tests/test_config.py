# tests/test_config.py
import os
import pytest
from decimal import Decimal
from hermes.config import Settings, load_settings


def test_load_settings_reads_env_vars(monkeypatch):
    monkeypatch.setenv("POLL_INTERVAL_SECS", "60")
    monkeypatch.setenv("SNAPSHOT_INTERVAL_SECS", "180")
    monkeypatch.setenv("ALIGNMENT_WINDOW_SECS", "600")
    monkeypatch.setenv("STANDARD_ALERT_THRESHOLD", "75")
    monkeypatch.setenv("CRITICAL_ALERT_THRESHOLD", "85")
    monkeypatch.setenv("MARKET_COOLDOWN_SECS", "1800")
    monkeypatch.setenv("CRITICAL_COOLDOWN_SECS", "900")
    monkeypatch.setenv("MIN_RECENT_TRADES", "20")
    monkeypatch.setenv("MAX_SPREAD_PCT", "0.08")
    monkeypatch.setenv("MIN_VISIBLE_DEPTH", "250")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")

    s = load_settings()

    assert s.poll_interval_secs == 60
    assert s.standard_alert_threshold == Decimal("75")
    assert s.min_partial_strength == Decimal("0.40")
    assert s.gamma_api_url == "https://gamma-api.polymarket.com"
    assert s.max_concurrent_clob_requests == 10


def test_load_settings_raises_on_missing_required_key(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(KeyError):
        load_settings()
