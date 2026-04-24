# hermes/collectors/pipeline.py
from __future__ import annotations

import asyncio
import json
import logging
from decimal import Decimal

import httpx

from hermes.collectors.clob import fetch_order_book
from hermes.models import LayerSignal
from hermes.signals.orderbook import score_orderbook
from hermes.storage.redis_state import RedisState
from hermes.storage.sqlite_store import SQLiteStore

log = logging.getLogger(__name__)


async def collect_and_score_market(
    market_id: str,
    yes_token_id: str,
    observed_at: str,
    *,
    http: httpx.AsyncClient,
    redis_state: RedisState,
    store: SQLiteStore,
    clob_api_url: str,
    min_depth: Decimal,
    max_spread: Decimal,
    alignment_window_secs: int,
    semaphore: asyncio.Semaphore,
) -> LayerSignal | None:
    async with semaphore:
        book = await fetch_order_book(
            http,
            base_url=clob_api_url,
            token_id=yes_token_id,
            market_id=market_id,
            observed_at=observed_at,
        )
    if book is None:
        return None

    signal = score_orderbook(book, min_depth=min_depth, max_spread=max_spread)

    signal_data: dict = {
        "direction": signal.direction.value,
        "strength": str(signal.strength),
        "observed_at": signal.observed_at,
        **signal.evidence,
    }
    await redis_state.store_layer_signal(
        market_id,
        "orderbook",
        json.dumps(signal_data),
        ttl_secs=alignment_window_secs + 60,
    )
    await asyncio.to_thread(store.insert_layer_signal, signal)
    return signal
