# Structural Arbitrage Scanner — Design Spec

**Date:** 2026-04-23
**Status:** Approved
**Scope:** Phase 1 of the poly-arbitrage-bot — detect YES+NO structural mispricing across all active Polymarket markets. No execution. Log-only.

---

## Overview

A Rust async pipeline that polls the Polymarket Gamma REST API on a configurable interval, checks every active market for structural arbitrage (YES price + NO price < threshold), and records each opportunity to SQLite and stdout. The goal is to validate the data pipeline and build an empirical record of where and how often structural arb appears before any trading logic is added.

---

## Architecture & Data Flow

```
┌─────────────┐     market data      ┌──────────────┐    Opportunity    ┌──────────────┐
│   Fetcher   │ ──────────────────► │   Analyzer   │ ────────────────► │   Recorder   │
│  (async)    │  tokio::mpsc channel │   (async)    │  tokio::mpsc chan │   (async)    │
│             │                      │              │                   │              │
│ polls REST  │                      │ YES+NO < $1? │                   │ SQLite + log │
└─────────────┘                      └──────────────┘                   └──────────────┘
       ▲
       │  Config loaded from config.toml at startup
```

**Fetcher** — Calls `GET /markets?active=true` on the Polymarket Gamma API, pages through all results, and sends a `Vec<Market>` to the Analyzer via an unbounded `tokio::mpsc` channel. Runs on a configurable interval (default 30s). HTTP errors trigger exponential backoff (5s initial, doubles each retry, capped at 5 minutes). A failed poll is logged and retried; the process never crashes on a fetch error.

**Analyzer** — Receives each market batch, iterates markets, and checks `yes_price + no_price < threshold` (configurable, default `0.99`). Emits an `Opportunity` for each qualifying market. Malformed market data (missing tokens, non-numeric prices) is logged and skipped per-market without stopping the batch.

**Recorder** — Receives `Opportunity` structs, writes each to SQLite, and prints a structured line to stdout. Owns the only SQLite connection — no contention. A write failure is logged but not fatal; the process continues. If the DB file is inaccessible at startup, the process exits immediately with a clear error.

**Config** — Parsed from `config.toml` at startup using `serde` + `toml`. Missing required fields cause an immediate exit with a descriptive error.

---

## Data Structures

```rust
// Raw data from Polymarket Gamma API
struct Market {
    condition_id: String,
    slug: String,
    question: String,
    active: bool,
    tokens: Vec<Token>,
}

struct Token {
    outcome: String,   // "Yes" or "No"
    price: f64,        // Gamma API market price (proxy for ask; not a CLOB ask price)
}

// Emitted by Analyzer when YES+NO < threshold
struct Opportunity {
    market_id: String,
    slug: String,
    question: String,
    yes_price: f64,
    no_price: f64,
    spread: f64,           // 1.0 - (yes_price + no_price), positive = profit potential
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
    yes_price    REAL NOT NULL,
    no_price     REAL NOT NULL,
    spread       REAL NOT NULL,
    detected_at  TEXT NOT NULL   -- ISO 8601
);

CREATE INDEX idx_detected_at ON opportunities(detected_at);
CREATE INDEX idx_market_id   ON opportunities(market_id);
```

Append-only. No updates or deletes. Useful analysis queries:

```sql
-- Most frequently mispriced markets
SELECT slug, AVG(spread), COUNT(*) FROM opportunities GROUP BY slug ORDER BY COUNT(*) DESC;

-- Widest spreads seen
SELECT slug, yes_price, no_price, spread, detected_at FROM opportunities ORDER BY spread DESC LIMIT 20;
```

---

## Project Structure

```
poly-arbitrage-bot/
├── Cargo.toml
├── config.toml
├── src/
│   ├── main.rs        # spawns 3 tasks, wires channels, handles shutdown
│   ├── config.rs      # Config struct, loads config.toml
│   ├── fetcher.rs     # Fetcher task + Polymarket API client
│   ├── analyzer.rs    # Analyzer task + arb detection logic
│   ├── recorder.rs    # Recorder task + SQLite writes
│   └── types.rs       # Market, Token, Opportunity structs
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
poll_interval_secs = 30
arb_threshold      = 0.99   # YES + NO must be below this to trigger
db_path            = "arb.db"
api_base_url       = "https://gamma-api.polymarket.com"
```

---

## Stdout Format

One line per detected opportunity:

```
2026-04-23T14:32:01Z [OPPORTUNITY] spread=+0.034 yes=0.480 no=0.490 slug=will-btc-hit-100k-june market_id=0xabc123
```

---

## Error Handling

| Failure | Behavior |
|---|---|
| HTTP error / timeout | Log warn, exponential backoff, retry |
| Rate limited by API | Same as above |
| Malformed market JSON | Log warn, skip that market, continue batch |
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
- `analyzer.rs`: `detect_opportunity()` with price pairs that trigger (0.48+0.49=0.97 ✓), pairs that don't (0.50+0.51=1.01 ✗), edge cases (exactly at threshold, missing tokens, zero prices)
- `config.rs`: valid `config.toml` parses correctly; missing required fields return an error

**Integration test**:
- Spin up the full three-task pipeline with a `wiremock` HTTP server returning a fixed set of markets that includes known arb opportunities
- Assert that the correct `Opportunity` rows appear in an in-memory SQLite DB after one poll cycle
- No live API calls in tests — the Fetcher's HTTP client is injectable (trait object) to allow mocking

---

## Out of Scope (Phase 1)

- WebSocket streaming
- Cross-platform arbitrage (Kalshi)
- Latency arbitrage (Binance → Polymarket)
- Order execution of any kind
- Alerting or notifications
- Fee calculations
