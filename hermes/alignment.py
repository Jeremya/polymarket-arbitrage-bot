# hermes/alignment.py
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

from hermes.models import AlertCandidate, Direction
from hermes.storage.redis_state import RedisState

log = logging.getLogger(__name__)


async def evaluate_market(
    market_id: str,
    slug: str,
    question: str,
    yes_token_id: str,
    redis_state: RedisState,
    *,
    min_partial_strength: Decimal,
    standard_alert_threshold: Decimal,
    critical_alert_threshold: Decimal,
    market_cooldown_secs: int,
    critical_cooldown_secs: int,
) -> AlertCandidate | None:
    raw = await redis_state.get_layer_signal(market_id, "orderbook")
    if raw is None:
        return None

    data: dict = json.loads(raw)
    direction = Direction(data["direction"])
    strength = Decimal(data["strength"])

    if direction == Direction.NONE or strength < min_partial_strength:
        return None

    score = (strength * Decimal("100")).quantize(Decimal("0.1"))
    severity = "critical" if score >= critical_alert_threshold else "standard"
    cooldown_secs = critical_cooldown_secs if severity == "critical" else market_cooldown_secs
    now = datetime.now(timezone.utc).isoformat()

    if await redis_state.is_in_cooldown(market_id, severity):
        return AlertCandidate(
            market_id=market_id,
            token_id=yes_token_id,
            slug=slug,
            question=question,
            direction=direction,
            score=score,
            aligned_layers=["orderbook"],
            tag="HERMES-PARTIAL",
            vetoed=True,
            suppression_reason="cooldown",
            created_at=now,
            evidence=data,
        )

    await redis_state.set_cooldown(market_id, severity, ttl_secs=cooldown_secs)

    return AlertCandidate(
        market_id=market_id,
        token_id=yes_token_id,
        slug=slug,
        question=question,
        direction=direction,
        score=score,
        aligned_layers=["orderbook"],
        tag="HERMES-PARTIAL",
        vetoed=False,
        suppression_reason=None,
        created_at=now,
        evidence=data,
    )
