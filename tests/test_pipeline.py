# tests/test_pipeline.py
import asyncio
import json
from decimal import Decimal

import fakeredis.aioredis
import httpx
import pytest
import respx

from hermes.collectors.pipeline import collect_and_score_market
from hermes.storage.redis_state import RedisState
from hermes.storage.sqlite_store import SQLiteStore


@respx.mock
async def test_collect_and_score_stores_signal_in_redis(tmp_path):
    respx.get("https://clob.polymarket.com/book", params={"token_id": "tok_yes"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "bids": [{"price": "0.49", "size": "200"}],
                "asks": [{"price": "0.50", "size": "50"}],
            },
        )
    )
    r = fakeredis.aioredis.FakeRedis()
    redis_state = RedisState(r)
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    semaphore = asyncio.Semaphore(10)

    async with httpx.AsyncClient() as client:
        signal = await collect_and_score_market(
            market_id="0xabc",
            yes_token_id="tok_yes",
            observed_at="2026-04-23T12:00:00Z",
            http=client,
            redis_state=redis_state,
            store=store,
            clob_api_url="https://clob.polymarket.com",
            min_depth=Decimal("100"),
            max_spread=Decimal("0.05"),
            alignment_window_secs=600,
            semaphore=semaphore,
        )

    assert signal is not None
    raw = await redis_state.get_layer_signal("0xabc", "orderbook")
    assert raw is not None
    data = json.loads(raw)
    assert data["direction"] == "yes"
    assert store.count("layer_signals") == 1


@respx.mock
async def test_collect_and_score_returns_none_on_clob_error(tmp_path):
    respx.get("https://clob.polymarket.com/book", params={"token_id": "bad_tok"}).mock(
        return_value=httpx.Response(500)
    )
    r = fakeredis.aioredis.FakeRedis()
    redis_state = RedisState(r)
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    semaphore = asyncio.Semaphore(10)

    async with httpx.AsyncClient() as client:
        signal = await collect_and_score_market(
            market_id="0xabc",
            yes_token_id="bad_tok",
            observed_at="2026-04-23T12:00:00Z",
            http=client,
            redis_state=redis_state,
            store=store,
            clob_api_url="https://clob.polymarket.com",
            min_depth=Decimal("100"),
            max_spread=Decimal("0.05"),
            alignment_window_secs=600,
            semaphore=semaphore,
        )

    assert signal is None
    assert store.count("layer_signals") == 0
