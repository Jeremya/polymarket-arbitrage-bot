from __future__ import annotations

from decimal import Decimal

from hermes.models import AlertEvent, OrderBookSnapshot, PaperStatus, PaperTrade


def create_paper_trade(
    alert: AlertEvent,
    book: OrderBookSnapshot,
    *,
    requested_notional: Decimal,
    max_depth_share: Decimal,
    slippage_bps: Decimal,
    fee_rate: Decimal,
) -> PaperTrade:
    best_ask = book.best_ask
    ask_depth = book.top_ask_depth(1)
    if best_ask is None or ask_depth <= 0:
        return PaperTrade(
            alert_id=alert.id,
            market_id=alert.market_id,
            token_id=alert.token_id,
            direction=alert.direction,
            requested_notional=requested_notional,
            filled_notional=Decimal("0"),
            avg_entry_price=None,
            estimated_fee=Decimal("0"),
            estimated_slippage=Decimal("0"),
            status=PaperStatus.NOT_ACTIONABLE_DEPTH,
            opened_at=alert.created_at,
            evidence={"reason": "no_visible_ask_depth"},
            status_reason="no_visible_ask_depth",
        )

    max_shares = ask_depth * max_depth_share
    max_notional = max_shares * best_ask
    filled_notional = min(requested_notional, max_notional).quantize(Decimal("0.01"))
    shares = filled_notional / best_ask
    slippage_multiplier = Decimal("1") + (slippage_bps / Decimal("10000"))
    avg_entry_price = (best_ask * slippage_multiplier).quantize(Decimal("0.00001"))
    estimated_slippage = (shares * (avg_entry_price - best_ask)).quantize(Decimal("0.000001"))
    estimated_fee = (shares * fee_rate * best_ask * (Decimal("1") - best_ask)).quantize(Decimal("0.000001"))

    return PaperTrade(
        alert_id=alert.id,
        market_id=alert.market_id,
        token_id=alert.token_id,
        direction=alert.direction,
        requested_notional=requested_notional,
        filled_notional=filled_notional,
        avg_entry_price=avg_entry_price,
        estimated_fee=estimated_fee,
        estimated_slippage=estimated_slippage,
        status=PaperStatus.OPEN,
        opened_at=alert.created_at,
        evidence={
            "best_ask": str(best_ask),
            "ask_depth": str(ask_depth),
            "max_depth_share": str(max_depth_share),
            "slippage_bps": str(slippage_bps),
            "fee_rate": str(fee_rate),
        },
    )
