from decimal import Decimal

from hermes.models import AlertEvent, Direction, OrderBookSnapshot


def test_order_book_snapshot_exposes_best_prices_and_depth():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.48"), Decimal("80")), (Decimal("0.47"), Decimal("40"))],
        asks=[(Decimal("0.50"), Decimal("70")), (Decimal("0.51"), Decimal("30"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    assert snapshot.best_bid == Decimal("0.48")
    assert snapshot.best_ask == Decimal("0.50")
    assert snapshot.top_bid_depth(2) == Decimal("120")
    assert snapshot.top_ask_depth(2) == Decimal("100")


def test_alert_event_has_stable_idempotency_key():
    event = AlertEvent(
        id=7,
        market_id="m1",
        token_id="yes1",
        direction=Direction.YES,
        tag="HERMES-DIAGNOSTIC",
        score=Decimal("82.5"),
        created_at="2026-04-23T12:00:00Z",
        evidence={"reason": "imbalance"},
    )

    assert event.paper_trade_key == (7, "yes1", "yes")
