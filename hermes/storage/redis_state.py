from __future__ import annotations

import json

from redis.asyncio import Redis


class RedisState:
    _UNIVERSE_KEY = "hermes:universe"

    def __init__(self, redis: Redis) -> None:
        self._r = redis

    # --- Universe ---

    async def add_to_universe(
        self, market_id: str, yes_token_id: str, slug: str, question: str
    ) -> None:
        await self._r.hset(
            self._UNIVERSE_KEY,
            market_id,
            json.dumps({"yes_token_id": yes_token_id, "slug": slug, "question": question}),
        )

    async def get_universe(self) -> dict[str, dict]:
        """Returns {market_id: {yes_token_id, slug, question}}"""
        raw: dict[bytes, bytes] = await self._r.hgetall(self._UNIVERSE_KEY)
        return {k.decode(): json.loads(v) for k, v in raw.items()}

    async def clear_universe(self) -> None:
        await self._r.delete(self._UNIVERSE_KEY)

    # --- Layer signals ---

    def _layer_key(self, market_id: str, layer: str) -> str:
        return f"hermes:layer:{market_id}:{layer}"

    async def store_layer_signal(
        self, market_id: str, layer: str, signal_json: str, *, ttl_secs: int
    ) -> None:
        await self._r.set(self._layer_key(market_id, layer), signal_json, ex=ttl_secs)

    async def get_layer_signal(self, market_id: str, layer: str) -> str | None:
        raw = await self._r.get(self._layer_key(market_id, layer))
        return raw.decode() if raw is not None else None

    # --- Cooldowns ---

    def _cooldown_key(self, market_id: str, severity: str) -> str:
        return f"hermes:cooldown:{market_id}:{severity}"

    async def set_cooldown(self, market_id: str, severity: str, *, ttl_secs: int) -> None:
        await self._r.set(self._cooldown_key(market_id, severity), "1", ex=ttl_secs)

    async def is_in_cooldown(self, market_id: str, severity: str) -> bool:
        return bool(await self._r.exists(self._cooldown_key(market_id, severity)))
