# hermes/config.py
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    poll_interval_secs: int
    snapshot_interval_secs: int
    alignment_window_secs: int
    standard_alert_threshold: Decimal
    critical_alert_threshold: Decimal
    market_cooldown_secs: int
    critical_cooldown_secs: int
    min_recent_trades: int
    max_spread_pct: Decimal
    min_visible_depth: Decimal
    min_partial_strength: Decimal
    redis_url: str
    sqlite_path: str
    telegram_bot_token: str
    telegram_chat_id: str
    gamma_api_url: str
    clob_api_url: str
    max_concurrent_clob_requests: int
    request_timeout_secs: int
    log_level: str


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        poll_interval_secs=int(os.environ["POLL_INTERVAL_SECS"]),
        snapshot_interval_secs=int(os.environ["SNAPSHOT_INTERVAL_SECS"]),
        alignment_window_secs=int(os.environ["ALIGNMENT_WINDOW_SECS"]),
        standard_alert_threshold=Decimal(os.environ["STANDARD_ALERT_THRESHOLD"]),
        critical_alert_threshold=Decimal(os.environ["CRITICAL_ALERT_THRESHOLD"]),
        market_cooldown_secs=int(os.environ["MARKET_COOLDOWN_SECS"]),
        critical_cooldown_secs=int(os.environ["CRITICAL_COOLDOWN_SECS"]),
        min_recent_trades=int(os.environ["MIN_RECENT_TRADES"]),
        max_spread_pct=Decimal(os.environ["MAX_SPREAD_PCT"]),
        min_visible_depth=Decimal(os.environ["MIN_VISIBLE_DEPTH"]),
        min_partial_strength=Decimal(os.environ.get("MIN_PARTIAL_STRENGTH", "0.40")),
        redis_url=os.environ["REDIS_URL"],
        sqlite_path=os.environ.get("SQLITE_PATH", "hermes.db"),
        telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        telegram_chat_id=os.environ["TELEGRAM_CHAT_ID"],
        gamma_api_url=os.environ.get("GAMMA_API_URL", "https://gamma-api.polymarket.com"),
        clob_api_url=os.environ.get("CLOB_API_URL", "https://clob.polymarket.com"),
        max_concurrent_clob_requests=int(os.environ.get("MAX_CONCURRENT_CLOB_REQUESTS", "10")),
        request_timeout_secs=int(os.environ.get("REQUEST_TIMEOUT_SECS", "10")),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
    )
