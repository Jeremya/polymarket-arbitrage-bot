# Hermes Read-Only Alerting Engine - Design Spec

**Date:** 2026-04-23
**Status:** Approved
**Scope:** Phase 1 of `poly-arbitrage-bot` - read-only Polymarket intelligence and Telegram alerting. No order placement, no auto-trading, no PnL promises.

---

## Overview

Hermes is a read-only market intelligence system for Polymarket. It tracks a liquid market universe, snapshots multiple public-data layers, computes short-horizon diffs, and emits a Telegram alert only when at least `3 of 4` signal layers align inside a tight confirmation window.

The four layers are:

1. **Order book depth** - spread, top-of-book pressure, depth imbalance, liquidity pulls
2. **Smart-money wallets** - curated wallet behavior scored for conviction and pattern quality
3. **News-to-price lag** - relevant external events that have not fully repriced in market odds yet
4. **Market-wide positioning shift** - inferred from public trade flow, open interest, holder changes, and cross-market sympathy

Hermes is explicitly **not** a copy-trading bot. Wallets are one input layer, not the strategy.

Hermes is explicitly **not** a latency execution bot. Its purpose is to surface sparse, high-confidence setups for human review.

---

## Why This Replaces The Prior Scanner Spec

The earlier `structural-arb-scanner` design was useful as a market-wide mispricing monitor, but it was the wrong product for the stated Hermes thesis:

- It optimized for `YES + NO < 1` style structural arbitrage across all markets.
- It did not model wallet behavior, news lag, or inferred crowd shifts.
- It ignored several real mechanics that determine whether an apparent edge is actionable or even real: taker fees, depth, negative-risk structure, and signal disagreement.
- It relied on coarse polling, whereas Polymarket provides a public WebSocket market channel for live order book updates.

Hermes replaces that with a higher-precision, evidence-backed alerting design.

---

## Product Definition

Hermes answers one question:

> "Is this market showing enough independent evidence, right now, to justify a high-confidence alert?"

It does **not** try to answer:

- "Should the bot place a trade?"
- "What fixed monthly income will this produce?"
- "Which top-wallet should we blindly copy?"

The output is a structured alert with evidence, not an execution action.

---

## Goals

- Detect rare, high-confidence setups using public Polymarket data plus a small curated news feed
- Infer crowd shifts beyond a tracked wallet list
- Surface wallet patterns, not wallet rankings
- Keep alert volume low enough that each alert can be manually reviewed
- Preserve enough evidence in storage to tune thresholds and audit misses later
- Run on a cheap VPS with simple Python services, Redis, SQLite, and Telegram

## Non-Goals

- No live trading or order placement
- No paper execution in Phase 1
- No portfolio management, PnL accounting, or Kelly sizing
- No broad retail-facing dashboard
- No unsupported income claims
- No attempt to reconstruct the full hidden position of every participant

---

## External Constraints

- **Geographic restriction:** as of **April 23, 2026**, Polymarket's Help Center lists the **United States** as restricted for trading. Hermes Phase 1 is therefore positioned as a read-only intelligence tool, not an execution bot.
- **Public-data only:** all Phase 1 collectors must use public endpoints or public feeds. No wallet private keys, no API trading credentials.
- **Precision over coverage:** if a layer is stale, contradictory, or under-evidenced, Hermes should suppress the alert.

---

## Architecture

```
                         +------------------+
                         | Universe Manager |
                         +------------------+
                                   |
                                   v
     +-------------+    +-------------------+    +--------------------+
     | CLOB WS/REST| -> | Normalizers       | -> | Order Book Worker  |
     +-------------+    +-------------------+    +--------------------+
                                   |
     +-------------+               |              +--------------------+
     | Wallet/Data | ------------> +-----------> | Wallet Worker      |
     +-------------+                              +--------------------+
                                   |
     +-------------+               |              +--------------------+
     | News Feeds  | ------------> +-----------> | News Worker        |
     +-------------+                              +--------------------+
                                   |
     +-------------+               |              +--------------------+
     | Trades/OI   | ------------> +-----------> | Positioning Worker |
     +-------------+                              +--------------------+
                                                           |
                                                           v
                                                  +------------------+
                                                  | Alignment Engine |
                                                  +------------------+
                                                           |
                                                           v
                                                  +------------------+
                                                  | Alert Publisher  |
                                                  +------------------+
                                                           |
                                     +---------------------+--------------------+
                                     v                                          v
                              +--------------+                           +--------------+
                              | Redis (hot)  |                           | SQLite       |
                              +--------------+                           +--------------+
```

### Core Components

**Universe Manager**

- Maintains the market watchlist
- Prefers active, liquid, recently moving markets
- Includes markets linked to curated wallets, curated tags, and recent news hits
- Drops stale or illiquid markets from active monitoring

**Collectors**

- Pull public Polymarket market data
- Pull public wallet/trade activity
- Pull a small curated news feed
- Feed all raw events into normalizers

**Normalizers**

- Convert raw payloads into a consistent internal model keyed by `market_id`
- Attach timestamps, freshness windows, source metadata, and direction semantics

**Layer Workers**

- Independently compute the four signal layers
- Emit a normalized layer state with direction, strength, freshness, and evidence

**Alignment Engine**

- Maintains a rolling evidence window per market in Redis
- Requires `3 of 4` layers to align on direction inside a short confirmation window
- Applies contradiction vetoes, cooldowns, and duplicate suppression

**Alert Publisher**

- Sends Telegram alerts
- Writes all alerts and suppressed candidates to SQLite
- Makes alert decisions auditable after the fact

---

## Market Universe

Hermes should not watch every market equally. Sparse high-confidence alerting depends on strict universe selection.

### Universe Rules

Tier A markets:

- `enableOrderBook = true`
- sufficient liquidity for meaningful book analysis
- recent trade activity
- eligible categories and tags

Tier B markets:

- lower-liquidity or slower markets that became relevant because of:
  - curated wallet activity
  - news hit
  - sympathy movement from a related market

Tier C markets:

- excluded from active alerting, but can remain in cold storage for analysis

### Initial Focus

Phase 1 should prefer:

- active crypto, sports, politics, finance, and high-velocity general markets
- markets with meaningful order book depth
- markets touched by curated wallets
- markets that have a clean mapping to external news or related markets

### Explicit Exclusions

- markets with effectively empty books
- markets with stale data across multiple layers
- unresolved placeholder-like or ambiguous markets that cannot be reliably mapped

Negative-risk markets are not excluded, but they must be treated explicitly rather than as normal isolated binaries.

### Negative-Risk Handling

For markets flagged as negative risk:

- group related outcome markets by parent event when possible
- never score a single market in isolation if its odds clearly depend on sibling outcomes
- treat holder, open-interest, and sympathy movement features at both the `market` and `event basket` level
- suppress alerts if Hermes cannot reliably resolve the sibling set needed for interpretation

This avoids fake confidence from reading one leg of a mutually exclusive basket without event context.

### Market Quality Gate

Before any layer score is allowed to contribute to an alert, the market must pass a minimum quality gate:

- visible book depth above configured minimum
- spread below configured maximum
- recent trade activity above configured minimum
- no stale primary data source for the market

If the gate fails, Hermes records the candidate state but suppresses alerting.

---

## Data Sources

### Polymarket Public APIs

Hermes uses public Polymarket endpoints only:

- **Gamma API** - market discovery and metadata
- **CLOB API** - order books, prices, midpoints, spreads
- **Market WebSocket** - real-time order book and top-of-book events
- **Data API** - public trades, holder data, open interest, user activity where available

### News Sources

Phase 1 uses a small curated set of free public feeds via pluggable adapters:

- RSS or Atom feeds from selected primary outlets
- exchange or macro event feeds where relevant
- optional curated watchlists of keywords, entities, and market aliases

The news layer is intentionally narrow. It is a lag detector, not a general-purpose news AI.

### Wallet Seed List

Hermes starts with a curated wallet list stored in versioned config, not in code.

Seed candidates can come from:

- public Polymarket profiles and leaderboards
- public strategy threads and community references
- manual review of repeated market participation patterns

Wallets stay in the seed list only if they survive review. Raw leaderboard rank is insufficient.

---

## Canonical Timing Model

The user thesis calls for market snapshots every three minutes. Hermes keeps that rhythm, but improves the implementation:

- **Continuous inputs where available**
  - order book via WebSocket
  - trades and market data via short polling
- **Canonical snapshot cadence:** every `3 minutes`
  - each market gets a rolled-up state snapshot across all four layers
- **Alignment window:** default `5-10 minutes`
  - allows a staggered but still timely `3-of-4` agreement

This keeps the design simple while avoiding the false assumption that every useful signal arrives on the same cadence.

---

## Layer Model

Every layer worker emits the same core structure:

```python
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

class Direction(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NONE = "none"

@dataclass
class LayerSignal:
    market_id: str
    layer: str
    direction: Direction
    strength: float          # 0.0 - 1.0
    fresh_until: datetime
    observed_at: datetime
    evidence: dict[str, Any]
```

### 1. Order Book Depth Layer

Purpose:

- confirm immediate market microstructure pressure

Signals:

- top-of-book bid/ask shift
- spread compression or widening
- bid-vs-ask depth imbalance
- liquidity pull or depletion
- repeated one-sided pressure over a short interval

Evidence examples:

- best bid/ask before vs after
- top-5 depth imbalance
- number of sequential aggressive updates
- recent spread percentile vs lookback

Failure mode to avoid:

- firing on one noisy book twitch with no persistence

### 2. Smart-Money Wallet Layer

Purpose:

- detect conviction from selected high-quality wallets without devolving into naive copy-trading

Signals:

- repeated adds in the same direction
- scaling into price weakness or strength
- concentrated exposure relative to the wallet's normal pattern
- coordinated activity from a wallet cluster

Penalties:

- martingale-like averaging without edge
- random spray across many weak markets
- leaderboard rank unsupported by clean trade quality

Evidence examples:

- wallet count aligned
- net directional flow from curated wallets
- cluster agreement
- deviation from each wallet's historical behavior profile

### 3. News-To-Price Lag Layer

Purpose:

- detect when an external event appears relevant but the watched market has not fully repriced yet

Signals:

- fresh headline mapped to a market or market family
- strong source confidence
- price movement lagging related markets or baseline expectation
- no evidence that the market already fully repriced before signal expiry

Phase 1 approach:

- deterministic tagging and market alias mapping
- source allowlist
- source freshness and duplicate suppression

Evidence examples:

- source, headline hash, and timestamp
- mapped market(s)
- expected direction
- observed price lag or underreaction

Failure mode to avoid:

- noisy generic headlines with weak market linkage

### 4. Market-Wide Positioning Shift Layer

Purpose:

- infer broader crowd movement beyond tracked wallets using public market data

This layer is explicitly an inference, not omniscient positioning.

Inputs:

- recent public trade flow
- open interest delta
- holder concentration changes
- volume burst vs baseline
- sympathy moves in correlated markets

Signals:

- sudden taker-flow imbalance
- open-interest expansion or unwind
- top-holder concentration change
- correlated market movement confirming the same direction

Evidence examples:

- recent trade imbalance
- `oi_delta_zscore`
- holder concentration delta
- related market co-move score

Failure mode to avoid:

- claiming full market participant intent from incomplete public data

---

## Alignment And Scoring

Hermes uses a hard gate plus a weighted score.

### Hard Gate

An alert candidate is created only if:

- at least `3 of 4` layers agree on direction
- all agreeing layers are still fresh
- no strong contradiction veto is present

### Weighted Score

Weights:

- order book: `30`
- positioning: `30`
- wallets: `25`
- news: `15`

Score formula:

```text
score = sum(layer_weight * layer_strength for aligned layers)
```

Recommended thresholds:

- `75+` -> send normal alert
- `85+` -> send critical alert

### Contradiction Rules

An alert is vetoed if:

- a non-aligned layer emits a strong opposite-direction signal
- the order book is stale
- market quality drops below minimum thresholds
- the news layer is outdated by the time the third confirming layer arrives

### Cooldowns

Per-market cooldowns suppress repetitive noise:

- standard alert cooldown: `30 minutes`
- critical alert cooldown: `15 minutes` if score materially improves

---

## Hot State And Durable Storage

### Redis

Redis holds hot state:

- rolling layer windows per market
- current signal state per layer
- dedupe keys
- cooldown timers
- recent book snapshots
- universe membership

### SQLite

SQLite holds durable history:

- layer emissions
- alert candidates
- suppressed candidates and suppression reason
- sent alerts
- market snapshots used for replay and tuning

This separation matters. Hermes is an intelligence system, so "why no alert?" is as important as "why alert?"

---

## SQLite Schema

```sql
CREATE TABLE layer_signals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id     TEXT NOT NULL,
    layer         TEXT NOT NULL,
    direction     TEXT NOT NULL,
    strength      REAL NOT NULL,
    observed_at   TEXT NOT NULL,
    fresh_until   TEXT NOT NULL,
    evidence_json TEXT NOT NULL
);

CREATE TABLE alert_candidates (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id          TEXT NOT NULL,
    direction          TEXT NOT NULL,
    score              REAL NOT NULL,
    aligned_layers     TEXT NOT NULL,
    missing_layer      TEXT,
    vetoed             INTEGER NOT NULL,
    suppression_reason TEXT,
    created_at         TEXT NOT NULL,
    evidence_json      TEXT NOT NULL
);

CREATE TABLE alerts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id     TEXT NOT NULL,
    severity      TEXT NOT NULL,
    direction     TEXT NOT NULL,
    score         REAL NOT NULL,
    sent_at       TEXT NOT NULL,
    telegram_msg  TEXT NOT NULL,
    evidence_json TEXT NOT NULL
);
```

---

## Alert Output

Telegram alerts should be compact and evidence-first.

Example:

```text
[HERMES][HIGH] BTC 15m lower
Score: 81
Layers: orderbook, positioning, wallets
Missing: news
Why:
- ask pressure rising, spread compressed
- OI and taker flow shifted bearish in last 6m
- 2 curated wallets added in same direction
Time window: 14:21-14:27 UTC
Slug: btc-lower-next-15m-1732233600
```

Rules:

- lead with severity, market, and direction
- show aligned layers
- show missing or dissenting layer
- include short evidence bullets
- include timestamps
- never use chatty prose

---

## Configuration

```bash
POLL_INTERVAL_SECS=60
SNAPSHOT_INTERVAL_SECS=180
ALIGNMENT_WINDOW_SECS=600
STANDARD_ALERT_THRESHOLD=75
CRITICAL_ALERT_THRESHOLD=85
MARKET_COOLDOWN_SECS=1800
CRITICAL_COOLDOWN_SECS=900
MIN_RECENT_TRADES=20
MAX_SPREAD_PCT=0.08
MIN_VISIBLE_DEPTH=250
REDIS_URL=redis://localhost:6379/0
SQLITE_PATH=hermes.db
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
NEWS_SOURCES_PATH=config/news_feeds.yaml
CURATED_WALLETS_PATH=config/curated_wallets.yaml
LOG_LEVEL=INFO
```

`SNAPSHOT_INTERVAL_SECS=180` preserves the approved three-minute cadence.

---

## Project Structure

```
poly-arbitrage-bot/
├── .env
├── requirements.txt
├── requirements-dev.txt
├── config/
│   ├── curated_wallets.yaml
│   └── market_aliases.yaml
├── hermes/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── models.py
│   ├── universe.py
│   ├── alignment.py
│   ├── cooldowns.py
│   ├── collectors/
│   │   ├── gamma.py
│   │   ├── clob_ws.py
│   │   ├── data_api.py
│   │   ├── wallets.py
│   │   └── news.py
│   ├── signals/
│   │   ├── orderbook.py
│   │   ├── wallets.py
│   │   ├── news.py
│   │   └── positioning.py
│   ├── storage/
│   │   ├── redis_state.py
│   │   └── sqlite_store.py
│   └── publishers/
│       └── telegram.py
└── tests/
    ├── test_alignment.py
    ├── test_orderbook_signal.py
    ├── test_wallet_signal.py
    ├── test_news_signal.py
    ├── test_positioning_signal.py
    ├── test_cooldowns.py
    └── test_telegram_format.py
```

---

## Reliability Rules

Hermes should degrade to `no alert` by default.

### Suppress Alerts When

- order book feed is stale
- market quality is too low
- two or more layers are missing
- a contradiction veto fires
- the same alert already fired inside cooldown
- evidence is too weak to explain the signal after the fact

### Retry And Fallback

- prefer WebSocket for order book updates
- fall back to REST prices and books when WebSocket is unavailable
- if wallet or news collectors fail, keep Hermes running but reduce eligible alerts
- if Redis is unavailable at startup, fail fast
- if Telegram fails, persist the unsent alert and retry

---

## Testing

### Unit Tests

- order book scoring under spread/depth regimes
- wallet pattern scoring and penalties
- news freshness, dedupe, and mapping logic
- positioning inference under trade-flow and OI changes
- cooldown and veto rules

### Integration Tests

- `3-of-4` alignment happy path
- contradiction veto path
- stale-layer suppression
- duplicate suppression
- fallback from WebSocket to REST

### Replay Tests

Recorded snapshots should be replayable through the alignment engine so thresholds can be tuned without live network dependency.

Replay is important because Hermes is a tuning-heavy system. Threshold changes should be evaluated against historical candidates, not guessed.

---

## Deployment

Phase 1 target:

- one cheap Linux VPS
- `systemd` supervised service
- local Redis
- local SQLite

This is intentionally simple. Hermes is read-only and should remain operationally boring.

Example unit:

```ini
[Unit]
Description=Hermes Read-Only Alerting Engine
After=network.target redis.service

[Service]
WorkingDirectory=/opt/poly-arbitrage-bot
ExecStart=/opt/poly-arbitrage-bot/.venv/bin/python -m hermes.main
Restart=always
EnvironmentFile=/opt/poly-arbitrage-bot/.env

[Install]
WantedBy=multi-user.target
```

---

## Out Of Scope

- order creation, cancellation, or signing
- private wallet credentials
- automated execution on any exchange
- backtesting of realized PnL
- maker-rebate farming
- full-market participant identity reconstruction
- generalized LLM-driven price prediction

---

## Success Criteria

Phase 1 is successful if:

- Hermes runs continuously with public data only
- alerts are sparse and evidence-rich
- suppressed candidates are logged and explainable
- replay tests allow threshold tuning
- humans can review alerts and understand exactly why they fired

---

## References

Primary sources:

- Polymarket API overview: `https://docs.polymarket.com/api-reference/introduction`
- Polymarket orderbook docs: `https://docs.polymarket.com/trading/orderbook`
- Polymarket WebSocket overview: `https://docs.polymarket.com/market-data/websocket/overview`
- Polymarket fees: `https://docs.polymarket.com/trading/fees`
- Polymarket negative risk: `https://docs.polymarket.com/advanced/neg-risk`
- Polymarket rate limits: `https://docs.polymarket.com/api-reference/rate-limits`
- Polymarket markets/events: `https://docs.polymarket.com/concepts/markets-events`
- Polymarket geographic restrictions: `https://help.polymarket.com/en/articles/13364163-geographic-restrictions`

Reference implementations and ecosystem material:

- `https://github.com/NYTEMODEONLY/polyterm`
- `https://github.com/ImMike/polymarket-arbitrage`
- `https://github.com/Polymarket/poly-market-maker`
- Dune fast-market analysis, April 14 2026: `https://dune.com/blog/polymarket-fast-markets`
