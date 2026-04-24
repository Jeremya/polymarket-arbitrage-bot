# hermes/collectors/clob.py
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

import httpx

from hermes.models import OrderBookSnapshot

log = logging.getLogger(__name__)


async def fetch_order_book(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    token_id: str,
    market_id: str,
    observed_at: str,
) -> OrderBookSnapshot | None:
    try:
        resp = await client.get(f"{base_url}/book", params={"token_id": token_id})
        resp.raise_for_status()
        raw = resp.json()
        return OrderBookSnapshot(
            market_id=market_id,
            token_id=token_id,
            bids=_parse_levels(raw.get("bids", [])),
            asks=_parse_levels(raw.get("asks", [])),
            observed_at=observed_at,
        )
    except (httpx.HTTPStatusError, httpx.RequestError, KeyError) as exc:
        log.warning("clob fetch failed for token %s: %s", token_id, exc)
        return None


def _parse_levels(raw_levels: list[dict]) -> list[tuple[Decimal, Decimal]]:
    levels: list[tuple[Decimal, Decimal]] = []
    for level in raw_levels:
        try:
            price = Decimal(str(level["price"]))
            size = Decimal(str(level["size"]))
            levels.append((price, size))
        except (KeyError, InvalidOperation):
            continue
    return levels
