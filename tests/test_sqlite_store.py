from decimal import Decimal

from hermes.models import Direction, PaperMarkout, PaperStatus, PaperTrade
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
