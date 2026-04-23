from decimal import Decimal

from hermes.models import Direction, OrderBookSnapshot
from hermes.signals.orderbook import score_orderbook


def test_score_orderbook_emits_yes_signal_for_bid_imbalance():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.49"), Decimal("200"))],
        asks=[(Decimal("0.50"), Decimal("50"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    signal = score_orderbook(snapshot, min_depth=Decimal("100"), max_spread=Decimal("0.05"))

    assert signal.direction == Direction.YES
    assert signal.strength == Decimal("0.60")
    assert signal.evidence["imbalance"] == "0.60"


def test_score_orderbook_suppresses_weak_depth():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.49"), Decimal("20"))],
        asks=[(Decimal("0.50"), Decimal("20"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    signal = score_orderbook(snapshot, min_depth=Decimal("100"), max_spread=Decimal("0.05"))

    assert signal.direction == Direction.NONE
    assert signal.evidence["suppression_reason"] == "insufficient_depth"
