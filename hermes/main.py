# hermes/main.py
from __future__ import annotations

import asyncio
import logging
import signal
from datetime import datetime, timezone

import httpx
import redis.asyncio as aioredis
from telegram import Bot

from hermes.alignment import evaluate_market
from hermes.collectors.gamma import fetch_markets
from hermes.collectors.pipeline import collect_and_score_market
from hermes.config import load_settings
from hermes.models import SentAlert
from hermes.publishers.telegram import format_alert, send_alert
from hermes.storage.redis_state import RedisState
from hermes.storage.sqlite_store import SQLiteStore

log = logging.getLogger(__name__)


async def universe_loop(
    http: httpx.AsyncClient,
    redis_state: RedisState,
    settings,
    stop: asyncio.Event,
) -> None:
    while not stop.is_set():
        try:
            markets = await fetch_markets(http, base_url=settings.gamma_api_url)
            await redis_state.clear_universe()
            count = 0
            for m in markets:
                if m.enable_order_book:
                    await redis_state.add_to_universe(
                        m.condition_id, m.yes_token_id, m.slug, m.question
                    )
                    count += 1
            log.info("universe refreshed: %d eligible markets", count)
        except Exception as exc:
            log.error("universe refresh failed: %s", exc)
        await asyncio.sleep(300)


async def collection_loop(
    http: httpx.AsyncClient,
    redis_state: RedisState,
    store: SQLiteStore,
    settings,
    stop: asyncio.Event,
) -> None:
    semaphore = asyncio.Semaphore(settings.max_concurrent_clob_requests)
    while not stop.is_set():
        universe = await redis_state.get_universe()
        if not universe:
            log.debug("universe empty, waiting for refresh")
            await asyncio.sleep(10)
            continue
        now = datetime.now(timezone.utc).isoformat()

        async def _collect(market_id: str, meta: dict) -> None:
            await collect_and_score_market(
                market_id=market_id,
                yes_token_id=meta["yes_token_id"],
                observed_at=now,
                http=http,
                redis_state=redis_state,
                store=store,
                clob_api_url=settings.clob_api_url,
                min_depth=settings.min_visible_depth,
                max_spread=settings.max_spread_pct,
                alignment_window_secs=settings.alignment_window_secs,
                semaphore=semaphore,
            )

        await asyncio.gather(*[_collect(mid, meta) for mid, meta in universe.items()])
        log.info("collection cycle complete: %d markets", len(universe))
        await asyncio.sleep(settings.poll_interval_secs)


async def alignment_loop(
    redis_state: RedisState,
    store: SQLiteStore,
    bot: Bot,
    settings,
    stop: asyncio.Event,
) -> None:
    while not stop.is_set():
        universe = await redis_state.get_universe()
        for market_id, meta in universe.items():
            try:
                candidate = await evaluate_market(
                    market_id=market_id,
                    slug=meta["slug"],
                    question=meta["question"],
                    yes_token_id=meta["yes_token_id"],
                    redis_state=redis_state,
                    min_partial_strength=settings.min_partial_strength,
                    standard_alert_threshold=settings.standard_alert_threshold,
                    critical_alert_threshold=settings.critical_alert_threshold,
                    market_cooldown_secs=settings.market_cooldown_secs,
                    critical_cooldown_secs=settings.critical_cooldown_secs,
                )
                if candidate is None:
                    continue
                await asyncio.to_thread(store.insert_alert_candidate, candidate)
                if candidate.vetoed:
                    continue
                msg = format_alert(candidate)
                sent = await send_alert(bot, settings.telegram_chat_id, msg)
                if sent:
                    severity = (
                        "critical"
                        if candidate.score >= settings.critical_alert_threshold
                        else "standard"
                    )
                    alert = SentAlert(
                        market_id=market_id,
                        severity=severity,
                        direction=candidate.direction,
                        score=candidate.score,
                        sent_at=candidate.created_at,
                        telegram_msg=msg,
                        evidence=candidate.evidence,
                    )
                    await asyncio.to_thread(store.insert_alert, alert)
                    log.info("alert sent for %s (score=%s)", meta["slug"], candidate.score)
            except Exception as exc:
                log.error("alignment error for %s: %s", market_id, exc)
        await asyncio.sleep(settings.snapshot_interval_secs)


async def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    store = SQLiteStore(settings.sqlite_path)
    await asyncio.to_thread(store.initialize)

    r = aioredis.from_url(settings.redis_url, decode_responses=False)
    redis_state = RedisState(r)

    bot = Bot(token=settings.telegram_bot_token)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    log.info("Hermes M1 starting — [HERMES-PARTIAL] mode (order book only)")

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_secs) as http:
            await asyncio.gather(
                universe_loop(http, redis_state, settings, stop),
                collection_loop(http, redis_state, store, settings, stop),
                alignment_loop(redis_state, store, bot, settings, stop),
            )
    finally:
        await r.aclose()
        log.info("Hermes M1 stopped cleanly")


if __name__ == "__main__":
    asyncio.run(main())
