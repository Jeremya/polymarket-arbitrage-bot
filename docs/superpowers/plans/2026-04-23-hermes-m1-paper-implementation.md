# Hermes M1 Paper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first runnable Hermes slice: diagnostic order-book scoring plus paper-trading persistence and markout evaluation.

**Architecture:** Implement a small Python package with pure domain models, deterministic signal/paper-trading functions, and a SQLite store. Keep network collectors and Telegram as stubs for this slice; tests cover behavior without live Polymarket calls.

**Tech Stack:** Python 3.11+, pytest, sqlite3 from the standard library, dataclasses, Decimal for price math.

---

## File Structure

- Create `pyproject.toml`: pytest configuration and package metadata.
- Create `hermes/models.py`: shared enums and dataclasses for alerts, books, paper trades, and markouts.
- Create `hermes/signals/orderbook.py`: pure order-book diagnostic scoring.
- Create `hermes/paper/fill_model.py`: conservative simulated fill creation.
- Create `hermes/paper/markouts.py`: markout and PnL calculations.
- Create `hermes/storage/sqlite_store.py`: schema creation and idempotent upserts.
- Create `tests/`: focused unit tests for scoring, fills, markouts, and storage idempotency.

---

### Task 1: Project And Model Skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `hermes/__init__.py`
- Create: `hermes/models.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write the failing model test**

```python
from decimal import Decimal

from hermes.models import AlertEvent, Direction, OrderBookSnapshot


def test_order_book_snapshot_exposes_best_prices_and_depth():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.48"), Decimal("80")), (Decimal("0.47"), Decimal("40"))],
        asks=[(Decimal("0.50"), Decimal("70")), (Decimal("0.51"), Decimal("30"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    assert snapshot.best_bid == Decimal("0.48")
    assert snapshot.best_ask == Decimal("0.50")
    assert snapshot.top_bid_depth(2) == Decimal("120")
    assert snapshot.top_ask_depth(2) == Decimal("100")


def test_alert_event_has_stable_idempotency_key():
    event = AlertEvent(
        id=7,
        market_id="m1",
        token_id="yes1",
        direction=Direction.YES,
        tag="HERMES-DIAGNOSTIC",
        score=Decimal("82.5"),
        created_at="2026-04-23T12:00:00Z",
        evidence={"reason": "imbalance"},
    )

    assert event.paper_trade_key == (7, "yes1", "yes")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_models.py -q`

Expected: FAIL with `ModuleNotFoundError: No module named 'hermes'`.

- [ ] **Step 3: Implement model skeleton**

Create `pyproject.toml`, `hermes/__init__.py`, and `hermes/models.py` with the dataclasses used by the test.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_models.py -q`

Expected: `2 passed`.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml hermes tests/test_models.py
git commit -m "Add Hermes domain models"
```

---

### Task 2: Order Book Diagnostic Signal

**Files:**
- Create: `hermes/signals/__init__.py`
- Create: `hermes/signals/orderbook.py`
- Test: `tests/test_orderbook_signal.py`

- [ ] **Step 1: Write failing order-book tests**

```python
from decimal import Decimal

from hermes.models import Direction, OrderBookSnapshot
from hermes.signals.orderbook import score_orderbook


def test_score_orderbook_emits_yes_signal_for_bid_imbalance():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.49"), Decimal("200"))],
        asks=[(Decimal("0.50"), Decimal("50"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    signal = score_orderbook(snapshot, min_depth=Decimal("100"), max_spread=Decimal("0.05"))

    assert signal.direction == Direction.YES
    assert signal.strength == Decimal("0.60")
    assert signal.evidence["imbalance"] == "0.60"


def test_score_orderbook_suppresses_weak_depth():
    snapshot = OrderBookSnapshot(
        market_id="m1",
        token_id="yes1",
        bids=[(Decimal("0.49"), Decimal("20"))],
        asks=[(Decimal("0.50"), Decimal("20"))],
        observed_at="2026-04-23T12:00:00Z",
    )

    signal = score_orderbook(snapshot, min_depth=Decimal("100"), max_spread=Decimal("0.05"))

    assert signal.direction == Direction.NONE
    assert signal.evidence["suppression_reason"] == "insufficient_depth"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_orderbook_signal.py -q`

Expected: FAIL because `hermes.signals.orderbook` does not exist.

- [ ] **Step 3: Implement minimal scoring**

Implement spread/depth gates and top-depth imbalance:

```text
imbalance = (bid_depth - ask_depth) / (bid_depth + ask_depth)
```

Positive imbalance maps to `YES`, negative to `NO`, and absolute value is the strength.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_orderbook_signal.py -q`

Expected: `2 passed`.

- [ ] **Step 5: Commit**

```bash
git add hermes/signals tests/test_orderbook_signal.py
git commit -m "Add diagnostic orderbook signal"
```

---

### Task 3: Paper Fill And Markouts

**Files:**
- Create: `hermes/paper/__init__.py`
- Create: `hermes/paper/fill_model.py`
- Create: `hermes/paper/markouts.py`
- Test: `tests/test_paper_fill_model.py`
- Test: `tests/test_paper_markouts.py`

- [ ] **Step 1: Write failing paper fill tests**

```python
from decimal import Decimal

from hermes.models import AlertEvent, Direction, OrderBookSnapshot, PaperStatus
from hermes.paper.fill_model import create_paper_trade


def test_create_paper_trade_caps_fill_by_depth_share():
    alert = AlertEvent(1, "m1", "yes1", Direction.YES, "HERMES-DIAGNOSTIC", Decimal("80"), "now", {})
    book = OrderBookSnapshot("m1", "yes1", [], [(Decimal("0.50"), Decimal("100"))], "now")

    trade = create_paper_trade(alert, book, requested_notional=Decimal("100"), max_depth_share=Decimal("0.25"), slippage_bps=Decimal("25"), fee_rate=Decimal("0.03"))

    assert trade.status == PaperStatus.OPEN
    assert trade.filled_notional == Decimal("12.50")
    assert trade.avg_entry_price == Decimal("0.50125")
    assert trade.estimated_fee == Decimal("0.093750")


def test_create_paper_trade_marks_missing_depth_not_actionable():
    alert = AlertEvent(1, "m1", "yes1", Direction.YES, "HERMES-DIAGNOSTIC", Decimal("80"), "now", {})
    book = OrderBookSnapshot("m1", "yes1", [], [], "now")

    trade = create_paper_trade(alert, book, requested_notional=Decimal("100"), max_depth_share=Decimal("0.25"), slippage_bps=Decimal("25"), fee_rate=Decimal("0.03"))

    assert trade.status == PaperStatus.NOT_ACTIONABLE_DEPTH
    assert trade.filled_notional == Decimal("0")
```

- [ ] **Step 2: Write failing markout test**

```python
from decimal import Decimal

from hermes.models import Direction, PaperStatus, PaperTrade
from hermes.paper.markouts import calculate_markout


def test_calculate_markout_for_yes_trade():
    trade = PaperTrade(
        alert_id=1,
        market_id="m1",
        token_id="yes1",
        direction=Direction.YES,
        requested_notional=Decimal("100"),
        filled_notional=Decimal("50"),
        avg_entry_price=Decimal("0.50"),
        estimated_fee=Decimal("0.75"),
        estimated_slippage=Decimal("0.125"),
        status=PaperStatus.OPEN,
        opened_at="now",
        evidence={},
    )

    markout = calculate_markout(trade, horizon_secs=300, mark_price=Decimal("0.55"), observed_at="later")

    assert markout.gross_pnl == Decimal("5.00")
    assert markout.net_pnl == Decimal("4.25")
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_paper_fill_model.py tests/test_paper_markouts.py -q`

Expected: FAIL because paper modules do not exist.

- [ ] **Step 4: Implement paper fill and markout functions**

Use visible ask depth, `max_depth_share`, slippage bps, and fee formula `shares * fee_rate * price * (1 - price)`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_paper_fill_model.py tests/test_paper_markouts.py -q`

Expected: `3 passed`.

- [ ] **Step 6: Commit**

```bash
git add hermes/paper tests/test_paper_fill_model.py tests/test_paper_markouts.py
git commit -m "Add paper fill and markout models"
```

---

### Task 4: SQLite Persistence And Idempotency

**Files:**
- Create: `hermes/storage/__init__.py`
- Create: `hermes/storage/sqlite_store.py`
- Test: `tests/test_sqlite_store.py`

- [ ] **Step 1: Write failing storage tests**

```python
from decimal import Decimal

from hermes.models import Direction, PaperMarkout, PaperStatus, PaperTrade
from hermes.storage.sqlite_store import SQLiteStore


def test_upsert_paper_trade_is_idempotent(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    trade = PaperTrade(1, "m1", "yes1", Direction.YES, Decimal("100"), Decimal("50"), Decimal("0.50"), Decimal("0.75"), Decimal("0.125"), PaperStatus.OPEN, "now", {})

    first_id = store.upsert_paper_trade(trade)
    second_id = store.upsert_paper_trade(trade)

    assert first_id == second_id
    assert store.count("paper_trades") == 1


def test_upsert_markout_is_idempotent(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    trade = PaperTrade(1, "m1", "yes1", Direction.YES, Decimal("100"), Decimal("50"), Decimal("0.50"), Decimal("0.75"), Decimal("0.125"), PaperStatus.OPEN, "now", {})
    trade_id = store.upsert_paper_trade(trade)
    markout = PaperMarkout(trade_id, 300, "later", Decimal("0.55"), Decimal("5.00"), Decimal("4.25"))

    store.upsert_markout(markout)
    store.upsert_markout(markout)

    assert store.count("paper_markouts") == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sqlite_store.py -q`

Expected: FAIL because `hermes.storage.sqlite_store` does not exist.

- [ ] **Step 3: Implement SQLite schema and upserts**

Implement `initialize()`, `upsert_paper_trade()`, `upsert_markout()`, and `count()` using `sqlite3` and `ON CONFLICT DO UPDATE`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_sqlite_store.py -q`

Expected: `2 passed`.

- [ ] **Step 5: Run all tests**

Run: `pytest -q`

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add hermes/storage tests/test_sqlite_store.py
git commit -m "Add idempotent SQLite paper storage"
```

---

## Self-Review

- Spec coverage: this plan covers Milestone 1 diagnostic order-book signal and Milestone 2 paper-trading evaluator, including idempotent storage. Wallet, positioning, news, live collectors, Redis, and Telegram delivery remain later milestones.
- Placeholder scan: no TODO/TBD placeholders are used.
- Type consistency: tests use `AlertEvent`, `OrderBookSnapshot`, `PaperTrade`, `PaperMarkout`, `Direction`, and `PaperStatus` consistently across tasks.
