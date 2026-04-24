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


from hermes.models import AlertCandidate, Market, SentAlert


def test_market_exposes_token_ids():
    m = Market(
        condition_id="0xabc",
        slug="btc-up",
        question="Will BTC be up?",
        enable_order_book=True,
        yes_token_id="tok_yes",
        no_token_id="tok_no",
        volume_24h=Decimal("5000"),
    )
    assert m.yes_token_id == "tok_yes"
    assert m.no_token_id == "tok_no"


def test_alert_candidate_is_actionable_when_not_vetoed():
    c = AlertCandidate(
        market_id="0xabc",
        token_id="tok_yes",
        slug="btc-up",
        question="Will BTC be up?",
        direction=Direction.YES,
        score=Decimal("82.0"),
        aligned_layers=["orderbook"],
        tag="HERMES-PARTIAL",
        vetoed=False,
        suppression_reason=None,
        created_at="2026-04-23T12:00:00Z",
        evidence={"imbalance": "0.82"},
    )
    assert not c.vetoed
    assert c.tag == "HERMES-PARTIAL"


def test_sent_alert_has_severity_field():
    a = SentAlert(
        market_id="0xabc",
        severity="standard",
        direction=Direction.YES,
        score=Decimal("82.0"),
        sent_at="2026-04-23T12:00:00Z",
        telegram_msg="[HERMES-PARTIAL][HIGH] btc-up",
        evidence={},
    )
    assert a.severity == "standard"
