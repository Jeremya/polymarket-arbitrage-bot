# hermes/publishers/telegram.py
from __future__ import annotations

import logging

from telegram import Bot
from telegram.error import TelegramError

from hermes.models import AlertCandidate

log = logging.getLogger(__name__)


def format_alert(candidate: AlertCandidate) -> str:
    severity = "CRITICAL" if float(candidate.score) >= 85 else "HIGH"
    ev = candidate.evidence
    lines = [
        f"[{candidate.tag}][{severity}] {candidate.slug}",
        f"Score: {candidate.score:.0f}",
        f"Layers: {', '.join(candidate.aligned_layers)} (1-of-1 mode)",
        f"Direction: {candidate.direction.value.upper()}",
        "Why:",
        f"  - imbalance={ev.get('imbalance', 'n/a')}, spread={ev.get('spread', 'n/a')}",
        f"  - bid_depth={ev.get('bid_depth', 'n/a')}, ask_depth={ev.get('ask_depth', 'n/a')}",
        f"Slug: {candidate.slug}",
        f"Time: {candidate.created_at}",
    ]
    return "\n".join(lines)


async def send_alert(
    bot: Bot,
    chat_id: str,
    msg: str,
    *,
    max_retries: int = 3,
) -> bool:
    for attempt in range(max_retries):
        try:
            await bot.send_message(chat_id=chat_id, text=msg)
            return True
        except TelegramError as exc:
            log.warning("telegram send failed (attempt %d/%d): %s", attempt + 1, max_retries, exc)
    return False
