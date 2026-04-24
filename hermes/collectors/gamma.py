# hermes/collectors/gamma.py
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

import httpx

from hermes.models import Market

log = logging.getLogger(__name__)


async def fetch_markets(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    page_size: int = 100,
) -> list[Market]:
    markets: list[Market] = []
    offset = 0
    while True:
        resp = await client.get(
            f"{base_url}/markets",
            params={"active": "true", "limit": page_size, "offset": offset},
        )
        resp.raise_for_status()
        batch: list[dict] = resp.json()
        if not batch:
            break
        for raw in batch:
            m = _parse_market(raw)
            if m is not None:
                markets.append(m)
        if len(batch) < page_size:
            break
        offset += page_size
    return markets


def _parse_market(raw: dict) -> Market | None:
    try:
        token_ids: list[str] = raw.get("clobTokenIds") or []
        if len(token_ids) < 2:
            return None
        return Market(
            condition_id=raw["conditionId"],
            slug=raw.get("slug", ""),
            question=raw.get("question", ""),
            enable_order_book=bool(raw.get("enableOrderBook", False)),
            yes_token_id=token_ids[0],
            no_token_id=token_ids[1],
            volume_24h=Decimal(str(raw.get("volume24hr") or "0")),
        )
    except (KeyError, InvalidOperation, IndexError) as exc:
        log.warning("skipping malformed market: %s", exc)
        return None
