from decimal import Decimal

from hermes.models import AlertCandidate, Direction, LayerSignal, PaperMarkout, PaperStatus, PaperTrade, SentAlert
from hermes.storage.sqlite_store import SQLiteStore


def test_upsert_paper_trade_is_idempotent(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    trade = PaperTrade(
        1,
        "m1",
        "yes1",
        Direction.YES,
        Decimal("100"),
        Decimal("50"),
        Decimal("0.50"),
        Decimal("0.75"),
        Decimal("0.125"),
        PaperStatus.OPEN,
        "now",
        {},
    )

    first_id = store.upsert_paper_trade(trade)
    second_id = store.upsert_paper_trade(trade)

    assert first_id == second_id
    assert store.count("paper_trades") == 1


def test_upsert_markout_is_idempotent(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    trade = PaperTrade(
        1,
        "m1",
        "yes1",
        Direction.YES,
        Decimal("100"),
        Decimal("50"),
        Decimal("0.50"),
        Decimal("0.75"),
        Decimal("0.125"),
        PaperStatus.OPEN,
        "now",
        {},
    )
    trade_id = store.upsert_paper_trade(trade)
    markout = PaperMarkout(trade_id, 300, "later", Decimal("0.55"), Decimal("5.00"), Decimal("4.25"))

    store.upsert_markout(markout)
    store.upsert_markout(markout)

    assert store.count("paper_markouts") == 1


def test_insert_layer_signal_returns_id(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    signal = LayerSignal(
        market_id="0xabc",
        token_id="tok_yes",
        layer="orderbook",
        direction=Direction.YES,
        strength=Decimal("0.60"),
        observed_at="2026-04-23T12:00:00Z",
        evidence={"imbalance": "0.60"},
    )

    row_id = store.insert_layer_signal(signal)

    assert row_id > 0
    assert store.count("layer_signals") == 1


def test_insert_alert_candidate_records_veto(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    candidate = AlertCandidate(
        market_id="0xabc",
        token_id="tok_yes",
        slug="btc-up",
        question="Will BTC go up?",
        direction=Direction.YES,
        score=Decimal("82.0"),
        aligned_layers=["orderbook"],
        tag="HERMES-PARTIAL",
        vetoed=True,
        suppression_reason="cooldown",
        created_at="2026-04-23T12:00:00Z",
        evidence={"imbalance": "0.82"},
    )

    row_id = store.insert_alert_candidate(candidate)

    assert row_id > 0
    assert store.count("alert_candidates") == 1


def test_insert_alert_records_sent_message(tmp_path):
    store = SQLiteStore(tmp_path / "hermes.db")
    store.initialize()
    alert = SentAlert(
        market_id="0xabc",
        severity="standard",
        direction=Direction.YES,
        score=Decimal("82.0"),
        sent_at="2026-04-23T12:00:00Z",
        telegram_msg="[HERMES-PARTIAL][HIGH] btc-up",
        evidence={},
    )

    row_id = store.insert_alert(alert)

    assert row_id > 0
    assert store.count("alerts") == 1
