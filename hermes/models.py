from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any


class Direction(str, Enum):
    YES = "yes"
    NO = "no"
    NONE = "none"


class PaperStatus(str, Enum):
    OPEN = "open"
    NOT_ACTIONABLE_DEPTH = "not_actionable_depth"
    NOT_EVALUATED = "not_evaluated"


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


@dataclass(frozen=True)
class PaperTrade:
    alert_id: int
    market_id: str
    token_id: str
    direction: Direction
    requested_notional: Decimal
    filled_notional: Decimal
    avg_entry_price: Decimal | None
    estimated_fee: Decimal
    estimated_slippage: Decimal
    status: PaperStatus
    opened_at: str
    evidence: dict[str, Any]
    status_reason: str | None = None
    closed_at: str | None = None
    avg_exit_price: Decimal | None = None
    gross_pnl: Decimal | None = None
    net_pnl: Decimal | None = None


@dataclass(frozen=True)
class PaperMarkout:
    paper_trade_id: int
    horizon_secs: int
    observed_at: str
    mark_price: Decimal
    gross_pnl: Decimal
    net_pnl: Decimal


@dataclass(frozen=True)
class Market:
    condition_id: str       # used as market_id throughout the system
    slug: str
    question: str
    enable_order_book: bool
    yes_token_id: str       # clobTokenIds[0] from Gamma API
    no_token_id: str        # clobTokenIds[1] from Gamma API
    volume_24h: Decimal


@dataclass(frozen=True)
class AlertCandidate:
    market_id: str
    token_id: str
    slug: str
    question: str
    direction: Direction
    score: Decimal          # 0–100, normalized from layer strength
    aligned_layers: list[str]
    tag: str                # "HERMES-PARTIAL" in M1
    vetoed: bool
    suppression_reason: str | None
    created_at: str         # ISO 8601
    evidence: dict[str, Any]


@dataclass(frozen=True)
class SentAlert:
    market_id: str
    severity: str           # "standard" or "critical"
    direction: Direction
    score: Decimal
    sent_at: str            # ISO 8601
    telegram_msg: str
    evidence: dict[str, Any]
