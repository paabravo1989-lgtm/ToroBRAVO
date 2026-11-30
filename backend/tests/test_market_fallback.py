import pytest
from fastapi import HTTPException

from app import main


class FakeExchange:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def fetch_ohlcv(self, symbol, timeframe, limit):
        self.calls.append((symbol, timeframe, limit))
        if self.error:
            raise self.error
        return self.result


def sample_candles(count=230):
    return [
        [index * 1000, 100.0, 101.0, 99.0, 100.0 + index * 0.01, 50.0]
        for index in range(count)
    ]


def test_market_data_falls_back_to_okx(monkeypatch):
    binance = FakeExchange(error=main.ccxt.ExchangeNotAvailable("blocked"))
    okx_rows = sample_candles()
    okx = FakeExchange(result=okx_rows)
    bybit = FakeExchange(result=sample_candles())

    monkeypatch.setattr(
        main,
        "market_exchanges",
        [("Binance", binance), ("OKX", okx), ("Bybit", bybit)],
    )

    rows, source = main.fetch_candles("BTC/USDT", "4h", 300)

    assert rows == okx_rows
    assert source.startswith("OKX")
    assert binance.calls == [("BTC/USDT", "4h", 300)]
    assert okx.calls == [("BTC/USDT", "4h", 300)]
    assert bybit.calls == []


def test_market_data_reports_all_provider_failures(monkeypatch):
    providers = [
        ("Binance", FakeExchange(error=main.ccxt.ExchangeNotAvailable("offline"))),
        ("OKX", FakeExchange(error=main.ccxt.RequestTimeout("timeout"))),
        ("Bybit", FakeExchange(result=[])),
    ]
    monkeypatch.setattr(main, "market_exchanges", providers)

    with pytest.raises(HTTPException) as error:
        main.fetch_candles("BTC/USDT", "4h", 300)

    assert error.value.status_code == 502
    assert "All public market-data providers failed" in error.value.detail
    assert "Binance: ExchangeNotAvailable" in error.value.detail
    assert "OKX: RequestTimeout" in error.value.detail
    assert "Bybit: empty response" in error.value.detail


def test_invalid_timeframe_is_rejected_before_provider_calls(monkeypatch):
    provider = FakeExchange(result=sample_candles())
    monkeypatch.setattr(main, "market_exchanges", [("Binance", provider)])

    with pytest.raises(HTTPException) as error:
        main.fetch_candles("BTC/USDT", "2h", 300)

    assert error.value.status_code == 422
    assert provider.calls == []
