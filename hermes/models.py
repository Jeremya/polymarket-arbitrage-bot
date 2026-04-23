from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any


class Direction(str, Enum):
    YES = "yes"
    NO = "no"
    NONE = "none"


@dataclass(frozen=True)
class OrderBookSnapshot:
    market_id: str
    token_id: str
    bids: list[tuple[Decimal, Decimal]]
    asks: list[tuple[Decimal, Decimal]]
    observed_at: str

    @property
    def best_bid(self) -> Decimal | None:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> Decimal | None:
        return self.asks[0][0] if self.asks else None

    def top_bid_depth(self, levels: int) -> Decimal:
        return sum((size for _, size in self.bids[:levels]), Decimal("0"))

    def top_ask_depth(self, levels: int) -> Decimal:
        return sum((size for _, size in self.asks[:levels]), Decimal("0"))


@dataclass(frozen=True)
class AlertEvent:
    id: int
    market_id: str
    token_id: str
    direction: Direction
    tag: str
    score: Decimal
    created_at: str
    evidence: dict[str, Any]

    @property
    def paper_trade_key(self) -> tuple[int, str, str]:
        return (self.id, self.token_id, self.direction.value)


@dataclass(frozen=True)
class LayerSignal:
    market_id: str
    token_id: str
    layer: str
    direction: Direction
    strength: Decimal
    observed_at: str
    evidence: dict[str, Any]
