from decimal import Decimal

from hermes.models import AlertEvent, Direction, OrderBookSnapshot, PaperStatus
from hermes.paper.fill_model import create_paper_trade


def test_create_paper_trade_caps_fill_by_depth_share():
    alert = AlertEvent(1, "m1", "yes1", Direction.YES, "HERMES-DIAGNOSTIC", Decimal("80"), "now", {})
    book = OrderBookSnapshot("m1", "yes1", [], [(Decimal("0.50"), Decimal("100"))], "now")

    trade = create_paper_trade(
        alert,
        book,
        requested_notional=Decimal("100"),
        max_depth_share=Decimal("0.25"),
        slippage_bps=Decimal("25"),
        fee_rate=Decimal("0.03"),
    )

    assert trade.status == PaperStatus.OPEN
    assert trade.filled_notional == Decimal("12.50")
    assert trade.avg_entry_price == Decimal("0.50125")
    assert trade.estimated_fee == Decimal("0.187500")


def test_create_paper_trade_marks_missing_depth_not_actionable():
    alert = AlertEvent(1, "m1", "yes1", Direction.YES, "HERMES-DIAGNOSTIC", Decimal("80"), "now", {})
    book = OrderBookSnapshot("m1", "yes1", [], [], "now")

    trade = create_paper_trade(
        alert,
        book,
        requested_notional=Decimal("100"),
        max_depth_share=Decimal("0.25"),
        slippage_bps=Decimal("25"),
        fee_rate=Decimal("0.03"),
    )

    assert trade.status == PaperStatus.NOT_ACTIONABLE_DEPTH
    assert trade.filled_notional == Decimal("0")
