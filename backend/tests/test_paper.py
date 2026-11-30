import pytest
from app import store


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "toro_bravo_test.db")
    store.init_db()
    return store


def test_paper_buy_sell_controls(isolated_db):
    isolated_db.set_starting_cash(100000, "USD")
    isolated_db.create_order("TEST", "BUY", 10, 100, "USD", "buy")
    account = isolated_db.account()
    assert account["cash_ledger"] == 99000
    assert account["positions"][0]["quantity"] == 10

    isolated_db.create_order("TEST", "SELL", 3, 110, "USD", "sell")
    account = isolated_db.account()
    assert account["cash_ledger"] == 99330
    assert account["positions"][0]["quantity"] == 7


def test_reject_insufficient_cash(isolated_db):
    with pytest.raises(ValueError):
        isolated_db.create_order("TEST", "BUY", 100000, 100, "MXN", "too much")


def test_reject_oversell(isolated_db):
    with pytest.raises(ValueError):
        isolated_db.create_order("NOTHELD", "SELL", 1, 10, "USD", "no position")
