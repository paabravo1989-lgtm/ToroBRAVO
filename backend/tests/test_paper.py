import pytest
from app.store import init_db, create_order, account, set_starting_cash
def test_paper_buy_sell_controls():
    init_db()
    set_starting_cash(100000,"USD")
    create_order("TEST","BUY",10,100,"USD","buy")
    a=account()
    assert a["cash_ledger"]==99000
    assert a["positions"][0]["quantity"]==10
    create_order("TEST","SELL",3,110,"USD","sell")
    a=account()
    assert a["cash_ledger"]==99330
    assert a["positions"][0]["quantity"]==7
def test_reject_insufficient_cash():
    with pytest.raises(ValueError):
        create_order("TEST","BUY",100000,100,"USD","too much")
def test_reject_oversell():
    with pytest.raises(ValueError):
        create_order("NOTHELD","SELL",1,10,"USD","no position")
