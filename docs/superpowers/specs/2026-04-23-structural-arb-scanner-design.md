# Structural Arbitrage Scanner — Design Spec

**Date:** 2026-04-23
**Status:** Approved
**Scope:** Phase 1 of the poly-arbitrage-bot — detect YES+NO structural mispricing across all active Polymarket markets. No execution. Log-only.

---

## Overview

A Rust async pipeline that polls the Polymarket APIs on a configurable interval, checks every active market for structural arbitrage (YES ask + NO ask < threshold), and records each opportunity to SQLite and stdout. The goal is to validate the data pipeline and build an empirical record of where and how often structural arb appears before any trading logic is added.

Detection is two-stage: a broad Gamma API sweep identifies candidate markets cheaply, then a CLOB API order book lookup confirms the actual ask prices for candidates. This avoids fetching the full order book for every market on every poll cycle.

---

## Architecture & Data Flow

```
                                        Stage 1: broad sweep          Stage 2: confirm ask prices
┌─────────────┐   Vec<Market>   ┌──────────────┐   Vec<Candidate>  ┌──────────────┐   Opportunity   ┌──────────────┐
│   Fetcher   │ ──────────────► │   Analyzer   │ ────────────────► │   Confirmer  │ ──────────────► │   Recorder   │
│  (async)    │ mpsc channel    │   (async)    │  mpsc channel     │   (async)    │  mpsc channel   │   (async)    │
│             │                 │              │                   │              │                 │              │
│ Gamma API   │                 │ price proxy  │                   │  CLOB book   │                 │ SQLite + log │
│ all markets │                 │ filter pass  │                   │  ask prices  │                 │              │
└─────────────┘                 └──────────────┘                   └──────────────┘                 └──────────────┘
       ▲
       │  Config loaded from config.toml at startup
```

Three APIs are used (all public read endpoints, no auth required for Phase 1):
- **Gamma API** (`gamma-api.polymarket.com`) — market metadata, price summary, `clobTokenIds`
- **CLOB API** (`clob.polymarket.com`) — live order books with actual bid/ask prices
- **Data API** (`data-api.polymarket.com`) — reserved for future phases (whale tracking, leaderboards)

**Fetcher** — Calls `GET /markets?active=true` on the Gamma API, pages through all results, and sends a `Vec<Market>` (including `clobTokenIds` for each token) to the Analyzer. Runs on a configurable interval (default 30s). HTTP errors trigger exponential backoff (5s initial, doubles each retry, capped at 5 minutes). A failed poll is logged and retried; the process never crashes.

**Analyzer** — Receives each market batch, iterates markets, and checks if the Gamma API's price proxy suggests structural arb (`yes_price + no_price < pre_threshold`, default `0.995`). Markets passing this loose filter are emitted as `Candidate` structs to the Confirmer. This stage is cheap — no extra HTTP calls, just arithmetic on already-fetched data. Malformed markets are logged and skipped.

**Confirmer** — Receives `Candidate` structs and fetches the actual CLOB order book for each via `GET /book?token_id={clob_token_id}` for both YES and NO tokens. Uses `asks[0].price` (the real ask price) to perform the definitive check: `yes_ask + no_ask < threshold` (default `0.99`). Only confirmed opportunities are forwarded to the Recorder. A CLOB fetch failure skips that candidate (logged as warn).

**Recorder** — Receives `Opportunity` structs, writes each to SQLite, and prints a structured line to stdout. Owns the only SQLite connection — no contention. A write failure is logged but not fatal; the process continues. If the DB file is inaccessible at startup, the process exits immediately with a clear error.

**Config** — Parsed from `config.toml` at startup using `serde` + `toml`. Missing required fields cause an immediate exit with a descriptive error.

---

## Data Structures

```rust
// Raw data from Polymarket Gamma API — one per active market
struct Market {
    condition_id: String,
    slug: String,
    question: String,
    active: bool,
    tokens: Vec<Token>,
}

struct Token {
    outcome: String,        // "Yes" or "No"
    price: f64,             // Gamma API midpoint price — used only for Stage 1 pre-filter
    clob_token_id: String,  // token ID for CLOB order book lookup
}

// Emitted by Analyzer — passed to Confirmer for CLOB verification
struct Candidate {
    market_id: String,
    slug: String,
    question: String,
    yes_clob_token_id: String,
    no_clob_token_id: String,
    gamma_yes_price: f64,   // recorded for comparison vs confirmed ask
    gamma_no_price: f64,
}

// Raw CLOB order book for a single token
struct OrderBook {
    bids: Vec<PriceLevel>,
    asks: Vec<PriceLevel>,
}

struct PriceLevel {
    price: f64,
    size: f64,
}

// Emitted by Confirmer after CLOB ask prices confirm the arb
struct Opportunity {
    market_id: String,
    slug: String,
    question: String,
    yes_ask: f64,          // actual CLOB ask price for YES
    no_ask: f64,           // actual CLOB ask price for NO
    spread: f64,           // 1.0 - (yes_ask + no_ask), positive = profit potential
    detected_at: DateTime<Utc>,
}
```

---

## SQLite Schema

```sql
CREATE TABLE opportunities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id    TEXT NOT NULL,
    slug         TEXT NOT NULL,
    question     TEXT NOT NULL,
    yes_ask      REAL NOT NULL,   -- confirmed CLOB ask price
    no_ask       REAL NOT NULL,   -- confirmed CLOB ask price
    spread       REAL NOT NULL,
    detected_at  TEXT NOT NULL    -- ISO 8601
);

CREATE INDEX idx_detected_at ON opportunities(detected_at);
CREATE INDEX idx_market_id   ON opportunities(market_id);
```

Append-only. No updates or deletes. Useful analysis queries:

```sql
-- Most frequently mispriced markets
SELECT slug, AVG(spread), COUNT(*) FROM opportunities GROUP BY slug ORDER BY COUNT(*) DESC;

-- Widest spreads seen
SELECT slug, yes_ask, no_ask, spread, detected_at FROM opportunities ORDER BY spread DESC LIMIT 20;
```

---

## Project Structure

```
poly-arbitrage-bot/
├── Cargo.toml
├── config.toml
├── src/
│   ├── main.rs        # spawns 4 tasks, wires channels, handles shutdown
│   ├── config.rs      # Config struct, loads config.toml
│   ├── fetcher.rs     # Fetcher task: Gamma API sweep, emits Vec<Market>
│   ├── analyzer.rs    # Analyzer task: pre-filter pass, emits Vec<Candidate>
│   ├── confirmer.rs   # Confirmer task: CLOB book lookup, emits Opportunity
│   ├── recorder.rs    # Recorder task: SQLite writes + stdout
│   └── types.rs       # Market, Token, Candidate, OrderBook, Opportunity structs
└── docs/
    └── superpowers/specs/
        └── 2026-04-23-structural-arb-scanner-design.md
```

---

## Dependencies

```toml
[dependencies]
tokio             = { version = "1", features = ["full"] }
reqwest           = { version = "0.12", features = ["json"] }
serde             = { version = "1", features = ["derive"] }
serde_json        = "1"
toml              = "0.8"
rusqlite          = { version = "0.31", features = ["bundled"] }
chrono            = { version = "0.4", features = ["serde"] }
anyhow            = "1"
tracing           = "0.1"
tracing-subscriber = "0.3"

[dev-dependencies]
wiremock          = "0.6"
```

`rusqlite` with `bundled` compiles SQLite in — no system dependency. `anyhow` for ergonomic error propagation. `tracing` for structured log output. `wiremock` for mocking HTTP in integration tests only.

---

## Config File (`config.toml`)

```toml
poll_interval_secs   = 30
pre_filter_threshold = 0.995  # Gamma API price proxy: loose pre-filter
arb_threshold        = 0.990  # CLOB ask price: definitive threshold
db_path              = "arb.db"
gamma_api_url        = "https://gamma-api.polymarket.com"
clob_api_url         = "https://clob.polymarket.com"
```

---

## Stdout Format

One line per confirmed opportunity (CLOB ask prices, not Gamma proxies):

```
2026-04-23T14:32:01Z [OPPORTUNITY] spread=+0.034 yes_ask=0.480 no_ask=0.490 slug=will-btc-hit-100k-june market_id=0xabc123
```

---

## Error Handling

| Failure | Behavior |
|---|---|
| HTTP error / timeout (Gamma) | Log warn, exponential backoff, retry next cycle |
| HTTP error / timeout (CLOB) | Log warn, skip that candidate, continue |
| Rate limited by either API | Same as HTTP error — backoff and retry |
| Malformed market JSON | Log warn, skip that market, continue batch |
| CLOB book empty (no asks) | Skip candidate — no price to confirm against |
| SQLite write failure | Log error, continue (not fatal) |
| SQLite inaccessible at startup | Exit immediately with error |
| Config file missing/invalid | Exit immediately with error |
| Ctrl+C | Drain channels, exit cleanly |

---

## Shutdown

`tokio::signal::ctrl_c` is awaited in `main.rs`. On signal, a cancellation token is broadcast to all three tasks. Each task drains its input channel and exits. `main.rs` joins all task handles before the process terminates.

---

## Testing

**Unit tests** (in-module, `#[cfg(test)]`):
- `analyzer.rs`: pre-filter with price pairs that pass (0.48+0.49=0.97 ✓), pairs that don't (0.50+0.51=1.01 ✗), edge cases (exactly at threshold, missing tokens, zero prices)
- `confirmer.rs`: CLOB confirmation with a mock `OrderBook` where asks confirm arb; a book with empty asks is skipped; ask prices that don't meet threshold are filtered out
- `config.rs`: valid `config.toml` parses correctly; missing required fields return an error

**Integration test**:
- Spin up the full four-task pipeline with a `wiremock` HTTP server serving both Gamma API responses (market list with `clobTokenIds`) and CLOB API responses (order books with known ask prices)
- Include markets that pass Stage 1 but fail Stage 2 confirmation (Gamma proxy looks like arb; CLOB asks are actually > threshold) — assert these are NOT recorded
- Include markets that pass both stages — assert correct `Opportunity` rows appear in an in-memory SQLite DB
- No live API calls in tests — both HTTP clients are injectable (trait objects)

---

## Reference Repositories (from @adiix_official Section 6)

These are the open-source projects identified as directly useful. Use them as API reference and architectural inspiration — not as dependencies (we are building in Rust).

| Repo | Relevance |
|---|---|
| [Polymarket/py-clob-client](https://github.com/Polymarket/py-clob-client) | Official Python SDK — primary reference for Gamma + CLOB API call shapes and auth patterns |
| [nytemodeonly/polyterm](https://github.com/NYTEMODEONLY/polyterm) | Terminal dashboard with built-in arbitrage scanning — study its architecture for inspiration |
| [al1enjesus/polymarket-whales](https://github.com/al1enjesus/polymarket-whales) | Whale tracker reference — useful for Phase 2+ |
| [Polymarket/poly-market-maker](https://github.com/Polymarket/poly-market-maker) | Official market-maker bot — useful for Phase 4+ |
| [harish-garg/Awesome-Polymarket-Tools](https://github.com/harish-garg/Awesome-Polymarket-Tools) | Curated index of all Polymarket tooling |
| [aarora4/Awesome-Prediction-Market-Tools](https://github.com/aarora4/Awesome-Prediction-Market-Tools) | Cross-platform tools index (Kalshi, Manifold) — useful for Phase 2 cross-platform arb |
| [Polymarket/agents](https://github.com/Polymarket/agents) | Official AI-agent framework — reference for future autonomous trading phases |
| [docs.polymarket.com](https://docs.polymarket.com) | Primary API documentation — source of truth for all endpoints and field names |

---

## Out of Scope (Phase 1)

- WebSocket streaming
- Cross-platform arbitrage (Kalshi)
- Latency arbitrage (Binance → Polymarket)
- Order execution of any kind
- Alerting or notifications
- Fee calculations
