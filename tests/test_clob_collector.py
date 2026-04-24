# tests/test_clob_collector.py
from decimal import Decimal

import httpx
import pytest
import respx

from hermes.collectors.clob import fetch_order_book


@respx.mock
async def test_fetch_order_book_parses_bids_and_asks():
    respx.get("https://clob.polymarket.com/book", params={"token_id": "tok_yes"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "market": "0xabc",
                "asset_id": "tok_yes",
                "bids": [{"price": "0.48", "size": "80"}, {"price": "0.47", "size": "40"}],
                "asks": [{"price": "0.50", "size": "70"}, {"price": "0.51", "size": "30"}],
            },
        )
    )

    async with httpx.AsyncClient() as client:
        book = await fetch_order_book(
            client,
            base_url="https://clob.polymarket.com",
            token_id="tok_yes",
            market_id="0xabc",
            observed_at="2026-04-23T12:00:00Z",
        )

    assert book is not None
    assert book.best_bid == Decimal("0.48")
    assert book.best_ask == Decimal("0.50")
    assert book.top_bid_depth(2) == Decimal("120")


@respx.mock
async def test_fetch_order_book_returns_none_on_http_error():
    respx.get("https://clob.polymarket.com/book", params={"token_id": "bad_tok"}).mock(
        return_value=httpx.Response(500)
    )

    async with httpx.AsyncClient() as client:
        book = await fetch_order_book(
            client,
            base_url="https://clob.polymarket.com",
            token_id="bad_tok",
            market_id="0xabc",
            observed_at="2026-04-23T12:00:00Z",
        )

    assert book is None


@respx.mock
async def test_fetch_order_book_skips_malformed_price_levels():
    respx.get("https://clob.polymarket.com/book", params={"token_id": "tok_yes"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "bids": [{"price": "not_a_number", "size": "10"}, {"price": "0.47", "size": "40"}],
                "asks": [{"price": "0.50", "size": "70"}],
            },
        )
    )

    async with httpx.AsyncClient() as client:
        book = await fetch_order_book(
            client,
            base_url="https://clob.polymarket.com",
            token_id="tok_yes",
            market_id="0xabc",
            observed_at="2026-04-23T12:00:00Z",
        )

    assert book is not None
    assert len(book.bids) == 1
    assert book.bids[0][0] == Decimal("0.47")
