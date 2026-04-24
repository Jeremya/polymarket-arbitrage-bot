# tests/test_alignment.py
import json
from decimal import Decimal

import fakeredis.aioredis
import pytest

from hermes.alignment import evaluate_market
from hermes.models import Direction
from hermes.storage.redis_state import RedisState


async def _make_redis_with_signal(direction: str, strength: str) -> RedisState:
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)
    signal_json = json.dumps({
        "direction": direction,
        "strength": strength,
        "best_bid": "0.48",
        "best_ask": "0.50",
        "spread": "0.02",
        "bid_depth": "200",
        "ask_depth": "50",
        "imbalance": strength,
    })
    await state.store_layer_signal("0xabc", "orderbook", signal_json, ttl_secs=660)
    return state


async def test_evaluate_market_emits_candidate_on_strong_signal():
    state = await _make_redis_with_signal("yes", "0.60")

    candidate = await evaluate_market(
        market_id="0xabc",
        slug="btc-up",
        question="Will BTC go up?",
        yes_token_id="tok_yes",
        redis_state=state,
        min_partial_strength=Decimal("0.40"),
        standard_alert_threshold=Decimal("75"),
        critical_alert_threshold=Decimal("85"),
        market_cooldown_secs=1800,
        critical_cooldown_secs=900,
    )

    assert candidate is not None
    assert candidate.direction == Direction.YES
    assert candidate.score == Decimal("60.0")
    assert candidate.tag == "HERMES-PARTIAL"
    assert not candidate.vetoed


async def test_evaluate_market_returns_none_when_no_signal():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    candidate = await evaluate_market(
        market_id="0xabc",
        slug="btc-up",
        question="Will BTC go up?",
        yes_token_id="tok_yes",
        redis_state=state,
        min_partial_strength=Decimal("0.40"),
        standard_alert_threshold=Decimal("75"),
        critical_alert_threshold=Decimal("85"),
        market_cooldown_secs=1800,
        critical_cooldown_secs=900,
    )

    assert candidate is None


async def test_evaluate_market_returns_none_below_min_strength():
    state = await _make_redis_with_signal("yes", "0.30")

    candidate = await evaluate_market(
        market_id="0xabc",
        slug="btc-up",
        question="Will BTC go up?",
        yes_token_id="tok_yes",
        redis_state=state,
        min_partial_strength=Decimal("0.40"),
        standard_alert_threshold=Decimal("75"),
        critical_alert_threshold=Decimal("85"),
        market_cooldown_secs=1800,
        critical_cooldown_secs=900,
    )

    assert candidate is None


async def test_evaluate_market_vetoes_when_in_cooldown():
    state = await _make_redis_with_signal("yes", "0.60")
    await state.set_cooldown("0xabc", "standard", ttl_secs=1800)

    candidate = await evaluate_market(
        market_id="0xabc",
        slug="btc-up",
        question="Will BTC go up?",
        yes_token_id="tok_yes",
        redis_state=state,
        min_partial_strength=Decimal("0.40"),
        standard_alert_threshold=Decimal("75"),
        critical_alert_threshold=Decimal("85"),
        market_cooldown_secs=1800,
        critical_cooldown_secs=900,
    )

    assert candidate is not None
    assert candidate.vetoed
    assert candidate.suppression_reason == "cooldown"


async def test_evaluate_market_sets_cooldown_after_firing():
    state = await _make_redis_with_signal("yes", "0.60")

    await evaluate_market(
        market_id="0xabc",
        slug="btc-up",
        question="Will BTC go up?",
        yes_token_id="tok_yes",
        redis_state=state,
        min_partial_strength=Decimal("0.40"),
        standard_alert_threshold=Decimal("75"),
        critical_alert_threshold=Decimal("85"),
        market_cooldown_secs=1800,
        critical_cooldown_secs=900,
    )

    assert await state.is_in_cooldown("0xabc", "standard")
