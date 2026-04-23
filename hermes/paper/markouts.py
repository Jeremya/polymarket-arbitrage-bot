from __future__ import annotations

from decimal import Decimal

from hermes.models import Direction, PaperMarkout, PaperTrade


def calculate_markout(
    trade: PaperTrade,
    *,
    horizon_secs: int,
    mark_price: Decimal,
    observed_at: str,
) -> PaperMarkout:
    if trade.avg_entry_price is None or trade.filled_notional == 0:
        gross_pnl = Decimal("0.00")
    else:
        shares = trade.filled_notional / trade.avg_entry_price
        price_delta = mark_price - trade.avg_entry_price
        if trade.direction == Direction.NO:
            price_delta = -price_delta
        gross_pnl = (shares * price_delta).quantize(Decimal("0.01"))

    net_pnl = (gross_pnl - trade.estimated_fee).quantize(Decimal("0.01"))
    return PaperMarkout(
        paper_trade_id=0,
        horizon_secs=horizon_secs,
        observed_at=observed_at,
        mark_price=mark_price,
        gross_pnl=gross_pnl,
        net_pnl=net_pnl,
    )
