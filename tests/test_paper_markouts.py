from decimal import Decimal

from hermes.models import Direction, PaperStatus, PaperTrade
from hermes.paper.markouts import calculate_markout


def test_calculate_markout_for_yes_trade():
    trade = PaperTrade(
        alert_id=1,
        market_id="m1",
        token_id="yes1",
        direction=Direction.YES,
        requested_notional=Decimal("100"),
        filled_notional=Decimal("50"),
        avg_entry_price=Decimal("0.50"),
        estimated_fee=Decimal("0.75"),
        estimated_slippage=Decimal("0.125"),
        status=PaperStatus.OPEN,
        opened_at="now",
        evidence={},
    )

    markout = calculate_markout(trade, horizon_secs=300, mark_price=Decimal("0.55"), observed_at="later")

    assert markout.gross_pnl == Decimal("5.00")
    assert markout.net_pnl == Decimal("4.25")
