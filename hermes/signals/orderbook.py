from __future__ import annotations

from decimal import Decimal

from hermes.models import Direction, LayerSignal, OrderBookSnapshot


def score_orderbook(
    snapshot: OrderBookSnapshot,
    *,
    min_depth: Decimal,
    max_spread: Decimal,
    depth_levels: int = 5,
) -> LayerSignal:
    best_bid = snapshot.best_bid
    best_ask = snapshot.best_ask
    if best_bid is None or best_ask is None:
        return _suppressed(snapshot, "empty_book")

    spread = best_ask - best_bid
    if spread > max_spread:
        return _suppressed(snapshot, "wide_spread", spread=spread)

    bid_depth = snapshot.top_bid_depth(depth_levels)
    ask_depth = snapshot.top_ask_depth(depth_levels)
    total_depth = bid_depth + ask_depth
    if total_depth < min_depth:
        return _suppressed(snapshot, "insufficient_depth", bid_depth=bid_depth, ask_depth=ask_depth)

    imbalance = (bid_depth - ask_depth) / total_depth
    direction = Direction.YES if imbalance > 0 else Direction.NO if imbalance < 0 else Direction.NONE
    strength = abs(imbalance).quantize(Decimal("0.01"))

    return LayerSignal(
        market_id=snapshot.market_id,
        token_id=snapshot.token_id,
        layer="orderbook",
        direction=direction,
        strength=strength,
        observed_at=snapshot.observed_at,
        evidence={
            "best_bid": str(best_bid),
            "best_ask": str(best_ask),
            "spread": str(spread),
            "bid_depth": str(bid_depth),
            "ask_depth": str(ask_depth),
            "imbalance": str(strength if imbalance >= 0 else -strength),
        },
    )


def _suppressed(snapshot: OrderBookSnapshot, reason: str, **extra: Decimal) -> LayerSignal:
    evidence = {"suppression_reason": reason}
    evidence.update({key: str(value) for key, value in extra.items()})
    return LayerSignal(
        market_id=snapshot.market_id,
        token_id=snapshot.token_id,
        layer="orderbook",
        direction=Direction.NONE,
        strength=Decimal("0"),
        observed_at=snapshot.observed_at,
        evidence=evidence,
    )
