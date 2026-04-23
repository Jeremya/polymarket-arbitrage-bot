# Hermes Read-Only Alerting Engine - Design Spec

**Date:** 2026-04-23
**Status:** Approved design, pending revised spec review
**Scope:** Phase 1 of `poly-arbitrage-bot` - read-only Polymarket intelligence, Telegram alerting, and paper-trading evaluation. No order placement, no auto-trading, no PnL promises.

---

## Overview

Hermes is a read-only market intelligence system for Polymarket. It tracks a liquid market universe, snapshots multiple public-data layers, computes short-horizon diffs, and emits a Telegram alert only when at least `3 of 4` signal layers align inside a tight confirmation window. A downstream paper-trading evaluator consumes published alert and diagnostic events and estimates whether they were actionable after visible depth, slippage, fees, and exit rules.

The four layers are:

1. **Order book depth** - spread, top-of-book pressure, depth imbalance, liquidity pulls
2. **Smart-money wallets** - curated wallet behavior scored for conviction and pattern quality
3. **News-to-price lag** - relevant external events that have not fully repriced in market odds yet
4. **Market-wide positioning shift** - inferred from public trade flow, open interest, holder changes, and cross-market sympathy

Hermes is explicitly **not** a copy-trading bot. Wallets are one input layer, not the strategy.

Hermes is explicitly **not** a latency execution bot. Its purpose is to surface sparse, high-confidence setups for human review.

Hermes is explicitly **not** allowed to place real orders in Phase 1. Paper trading is measurement infrastructure, not execution infrastructure.

---

## Why This Replaces The Prior Scanner Spec

The earlier `structural-arb-scanner` design was useful as a market-wide mispricing monitor, but it was the wrong product for the stated Hermes thesis:

- It optimized for `YES + NO < 1` style structural arbitrage across all markets.
- It did not model wallet behavior, news lag, or inferred crowd shifts.
- It ignored several real mechanics that determine whether an apparent edge is actionable or even real: taker fees, depth, negative-risk structure, and signal disagreement.
- It relied on coarse polling, whereas Polymarket provides a public WebSocket market channel for live order book updates.

Hermes replaces that with a higher-precision, evidence-backed alerting design.

---

## Source Thesis And Reality Check

The triggering source article claims that a Hermes-style bot can earn recurring income by reading four signals faster than humans: order book depth, on-chain wallets, news-to-price lag, and position deltas. Hermes keeps the useful engineering thesis but rejects the marketing claims.

What Hermes accepts:

- multi-layer agreement is stronger than a single price or wallet signal
- wallet behavior is useful only when scored by pattern quality, not leaderboard rank
- short-horizon market reactions can be measured through snapshots and diffs
- alert evidence must be stored so thresholds can be replayed and tuned

What Hermes rejects:

- unsupported monthly-income claims
- blind copy trading from high-ranked wallets
- assuming headlines map cleanly to markets without deterministic aliases and source rules
- treating paper PnL as real PnL
- any real-money execution in Phase 1

The practical design goal is therefore not "build the tweet's bot." It is "build a conservative alert-and-measurement system that can prove whether the tweet's signal thesis survives contact with live data."

---

## Product Definition

Hermes answers two questions:

> "Is this market showing enough independent evidence, right now, to justify a high-confidence alert?"

> "If that alert had been traded conservatively, would it have been actionable after fees, slippage, and depth?"

It does **not** try to answer:

- "Should the bot place a trade?"
- "What fixed monthly income will this produce?"
- "Which top-wallet should we blindly copy?"

The outputs are a structured alert with evidence and a paper-trading record. Neither output is an execution action.

---

## Goals

- Detect rare, high-confidence setups using public Polymarket data plus a small curated news feed
- Infer crowd shifts beyond a tracked wallet list
- Surface wallet patterns, not wallet rankings
- Keep alert volume low enough that each alert can be manually reviewed
- Preserve enough evidence in storage to tune thresholds and audit misses later
- Paper trade every published alert and diagnostic event with conservative fill, fee, slippage, and exit assumptions
- Measure post-alert markouts so signal quality can be evaluated before any future execution discussion
- Run on a cheap VPS with simple Python services, Redis, SQLite, and Telegram

## Non-Goals

- No live trading or order placement
- No private-key handling or authenticated trading credentials
- No live portfolio management, Kelly sizing, or capital allocation
- No claim that simulated fills equal real fills
- No broad retail-facing dashboard
- No unsupported income claims
- No attempt to reconstruct the full hidden position of every participant

---

## External Constraints

- **Geographic restriction:** as of **April 23, 2026**, Polymarket's Help Center lists the **United States** as restricted for trading. Hermes Phase 1 is therefore positioned as a read-only intelligence tool, not an execution bot.
- **Public-data only:** all Phase 1 collectors must use public endpoints or public feeds. No wallet private keys, no API trading credentials.
- **Precision over coverage:** if a layer is stale, contradictory, or under-evidenced, Hermes should suppress the alert.
- **Paper trading only:** simulated trades must be clearly labeled as simulated and must use conservative assumptions. They are useful for ranking signals, not for advertising returns.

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
                                                           v
                                                  +------------------+
                                                  | Paper Trader     |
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

**Paper Trader**

- Consumes published alert and diagnostic events after publication
- Simulates conservative entries against visible CLOB depth at alert time
- Applies configured slippage and taker-fee assumptions
- Tracks markouts and exit-rule outcomes in SQLite
- Never signs, submits, cancels, or manages real orders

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

**CLOB WebSocket auth note:** The Polymarket CLOB WebSocket `market` channel (orderbook updates, price changes, trades) is public — no authentication required for subscriptions. The `user` channel requires L2 credentials. Phase 1 uses only the `market` channel. If the WebSocket connection is unavailable or drops, `clob_ws.py` falls back to polling `GET /book?token_id=` via REST automatically. The REST path is not a degraded mode — it is a fully supported fallback that should be tested independently.

### News Sources

Phase 1 uses a small curated set of free public feeds via pluggable adapters:

- RSS or Atom feeds from selected primary outlets
- exchange or macro event feeds where relevant
- optional curated watchlists of keywords, entities, and market aliases

The news layer is intentionally narrow. It is a lag detector, not a general-purpose news AI.

### Wallet Seed List

Hermes starts with a curated wallet list stored in versioned config, not in code.

**Bootstrap procedure** (run once before first deployment, rebuild weekly):

1. Pull top-200 wallets from `data-api.polymarket.com/leaderboards`
2. Filter to wallets with ≥ 50 resolved markets and ≥ 65% accuracy
3. Exclude wallets with negative realized PnL, large unresolved drawdowns, obvious wash/self-referral patterns, or most activity in illiquid markets
4. For each surviving wallet, manually review at least 10 recent trades: look for pattern quality (clear edge, not martingale noise)
5. Tag each wallet by specialty and confidence: category, typical holding period, average position size, drawdown profile, and whether it appears to be part of a cluster
6. Write survivors to `config/curated_wallets.yaml` with `address`, `win_rate`, `resolved_count`, `realized_pnl`, `max_drawdown`, `avg_position_size`, `tag`, and `confidence`
7. Rebuild weekly — leaderboard accuracy shifts, and wallets that survive one week may not survive the next

Wallets stay in the seed list only if they survive review. Raw leaderboard rank is insufficient. A wallet at #7 with 42% true win rate and $2.68M of unrealized losses (like the `rn1` example from the source article) should be explicitly excluded, not included.

Wallet signals should never fire solely because one tracked wallet traded. A valid wallet-layer signal requires either repeated adds from one high-confidence wallet whose behavior matches its historical specialty, or smaller aligned moves from multiple independent wallet clusters.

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
- explicit direction mapping from source event to market outcome
- observe-only mode until replay shows the layer improves alert precision

Evidence examples:

- source, headline hash, and timestamp
- mapped market(s)
- expected direction
- observed price lag or underreaction

Failure mode to avoid:

- noisy generic headlines with weak market linkage
- embeddings or keyword matches silently inventing a market relationship

### 4. Market-Wide Positioning Shift Layer

Purpose:

- infer broader crowd movement beyond tracked wallets using public market data

This layer is explicitly an inference, not omniscient positioning.

This layer must stay distinct from the wallet layer. Wallet signals describe curated actors; positioning signals describe aggregate market behavior across public trades, open interest, holders, and related markets.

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

### Partial-Layer Early Operation

Layers 3 (news) and 4 (positioning) are the hardest to implement and tune. During the initial build period — before all four layers are live — Hermes operates in a reduced mode:

- **Layer 1 only (order book):** diagnostic mode only. Events are tagged `[HERMES-DIAGNOSTIC]`, may be sent to a private Telegram channel, and must not be treated as high-confidence alerts.
- **Layers 1 + 2 only (order book + wallets):** gate requires `2-of-2` alignment, score threshold raised to `85+` to compensate for fewer inputs. Alerts are tagged `[HERMES-PARTIAL]` in Telegram so recipients know the full signal stack is not yet active.
- **Layers 1 + 2 + 3 or 1 + 2 + 4:** gate requires `3-of-3` on available layers, normal thresholds apply, alerts tagged `[HERMES-3L]`.
- **All four layers live:** normal `3-of-4` gate, normal thresholds, alerts tagged `[HERMES]`.

This means Hermes is measurable from day one without pretending the partial stack is equivalent to the full strategy.

### Cooldowns

Per-market cooldowns suppress repetitive noise:

- standard alert cooldown: `30 minutes`
- critical alert cooldown: `15 minutes` if score materially improves

---

## Paper Trading Evaluator

Paper trading is a downstream evaluator for published alert and diagnostic events. It is not a signal layer and it must not feed live paper PnL back into alert decisions during normal operation.

### Entry Model

When an alert or diagnostic event is published, the paper trader records a simulated entry:

- direction from the alert (`YES`/`NO` or bullish/bearish mapping)
- top-of-book ask for the target token at alert time
- visible depth available at or near the entry price
- configured notional size capped by available depth
- estimated taker fee if the market has fees enabled
- configured slippage buffer

If the visible depth cannot support the configured paper size, the simulated trade is either partially filled or marked `not_actionable_depth`.

### Exit Models

Each alert can be evaluated under multiple exit policies without changing the original signal:

- fixed horizon: mark and close at `+5m`, `+10m`, and `+30m`
- signal reversal: close when Hermes emits a strong opposite signal
- market quality failure: close when spread/depth makes the position no longer actionable
- resolution: settle simulated open positions when market resolution data is available

The first implementation should support fixed-horizon markouts and a simple `max_holding_secs` close. Signal-reversal and resolution exits can follow once the baseline evaluator is stable.

### Markouts

For every alert, record post-alert prices at:

- `+1m`
- `+3m`
- `+5m`
- `+10m`
- `+30m`

Markouts answer whether the alert moved in the expected direction before any specific exit rule is optimized.

### Metrics

Paper-trading reports should separate signal quality from execution assumptions:

- alert count by tag (`DIAGNOSTIC`, `PARTIAL`, `3L`, `HERMES`)
- actionable rate after depth and spread filters
- average markout by horizon
- win rate by horizon
- simulated gross PnL
- simulated net PnL after fees and slippage
- max drawdown of the simulated equity curve
- performance by market category, layer combination, and wallet/news involvement

Any report must label results as simulated. The goal is threshold calibration and strategy rejection/acceptance, not marketing.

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
- pending paper-trade markout timers

### SQLite

SQLite holds durable history:

- layer emissions
- alert candidates
- suppressed candidates and suppression reason
- sent alerts and diagnostic events
- paper trades, fills, markouts, and simulated exits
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

CREATE TABLE paper_trades (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id            INTEGER NOT NULL,
    market_id           TEXT NOT NULL,
    token_id            TEXT NOT NULL,
    direction           TEXT NOT NULL,
    requested_notional  REAL NOT NULL,
    filled_notional     REAL NOT NULL,
    avg_entry_price     REAL,
    estimated_fee       REAL NOT NULL,
    estimated_slippage  REAL NOT NULL,
    status              TEXT NOT NULL,
    status_reason       TEXT,
    opened_at           TEXT NOT NULL,
    closed_at           TEXT,
    avg_exit_price      REAL,
    gross_pnl           REAL,
    net_pnl             REAL,
    evidence_json       TEXT NOT NULL,
    FOREIGN KEY(alert_id) REFERENCES alerts(id),
    UNIQUE(alert_id, token_id, direction)
);

CREATE TABLE paper_markouts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_trade_id INTEGER NOT NULL,
    horizon_secs   INTEGER NOT NULL,
    observed_at    TEXT NOT NULL,
    mark_price     REAL NOT NULL,
    gross_pnl      REAL NOT NULL,
    net_pnl        REAL NOT NULL,
    FOREIGN KEY(paper_trade_id) REFERENCES paper_trades(id),
    UNIQUE(paper_trade_id, horizon_secs)
);
```

Paper-trading writes must use idempotent upsert semantics:

- Creating a paper trade uses `(alert_id, token_id, direction)` as the idempotency key. If publication or replay sees the same source event again, Hermes updates the existing row instead of inserting a second simulated entry.
- Recording a markout uses `(paper_trade_id, horizon_secs)` as the idempotency key. If a timer fires twice after Redis restoration, service restart, or retry, Hermes updates the existing horizon row instead of double-counting it.
- Reports must aggregate from these unique rows only; duplicate source events are operational retries, not additional trading opportunities.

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
# Timing
POLL_INTERVAL_SECS=60
SNAPSHOT_INTERVAL_SECS=180
ALIGNMENT_WINDOW_SECS=600

# Alert thresholds
STANDARD_ALERT_THRESHOLD=75
CRITICAL_ALERT_THRESHOLD=85
MARKET_COOLDOWN_SECS=1800
CRITICAL_COOLDOWN_SECS=900

# Market quality gate
MIN_RECENT_TRADES=20
MAX_SPREAD_PCT=0.08
MIN_VISIBLE_DEPTH=250

# Paper trading
PAPER_TRADING_ENABLED=true
PAPER_TRADE_NOTIONAL_USD=100
PAPER_MAX_DEPTH_SHARE=0.25        # never assume fills consume more than 25% of visible near-touch depth
PAPER_SLIPPAGE_BPS=25
PAPER_MAX_HOLDING_SECS=1800
PAPER_MARKOUT_SECS=60,180,300,600,1800

# Rate limits — prevents hitting Polymarket API limits under load
MAX_CONCURRENT_CLOB_REQUESTS=10   # parallel CLOB book fetches per cycle
MAX_CONCURRENT_DATA_REQUESTS=5    # parallel Data API calls per cycle
REQUEST_TIMEOUT_SECS=10           # per-request timeout for all HTTP calls
RETRY_BACKOFF_BASE_SECS=5         # exponential backoff base for failed requests

# Storage
REDIS_URL=redis://localhost:6379/0
SQLITE_PATH=hermes.db

# Notifications
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

# Config files
NEWS_SOURCES_PATH=config/news_feeds.yaml
CURATED_WALLETS_PATH=config/curated_wallets.yaml

LOG_LEVEL=INFO
```

`SNAPSHOT_INTERVAL_SECS=180` preserves the approved three-minute cadence.

`MAX_CONCURRENT_CLOB_REQUESTS` and `MAX_CONCURRENT_DATA_REQUESTS` are enforced via `asyncio.Semaphore` inside the respective collectors. Polymarket's documented rate limits apply per endpoint family — staying under 10 concurrent CLOB requests and 5 concurrent Data API requests is conservative and safe for a universe of hundreds of markets.

Paper-trading settings are intentionally conservative. If a signal only looks good under aggressive fill assumptions, it should fail calibration.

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
│   ├── publishers/
│   │   └── telegram.py
│   └── paper/
│       ├── evaluator.py
│       ├── fill_model.py
│       ├── exits.py
│       └── reports.py
└── tests/
    ├── test_alignment.py
    ├── test_orderbook_signal.py
    ├── test_wallet_signal.py
    ├── test_news_signal.py
    ├── test_positioning_signal.py
    ├── test_paper_fill_model.py
    ├── test_paper_markouts.py
    ├── test_cooldowns.py
    └── test_telegram_format.py
```

---

## Build Order

Hermes has four signal layers and several cross-cutting components. Building everything in parallel risks producing a system where nothing works end-to-end. The recommended order:

**Milestone 1 — Skeleton + Order Book layer**
- Universe manager (Gamma API market list, tier classification, quality gate)
- CLOB collector (WebSocket with REST fallback)
- Order book signal worker
- Alignment engine wired for `1-of-1` (order book only)
- Alert publisher (Telegram) + SQLite writer
- Redis hot state
- `[HERMES-DIAGNOSTIC]` events firing end-to-end

At the end of Milestone 1, Hermes is running live and emitting diagnostic order book events. This validates the entire pipeline: data in, event out, everything logged.

**Milestone 2 — Paper trading evaluator**
- Paper fill model using visible CLOB depth, fee estimates, and slippage
- Paper markouts at `+1m`, `+3m`, `+5m`, `+10m`, and `+30m`
- SQLite persistence for paper trades and markouts
- Basic reporting by market, tag, horizon, and signal layer combination

At the end of Milestone 2, Hermes can measure whether diagnostic and future alerts were directionally useful and realistically actionable.

**Milestone 3 — Wallet layer**
- Data API collector
- Wallet signal worker
- Wallet seed list bootstrapped and manually curated
- Alignment engine updated to `2-of-2` with raised threshold (`85+`)
- `[HERMES-PARTIAL]` alerts now require both layers

At the end of Milestone 3, the two most tractable layers are live and every alert has a paper-trading trail.

**Milestone 4 — Positioning layer**
- Trades/OI collector via Data API
- Positioning signal worker (taker flow, OI delta, holder concentration)
- Alignment engine updated to `3-of-3` gate or `2-of-3` → `[HERMES-3L]` tag
- Replay test harness wired up and first threshold tuning pass done

**Milestone 5 — News layer + full alignment**
- News collector (RSS/Atom feeds, pluggable adapters)
- Market alias mapping (`config/market_aliases.yaml`)
- News signal worker
- Full `3-of-4` alignment gate active
- `[HERMES]` alerts firing

Each milestone produces a working, deployed system. No milestone depends on the next to be useful, and no alert tier graduates without paper-trading evidence.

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
- if paper-trading fill data is missing, mark the simulated trade `not_evaluated` rather than guessing
- paper-trading creation and markout writes are idempotent; retry/replay paths must upsert by their unique keys rather than insert duplicate rows

---

## Testing

### Unit Tests

- order book scoring under spread/depth regimes
- wallet pattern scoring and penalties
- news freshness, dedupe, and mapping logic
- positioning inference under trade-flow and OI changes
- paper fill model under full fill, partial fill, no depth, fee-enabled, and high-slippage cases
- paper markout scheduling and net PnL calculation
- paper-trade and markout idempotency under duplicate event delivery
- cooldown and veto rules

### Integration Tests

- `3-of-4` alignment happy path
- contradiction veto path
- stale-layer suppression
- duplicate suppression
- fallback from WebSocket to REST
- alert publication creates a paper-trade evaluation record when enabled
- non-actionable depth suppresses simulated fill but preserves the alert record
- repeated alert publication or restored markout timers do not duplicate paper-trading rows

### Replay Tests

Recorded snapshots should be replayable through the alignment engine and paper-trading evaluator so thresholds can be tuned without live network dependency.

Replay is important because Hermes is a tuning-heavy system. Threshold changes should be evaluated against historical candidates and simulated markouts, not guessed.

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
- real-money PnL accounting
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
- every published alert and diagnostic event is paper-traded or explicitly marked non-actionable/not-evaluated
- paper reports separate gross signal movement from net simulated outcome after fees and slippage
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

- Source article: `https://x.com/adiix_official/status/2047218648293442010`
- `https://github.com/NYTEMODEONLY/polyterm`
- `https://github.com/ImMike/polymarket-arbitrage`
- `https://github.com/Polymarket/poly-market-maker`
- `https://github.com/Polymarket/py-clob-client`
- Dune fast-market analysis, April 14 2026: `https://dune.com/blog/polymarket-fast-markets`
