from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from pathlib import Path

from hermes.models import PaperMarkout, PaperTrade


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS paper_trades (
                    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                    alert_id            INTEGER NOT NULL,
                    market_id           TEXT NOT NULL,
                    token_id            TEXT NOT NULL,
                    direction           TEXT NOT NULL,
                    requested_notional  TEXT NOT NULL,
                    filled_notional     TEXT NOT NULL,
                    avg_entry_price     TEXT,
                    estimated_fee       TEXT NOT NULL,
                    estimated_slippage  TEXT NOT NULL,
                    status              TEXT NOT NULL,
                    status_reason       TEXT,
                    opened_at           TEXT NOT NULL,
                    closed_at           TEXT,
                    avg_exit_price      TEXT,
                    gross_pnl           TEXT,
                    net_pnl             TEXT,
                    evidence_json       TEXT NOT NULL,
                    UNIQUE(alert_id, token_id, direction)
                );

                CREATE TABLE IF NOT EXISTS paper_markouts (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    paper_trade_id INTEGER NOT NULL,
                    horizon_secs   INTEGER NOT NULL,
                    observed_at    TEXT NOT NULL,
                    mark_price     TEXT NOT NULL,
                    gross_pnl      TEXT NOT NULL,
                    net_pnl        TEXT NOT NULL,
                    FOREIGN KEY(paper_trade_id) REFERENCES paper_trades(id),
                    UNIQUE(paper_trade_id, horizon_secs)
                );

                CREATE TABLE IF NOT EXISTS layer_signals (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    market_id     TEXT NOT NULL,
                    token_id      TEXT NOT NULL,
                    layer         TEXT NOT NULL,
                    direction     TEXT NOT NULL,
                    strength      TEXT NOT NULL,
                    observed_at   TEXT NOT NULL,
                    evidence_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_candidates (
                    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                    market_id          TEXT NOT NULL,
                    direction          TEXT NOT NULL,
                    score              TEXT NOT NULL,
                    aligned_layers     TEXT NOT NULL,
                    tag                TEXT NOT NULL,
                    vetoed             INTEGER NOT NULL,
                    suppression_reason TEXT,
                    created_at         TEXT NOT NULL,
                    evidence_json      TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    market_id     TEXT NOT NULL,
                    severity      TEXT NOT NULL,
                    direction     TEXT NOT NULL,
                    score         TEXT NOT NULL,
                    sent_at       TEXT NOT NULL,
                    telegram_msg  TEXT NOT NULL,
                    evidence_json TEXT NOT NULL
                );
                """
            )

    def upsert_paper_trade(self, trade: PaperTrade) -> int:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO paper_trades (
                    alert_id, market_id, token_id, direction, requested_notional,
                    filled_notional, avg_entry_price, estimated_fee, estimated_slippage,
                    status, status_reason, opened_at, closed_at, avg_exit_price,
                    gross_pnl, net_pnl, evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(alert_id, token_id, direction) DO UPDATE SET
                    requested_notional=excluded.requested_notional,
                    filled_notional=excluded.filled_notional,
                    avg_entry_price=excluded.avg_entry_price,
                    estimated_fee=excluded.estimated_fee,
                    estimated_slippage=excluded.estimated_slippage,
                    status=excluded.status,
                    status_reason=excluded.status_reason,
                    closed_at=excluded.closed_at,
                    avg_exit_price=excluded.avg_exit_price,
                    gross_pnl=excluded.gross_pnl,
                    net_pnl=excluded.net_pnl,
                    evidence_json=excluded.evidence_json
                """,
                (
                    trade.alert_id,
                    trade.market_id,
                    trade.token_id,
                    trade.direction.value,
                    _decimal_to_text(trade.requested_notional),
                    _decimal_to_text(trade.filled_notional),
                    _optional_decimal_to_text(trade.avg_entry_price),
                    _decimal_to_text(trade.estimated_fee),
                    _decimal_to_text(trade.estimated_slippage),
                    trade.status.value,
                    trade.status_reason,
                    trade.opened_at,
                    trade.closed_at,
                    _optional_decimal_to_text(trade.avg_exit_price),
                    _optional_decimal_to_text(trade.gross_pnl),
                    _optional_decimal_to_text(trade.net_pnl),
                    json.dumps(trade.evidence, sort_keys=True),
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM paper_trades
                WHERE alert_id = ? AND token_id = ? AND direction = ?
                """,
                (trade.alert_id, trade.token_id, trade.direction.value),
            ).fetchone()
            if row is None:
                raise RuntimeError("paper trade upsert did not return an id")
            return int(row[0])

    def upsert_markout(self, markout: PaperMarkout) -> int:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO paper_markouts (
                    paper_trade_id, horizon_secs, observed_at, mark_price, gross_pnl, net_pnl
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_trade_id, horizon_secs) DO UPDATE SET
                    observed_at=excluded.observed_at,
                    mark_price=excluded.mark_price,
                    gross_pnl=excluded.gross_pnl,
                    net_pnl=excluded.net_pnl
                """,
                (
                    markout.paper_trade_id,
                    markout.horizon_secs,
                    markout.observed_at,
                    _decimal_to_text(markout.mark_price),
                    _decimal_to_text(markout.gross_pnl),
                    _decimal_to_text(markout.net_pnl),
                ),
            )
            row = conn.execute(
                """
                SELECT id FROM paper_markouts
                WHERE paper_trade_id = ? AND horizon_secs = ?
                """,
                (markout.paper_trade_id, markout.horizon_secs),
            ).fetchone()
            if row is None:
                raise RuntimeError("paper markout upsert did not return an id")
            return int(row[0])

    def count(self, table: str) -> int:
        allowed = {"paper_trades", "paper_markouts", "layer_signals", "alert_candidates", "alerts"}
        if table not in allowed:
            raise ValueError(f"unsupported table: {table}")
        with self._connect() as conn:
            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            return int(row[0])

    def insert_layer_signal(self, signal: "LayerSignal") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO layer_signals
                    (market_id, token_id, layer, direction, strength, observed_at, evidence_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    signal.market_id,
                    signal.token_id,
                    signal.layer,
                    signal.direction.value,
                    str(signal.strength),
                    signal.observed_at,
                    json.dumps(signal.evidence, sort_keys=True),
                ),
            )
            return cur.lastrowid

    def insert_alert_candidate(self, candidate: "AlertCandidate") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO alert_candidates
                    (market_id, direction, score, aligned_layers, tag, vetoed,
                     suppression_reason, created_at, evidence_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate.market_id,
                    candidate.direction.value,
                    str(candidate.score),
                    json.dumps(candidate.aligned_layers),
                    candidate.tag,
                    int(candidate.vetoed),
                    candidate.suppression_reason,
                    candidate.created_at,
                    json.dumps(candidate.evidence, sort_keys=True),
                ),
            )
            return cur.lastrowid

    def insert_alert(self, alert: "SentAlert") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO alerts
                    (market_id, severity, direction, score, sent_at, telegram_msg, evidence_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.market_id,
                    alert.severity,
                    alert.direction.value,
                    str(alert.score),
                    alert.sent_at,
                    alert.telegram_msg,
                    json.dumps(alert.evidence, sort_keys=True),
                ),
            )
            return cur.lastrowid

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path)


def _decimal_to_text(value: Decimal) -> str:
    return str(value)


def _optional_decimal_to_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)
