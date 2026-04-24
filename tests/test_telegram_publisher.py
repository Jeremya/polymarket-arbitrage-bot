# tests/test_telegram_publisher.py
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hermes.models import AlertCandidate, Direction
from hermes.publishers.telegram import format_alert, send_alert


def _make_candidate(score: str = "82.0", direction: Direction = Direction.YES) -> AlertCandidate:
    return AlertCandidate(
        market_id="0xabc",
        token_id="tok_yes",
        slug="btc-up",
        question="Will BTC go up?",
        direction=direction,
        score=Decimal(score),
        aligned_layers=["orderbook"],
        tag="HERMES-PARTIAL",
        vetoed=False,
        suppression_reason=None,
        created_at="2026-04-23T12:00:00+00:00",
        evidence={
            "imbalance": "0.82",
            "spread": "0.02",
            "bid_depth": "200",
            "ask_depth": "50",
        },
    )


def test_format_alert_contains_required_fields():
    msg = format_alert(_make_candidate())

    assert "[HERMES-PARTIAL]" in msg
    assert "btc-up" in msg
    assert "82" in msg
    assert "orderbook" in msg
    assert "YES" in msg
    assert "imbalance=0.82" in msg


def test_format_alert_labels_critical_correctly():
    msg = format_alert(_make_candidate(score="90.0"))

    assert "CRITICAL" in msg


def test_format_alert_labels_high_correctly():
    msg = format_alert(_make_candidate(score="80.0"))

    assert "HIGH" in msg


async def test_send_alert_returns_true_on_success():
    bot = MagicMock()
    bot.send_message = AsyncMock(return_value=None)

    result = await send_alert(bot, "-100123", "test message")

    assert result is True
    bot.send_message.assert_awaited_once_with(chat_id="-100123", text="test message")


async def test_send_alert_retries_and_returns_false_on_persistent_failure():
    from telegram.error import TelegramError

    bot = MagicMock()
    bot.send_message = AsyncMock(side_effect=TelegramError("network error"))

    result = await send_alert(bot, "-100123", "test message", max_retries=3)

    assert result is False
    assert bot.send_message.await_count == 3
