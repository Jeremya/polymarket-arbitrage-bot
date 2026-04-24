# tests/test_gamma_collector.py
from decimal import Decimal

import httpx
import pytest
import respx

from hermes.collectors.gamma import fetch_markets


@respx.mock
async def test_fetch_markets_returns_parsed_markets():
    respx.get("https://gamma-api.polymarket.com/markets").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "conditionId": "0xabc",
                    "slug": "btc-up",
                    "question": "Will BTC be up?",
                    "enableOrderBook": True,
                    "clobTokenIds": ["tok_yes", "tok_no"],
                    "volume24hr": "5000.00",
                    "active": True,
                }
            ],
        )
    )

    async with httpx.AsyncClient() as client:
        markets = await fetch_markets(client, base_url="https://gamma-api.polymarket.com")

    assert len(markets) == 1
    assert markets[0].condition_id == "0xabc"
    assert markets[0].yes_token_id == "tok_yes"
    assert markets[0].volume_24h == Decimal("5000.00")


@respx.mock
async def test_fetch_markets_skips_malformed_entries():
    respx.get("https://gamma-api.polymarket.com/markets").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"conditionId": "0xabc", "clobTokenIds": ["only_one"]},  # missing second token
                {
                    "conditionId": "0xdef",
                    "slug": "eth-up",
                    "question": "ETH up?",
                    "enableOrderBook": True,
                    "clobTokenIds": ["yes2", "no2"],
                    "volume24hr": "1000",
                    "active": True,
                },
            ],
        )
    )

    async with httpx.AsyncClient() as client:
        markets = await fetch_markets(client, base_url="https://gamma-api.polymarket.com")

    assert len(markets) == 1
    assert markets[0].condition_id == "0xdef"


@respx.mock
async def test_fetch_markets_paginates_until_empty_page():
    respx.get("https://gamma-api.polymarket.com/markets", params={"active": "true", "limit": "2", "offset": "0"}).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"conditionId": "0x1", "slug": "a", "question": "A?", "enableOrderBook": True, "clobTokenIds": ["y1", "n1"], "volume24hr": "1", "active": True},
                {"conditionId": "0x2", "slug": "b", "question": "B?", "enableOrderBook": True, "clobTokenIds": ["y2", "n2"], "volume24hr": "2", "active": True},
            ],
        )
    )
    respx.get("https://gamma-api.polymarket.com/markets", params={"active": "true", "limit": "2", "offset": "2"}).mock(
        return_value=httpx.Response(200, json=[])
    )

    async with httpx.AsyncClient() as client:
        markets = await fetch_markets(client, base_url="https://gamma-api.polymarket.com", page_size=2)

    assert len(markets) == 2
