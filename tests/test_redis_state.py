# tests/test_redis_state.py
import json

import fakeredis.aioredis
import pytest

from hermes.storage.redis_state import RedisState


async def test_universe_add_and_get():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    await state.add_to_universe("0xabc", "tok_yes", "btc-up", "Will BTC go up?")
    universe = await state.get_universe()

    assert "0xabc" in universe
    assert universe["0xabc"]["yes_token_id"] == "tok_yes"
    assert universe["0xabc"]["slug"] == "btc-up"


async def test_universe_clear_removes_all_entries():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    await state.add_to_universe("0xabc", "tok_yes", "btc-up", "Will BTC go up?")
    await state.clear_universe()
    universe = await state.get_universe()

    assert universe == {}


async def test_store_and_get_layer_signal():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)
    payload = json.dumps({"direction": "yes", "strength": "0.60"})

    await state.store_layer_signal("0xabc", "orderbook", payload, ttl_secs=600)
    result = await state.get_layer_signal("0xabc", "orderbook")

    assert result == payload


async def test_get_layer_signal_returns_none_when_missing():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    result = await state.get_layer_signal("0xabc", "orderbook")

    assert result is None


async def test_cooldown_set_and_check():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    assert not await state.is_in_cooldown("0xabc", "standard")

    await state.set_cooldown("0xabc", "standard", ttl_secs=1800)

    assert await state.is_in_cooldown("0xabc", "standard")


async def test_cooldown_does_not_affect_other_severity():
    r = fakeredis.aioredis.FakeRedis()
    state = RedisState(r)

    await state.set_cooldown("0xabc", "standard", ttl_secs=1800)

    assert not await state.is_in_cooldown("0xabc", "critical")
