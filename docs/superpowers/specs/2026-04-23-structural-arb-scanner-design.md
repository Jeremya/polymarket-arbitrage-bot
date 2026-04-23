# Structural Arbitrage Scanner — Design Spec

**Date:** 2026-04-23
**Status:** Superseded
**Scope:** Phase 1 of the poly-arbitrage-bot — detect YES+NO structural mispricing across all active Polymarket markets. No execution. Log-only.

> Superseded on 2026-04-23 by [2026-04-23-hermes-alerting-design.md](./2026-04-23-hermes-alerting-design.md), which replaces this broad structural-arb scanner with the approved Hermes read-only four-layer alerting design.

---

## Overview

A Python 3.10+ asyncio pipeline that polls the Polymarket APIs on a configurable interval, checks every active market for structural arbitrage (YES ask + NO ask < threshold), and records each confirmed opportunity to SQLite and stdout.

Core philosophy from the source article: **"Watch the changes, not the state."** Every poll cycle produces a snapshot per market; a diff against the previous snapshot drives the signal. The scanner logs a NEW opportunity when the spread first crosses the threshold, and a CLOSING event when it recovers — not a duplicate log entry on every cycle.

Detection is two-stage:
1. **Gamma API sweep** — broad pass using market price proxies to cheaply identify candidates
2. **CLOB API confirmation** — fetches the actual order book for candidate YES and NO tokens, uses real ask prices to confirm the arb

---

## Architecture & Data Flow

```
                           asyncio.Queue        asyncio.Queue       asyncio.Queue
┌──────────┐  Vec[Market]  ┌──────────┐  Candidate  ┌───────────┐  Opportunity  ┌──────────┐
│ Scanner  │ ────────────► │ Analyzer │ ──────────► │ Confirmer │ ────────────► │ Recorder │
│(coroutine│               │(coroutine│             │(coroutine)│               │(coroutine│
│          │               │          │             │           │               │          │
│ Gamma    │               │ price    │             │ CLOB book │               │ SQLite + │
│ API poll │               │ pre-filt │             │ ask prices│               │ stdout   │
└──────────┘               └──────────┘             └───────────┘               └──────────┘
     ▲
     │  APScheduler fires every poll_interval_secs
     │  Snapshot store: dict[market_id, MarketSnapshot] (in-memory, Redis optional)
```

Three public Polymarket APIs — no auth required for read endpoints:
- **Gamma API** (`gamma-api.polymarket.com`) — market metadata, price summary, `clobTokenIds`
- **CLOB API** (`clob.polymarket.com`) — live order books with real bid/ask prices and depth
- **Data API** (`data-api.polymarket.com`) — positions, leaderboards (reserved for Phase 2+)

All four tasks run inside a single `asyncio.gather()` call in `main.py`. They communicate through `asyncio.Queue` instances — the in-memory bus.

**Scanner** — Calls `GET /markets?active=true` on the Gamma API, pages through all results, puts a `list[Market]` into the Analyzer queue. Runs on APScheduler every `poll_interval_secs` (default 30). HTTP errors trigger exponential backoff (5s → 10s → 20s, capped at 5 min). A failed poll is logged and skipped; the process keeps running.

**Analyzer** — Reads each market batch, iterates markets, pre-filters using Gamma's price proxy: `yes_price + no_price < pre_filter_threshold` (default `0.995`). Passes candidates forward as `Candidate` objects. Cheap — no HTTP calls, pure arithmetic. Malformed markets are logged and skipped.

**Confirmer** — Reads `Candidate` objects and fetches CLOB order books for both YES and NO tokens concurrently using `asyncio.gather`. Uses `asks[0]["price"]` from each book as the real ask price. Checks `yes_ask + no_ask < arb_threshold` (default `0.990`). Compares against the snapshot store to determine event type: `NEW`, `PERSISTING`, or `CLOSING`. Only `NEW` and `CLOSING` events go to the Recorder — suppresses duplicate logging for persistent opportunities. A CLOB fetch failure skips that candidate (logged as warn).

**Recorder** — Reads `Opportunity` events, writes `NEW` events to SQLite, and prints all events (NEW + CLOSING) to stdout. Owns the sole `aiosqlite` connection. A write failure is logged but not fatal.

**Snapshot store** — An in-memory `dict[str, MarketSnapshot]` keyed by `market_id`, updated by the Confirmer after each CLOB check. Optionally backed by Redis for persistence across restarts.

---

## Data Structures

```python
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

# Raw data from Polymarket Gamma API
@dataclass
class Market:
    condition_id: str
    slug: str
    question: str
    active: bool
    clob_token_ids: list[str]   # [YES_token_id, NO_token_id]
    gamma_yes_price: float      # Gamma midpoint price — pre-filter proxy only
    gamma_no_price: float
    volume_24h: float           # from m["volume24hr"]

# Passed from Analyzer to Confirmer
@dataclass
class Candidate:
    market_id: str
    slug: str
    question: str
    yes_clob_token_id: str      # m["clobTokenIds"][0]
    no_clob_token_id: str       # m["clobTokenIds"][1]
    gamma_yes_price: float
    gamma_no_price: float

# Rich per-market snapshot stored after every CLOB confirmation
# Based on Section 5.2 MarketSnapshot pattern from the source article
@dataclass
class MarketSnapshot:
    market_id: str
    slug: str
    ts: float                   # time.time()
    yes_ask: float              # CLOB asks[0]["price"] for YES token
    no_ask: float               # CLOB asks[0]["price"] for NO token
    yes_bid: float              # CLOB bids[0]["price"] for YES token
    bid_size: float             # sum of top-5 bid levels (YES token)
    ask_size: float             # sum of top-5 ask levels (YES token)
    imbalance: float            # (bid_size - ask_size) / (bid_size + ask_size)
    spread: float               # yes_ask - yes_bid (bid-ask spread)
    arb_spread: float           # 1.0 - (yes_ask + no_ask); positive = profit potential
    volume_24h: float

class EventType(Enum):
    NEW = "NEW"           # arb_spread just crossed below threshold (opportunity opened)
    PERSISTING = "PERSISTING"  # still below threshold (suppressed — not logged)
    CLOSING = "CLOSING"   # arb_spread crossed back above threshold (opportunity closed)

# Emitted by Confirmer for NEW and CLOSING events only
@dataclass
class Opportunity:
    event: EventType
    market_id: str
    slug: str
    question: str
    yes_ask: float
    no_ask: float
    arb_spread: float           # 1.0 - (yes_ask + no_ask)
    imbalance: float            # order book imbalance at detection time
    bid_size: float
    ask_size: float
    volume_24h: float
    detected_at: datetime
```

---

## SQLite Schema

```sql
CREATE TABLE opportunities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id    TEXT NOT NULL,
    slug         TEXT NOT NULL,
    question     TEXT NOT NULL,
    yes_ask      REAL NOT NULL,
    no_ask       REAL NOT NULL,
    arb_spread   REAL NOT NULL,
    imbalance    REAL NOT NULL,
    bid_size     REAL NOT NULL,
    ask_size     REAL NOT NULL,
    volume_24h   REAL NOT NULL,
    detected_at  TEXT NOT NULL    -- ISO 8601
);

CREATE INDEX idx_detected_at ON opportunities(detected_at);
CREATE INDEX idx_market_id   ON opportunities(market_id);
```

Only `NEW` events are written to SQLite (one row per opportunity opening). `CLOSING` events are printed to stdout only — they mark when the window ended but aren't stored as separate rows.

Useful analysis queries:

```sql
-- Most frequently mispriced markets
SELECT slug, AVG(arb_spread), COUNT(*) FROM opportunities
GROUP BY slug ORDER BY COUNT(*) DESC;

-- Widest spreads seen
SELECT slug, yes_ask, no_ask, arb_spread, detected_at FROM opportunities
ORDER BY arb_spread DESC LIMIT 20;

-- Markets with consistently high imbalance at arb time
SELECT slug, AVG(imbalance), COUNT(*) FROM opportunities
WHERE imbalance > 0.5 GROUP BY slug ORDER BY COUNT(*) DESC;
```

---

## Project Structure

```
poly-arbitrage-bot/
├── .env                        # config and secrets (never commit)
├── .env.example                # template committed to git
├── requirements.txt
├── requirements-dev.txt        # pytest, respx, pytest-asyncio
├── scanner/
│   ├── __init__.py
│   ├── main.py                 # asyncio.gather of all 4 tasks + shutdown
│   ├── config.py               # loads .env with python-dotenv
│   ├── scanner.py              # Scanner coroutine: Gamma API sweep
│   ├── analyzer.py             # Analyzer coroutine: pre-filter pass
│   ├── confirmer.py            # Confirmer coroutine: CLOB book lookup + snapshot diff
│   ├── recorder.py             # Recorder coroutine: aiosqlite writes + stdout
│   ├── snapshot_store.py       # In-memory dict; Redis backend if configured
│   └── types.py                # Market, Candidate, MarketSnapshot, Opportunity dataclasses
└── tests/
    ├── test_analyzer.py
    ├── test_confirmer.py
    └── test_integration.py
```

---

## Dependencies

```
# requirements.txt
httpx==0.27.*           # async HTTP client — used for all Gamma and CLOB calls
py-clob-client==0.18.*  # official Polymarket SDK (API reference; used for CLOB auth in Phase 3+)
python-dotenv==1.0.*    # .env loading
APScheduler==3.10.*     # poll interval scheduling
aiosqlite==0.20.*       # async SQLite writes
redis==5.0.*            # optional snapshot persistence (Redis client)
pandas==2.2.*           # analysis queries on the SQLite DB

# requirements-dev.txt
pytest==8.*
pytest-asyncio==0.23.*
respx==0.21.*           # httpx mock for unit and integration tests
```

`py-clob-client` is included as a reference for CLOB auth patterns needed in Phase 3 (trading). For Phase 1 all calls are unauthenticated read endpoints hit directly via `httpx`.

---

## Config (`.env`)

```bash
# .env — do not commit
POLL_INTERVAL_SECS=30
PRE_FILTER_THRESHOLD=0.995   # Gamma price proxy: loose pre-filter
ARB_THRESHOLD=0.990          # CLOB ask price: definitive threshold
DB_PATH=arb.db
GAMMA_API_URL=https://gamma-api.polymarket.com
CLOB_API_URL=https://clob.polymarket.com
REDIS_URL=                   # leave blank to use in-memory snapshot store
LOG_LEVEL=INFO
```

---

## Snapshot / Diff Logic (Confirmer)

After fetching the CLOB book for a candidate, the Confirmer:

1. Computes `arb_spread = 1.0 - (yes_ask + no_ask)`
2. Looks up `prev = snapshot_store.get(market_id)`
3. Determines event type:
   - `prev is None or prev.arb_spread <= 0` AND `arb_spread > 0` → **NEW**
   - `prev.arb_spread > 0` AND `arb_spread > 0` → **PERSISTING** (suppress)
   - `prev.arb_spread > 0` AND `arb_spread <= 0` → **CLOSING**
4. Updates `snapshot_store[market_id]` with the new `MarketSnapshot`
5. Puts `Opportunity` into Recorder queue for NEW and CLOSING events only

This means if an opportunity persists across 10 poll cycles, it generates exactly one SQLite row and two stdout lines (NEW + CLOSING).

---

## Stdout Format

```
2026-04-23T14:32:01Z [NEW]     spread=+0.034 yes_ask=0.480 no_ask=0.490 imbal=+0.42 slug=will-btc-hit-100k-june
2026-04-23T14:33:01Z [PERSIST] spread=+0.029 yes_ask=0.482 no_ask=0.490 imbal=+0.38 slug=will-btc-hit-100k-june  ← debug level only
2026-04-23T14:34:01Z [CLOSING] spread=-0.002 yes_ask=0.503 no_ask=0.499 imbal=-0.11 slug=will-btc-hit-100k-june
```

PERSISTING lines are emitted at `DEBUG` log level (hidden by default, visible with `LOG_LEVEL=DEBUG`).

---

## Error Handling

| Failure | Behavior |
|---|---|
| HTTP error / timeout (Gamma) | Log warn, exponential backoff, skip cycle |
| HTTP error / timeout (CLOB) | Log warn, skip that candidate, continue |
| Rate limited by either API | Same as HTTP error — backoff |
| Malformed market JSON | Log warn, skip that market, continue batch |
| CLOB book empty (no asks) | Skip candidate — cannot confirm price |
| `aiosqlite` write failure | Log error, continue (not fatal) |
| DB file inaccessible at startup | Exit immediately with error |
| `.env` missing required key | Exit immediately with error |
| Redis unavailable | Fall back to in-memory snapshot store, log warn |
| Ctrl+C / SIGTERM | Cancel all tasks, flush queues, close DB, exit cleanly |

---

## Shutdown

`asyncio.run(main())` wraps everything. On `SIGINT` or `SIGTERM`:
1. A `asyncio.Event` is set (stop signal)
2. All four coroutines check the event at the top of each loop iteration and exit cleanly
3. `main()` awaits all tasks and closes the `aiosqlite` connection before returning

---

## Testing

**Unit tests:**

- `test_analyzer.py` — `analyze_batch()` with market lists: prices that pass pre-filter (0.48+0.49=0.97 ✓), prices that don't (0.50+0.51=1.01 ✗), missing `clobTokenIds`, zero prices
- `test_confirmer.py` — `confirm_candidate()` with mocked `httpx` responses (via `respx`):
  - CLOB asks confirm arb → emits NEW
  - CLOB asks above threshold → no event
  - Second cycle with same candidate still below threshold → PERSISTING (suppressed)
  - Third cycle recovers → CLOSING
  - Empty asks list → skipped

**Integration test (`test_integration.py`):**

- Spin up all 4 coroutines with `respx` mocking both Gamma API and CLOB API endpoints
- Markets include:
  - One that passes Stage 1 but fails Stage 2 (Gamma proxy looks like arb; CLOB asks are not) — assert NOT in DB
  - One that passes both stages — assert one row written to in-memory SQLite
  - That same market persisting over two cycles — assert still only one row
  - That market recovering — assert CLOSING printed, no extra DB row
- No live network calls in any test

---

## Deployment (Section 7 of source article)

For 24/7 operation:

1. **VPS** — DigitalOcean, Hetzner, or Linode. Hermes uses `<100MB RAM`. The `$6/month` tier is sufficient.
2. **Redis** — `apt install redis` for snapshot persistence across restarts. Without it, the bot uses in-memory state and loses snapshot history on restart (safe but means duplicate NEW events after restart).
3. **systemd unit** — `Restart=always` makes the bot survive crashes and reboots:

```ini
[Unit]
Description=Polymarket Structural Arb Scanner
After=network.target redis.service

[Service]
WorkingDirectory=/opt/poly-arbitrage-bot
ExecStart=/opt/poly-arbitrage-bot/.venv/bin/python -m scanner.main
Restart=always
EnvironmentFile=/opt/poly-arbitrage-bot/.env

[Install]
WantedBy=multi-user.target
```

4. **Run log-only for at least one week** before wiring up any execution logic. Let the snapshot store build up. Query the SQLite DB to understand which markets misprice most frequently and at what spread widths.

---

## Reference Repositories (from @adiix_official Section 6)

Study these as API reference and architectural inspiration — not as dependencies.

| Repo | Relevance |
|---|---|
| [Polymarket/py-clob-client](https://github.com/Polymarket/py-clob-client) | Official Python SDK — primary reference for Gamma + CLOB API call shapes and L2 auth patterns (Phase 3+) |
| [nytemodeonly/polyterm](https://github.com/NYTEMODEONLY/polyterm) | Terminal dashboard with built-in arbitrage scanning — study for architecture and field names |
| [al1enjesus/polymarket-whales](https://github.com/al1enjesus/polymarket-whales) | Whale tracker reference — useful for Phase 2+ |
| [Polymarket/poly-market-maker](https://github.com/Polymarket/poly-market-maker) | Official market-maker bot — useful for Phase 4+ |
| [harish-garg/Awesome-Polymarket-Tools](https://github.com/harish-garg/Awesome-Polymarket-Tools) | Curated index of all Polymarket tooling |
| [aarora4/Awesome-Prediction-Market-Tools](https://github.com/aarora4/Awesome-Prediction-Market-Tools) | Cross-platform tools (Kalshi, Manifold) — useful for Phase 2 cross-platform arb |
| [Polymarket/agents](https://github.com/Polymarket/agents) | Official AI-agent framework — reference for future autonomous trading phases |
| [docs.polymarket.com](https://docs.polymarket.com) | Primary API documentation — source of truth for all endpoints and field names |

---

## Out of Scope (Phase 1)

- WebSocket streaming (CLOB WebSocket feed — Phase 3+)
- Cross-platform arbitrage (Kalshi — Phase 2)
- Latency arbitrage (Binance → Polymarket — Phase 3)
- Whale tracking and position delta signals (Phase 2+)
- News-to-price lag detection (Phase 2+)
- Telegram / alerting of any kind
- Order execution or L2 API credentials
- Fee calculations (2% Polymarket fee + Polygon gas)
- 4-layer alignment scoring
