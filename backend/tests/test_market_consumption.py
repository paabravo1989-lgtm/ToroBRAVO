from __future__ import annotations

from datetime import datetime, timezone
import threading
import time
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
from fastapi.testclient import TestClient

from app import main, market_data
from app.market_observability import market_health, registry
from app.market_usage import ProviderTraffic, traffic
from app.models import MarketSnapshot
from app.universe import UNIVERSE


def make_snapshot(symbol: str, price: float = 100.0) -> MarketSnapshot:
    instrument = next(item for item in UNIVERSE if item.symbol == symbol)
    return MarketSnapshot(
        symbol=instrument.symbol,
        name=instrument.name,
        asset_class=instrument.asset_class,
        exchange=instrument.exchange,
        currency=instrument.currency,
        price=price,
        previous_close=price - 1,
        change_pct=1.0,
        provider="Yahoo Finance via yfinance",
        as_of=datetime.now(timezone.utc),
        is_demo=False,
    )


def history_frame(count: int = 240) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=count, freq="D", tz="UTC")
    close = [100.0 + index * 0.05 for index in range(count)]
    return pd.DataFrame({
        "Open": close,
        "High": [value + 1 for value in close],
        "Low": [value - 1 for value in close],
        "Close": close,
        "Volume": [1000.0] * count,
    }, index=dates)


class FakeSession:
    def request(self, method, url, **kwargs):
        return SimpleNamespace(
            status_code=200,
            url=url,
            headers={},
            text="ok",
            content=b"ok",
        )


class LazyYahooTicker:
    info_calls = 0
    history_kwargs = None

    def __init__(self, symbol, session=None):
        self.symbol = symbol
        self._data = SimpleNamespace(_session=session or FakeSession())

    def history(self, **kwargs):
        type(self).history_kwargs = kwargs
        self._data._session.request(
            "GET", "https://query1.finance.yahoo.com/v8/finance/chart/" + self.symbol
        )
        return history_frame(240)

    def get_info(self):
        type(self).info_calls += 1
        self._data._session.request(
            "GET", "https://query1.finance.yahoo.com/v10/finance/quoteSummary/" + self.symbol
        )
        return {
            "shortName": self.symbol + " name",
            "currency": "USD",
            "marketCap": 1000000,
            "trailingPE": 20,
            "returnOnEquity": 0.15,
            "returnOnAssets": 0.10,
            "revenueGrowth": 0.08,
        }


def test_provider_traffic_counts_requests_and_response_bytes_per_provider():
    tracker = ProviderTraffic()
    tracker.record(
        provider="Yahoo Finance",
        symbol="AAPL",
        request_bytes_sent=120,
        response_bytes_received=2048,
        latency_ms=40,
        success=True,
    )
    tracker.record(
        provider="Binance",
        symbol="BTC/USDT",
        request_bytes_sent=80,
        response_bytes_received=4096,
        latency_ms=50,
        success=True,
    )

    result = tracker.snapshot()
    yahoo = result["providers"]["Yahoo Finance"]
    binance = result["providers"]["Binance"]

    assert yahoo["request_count_last_hour"] == 1
    assert yahoo["request_bytes_sent_last_hour"] == 120
    assert yahoo["response_bytes_received_last_hour"] == 2048
    assert binance["request_count_last_hour"] == 1
    assert binance["response_bytes_received_last_hour"] == 4096
    assert result["totals_last_hour"]["request_count_last_hour"] == 2


def test_market_health_warns_when_hourly_usage_exceeds_threshold(monkeypatch):
    registry.record(
        provider="Yahoo Finance",
        symbol="AAPL",
        latency_ms=15,
        success=True,
        as_of=datetime.now(timezone.utc),
    )
    traffic.record(
        provider="Yahoo Finance",
        symbol="AAPL",
        request_bytes_sent=10,
        response_bytes_received=100,
        latency_ms=15,
        success=True,
    )
    monkeypatch.setenv("MARKET_OUTBOUND_REQUESTS_PER_HOUR_WARNING", "0")

    result = market_health()

    assert result["consumption"]["warning"] is True
    assert "OUTBOUND_REQUESTS_PER_HOUR_THRESHOLD" in result["consumption"]["warning_reasons"]
    assert result["status"] == "DEGRADADO"


def test_no_queries_is_sin_datos_but_failed_queries_are_caido():
    assert market_health()["status"] == "SIN_DATOS"
    assert all(
        item["status"] == "SIN_DATOS"
        for item in market_health()["providers"].values()
    )

    registry.record(
        provider="Yahoo Finance",
        symbol="AAPL",
        latency_ms=20,
        success=False,
        error="HTTP 503",
        http_status=503,
    )
    result = market_health()

    assert result["providers"]["Yahoo Finance"]["status"] == "CAIDO"
    assert result["providers"]["Yahoo Finance"]["reason"] == "CONSULTAS_FALLIDAS_SIN_DATO_VALIDO"


def test_scanner_does_not_fetch_fundamentals_and_lazy_endpoint_caches_them(monkeypatch):
    import sys

    LazyYahooTicker.info_calls = 0
    LazyYahooTicker.history_kwargs = None
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Ticker=LazyYahooTicker))
    first = market_data._fetch_snapshot_uncached("AAPL")

    assert first.symbol == "AAPL"
    assert LazyYahooTicker.info_calls == 0
    assert LazyYahooTicker.history_kwargs["interval"] == "1d"
    assert LazyYahooTicker.history_kwargs["timeout"] == market_data.YAHOO_REQUEST_TIMEOUT_SECONDS
    assert "start" in LazyYahooTicker.history_kwargs

    fundamentals = market_data.fetch_fundamentals("AAPL")
    cached = market_data.fetch_fundamentals("AAPL")

    assert LazyYahooTicker.info_calls == 1
    assert fundamentals["pe"] == 20
    assert fundamentals["cache_hit"] is False
    assert cached["cache_hit"] is True


def test_yahoo_traffic_hook_counts_history_and_lazy_fundamental_requests(monkeypatch):
    import sys

    LazyYahooTicker.info_calls = 0
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Ticker=LazyYahooTicker))

    market_data._fetch_snapshot_uncached("AAPL")
    after_history = traffic.snapshot()["providers"]["Yahoo Finance"]["request_count_last_hour"]
    market_data.fetch_fundamentals("AAPL")
    after_info = traffic.snapshot()["providers"]["Yahoo Finance"]["request_count_last_hour"]

    assert after_history >= 1
    assert after_info > after_history
    assert traffic.snapshot()["providers"]["Yahoo Finance"]["response_bytes_received_last_hour"] >= 4


def test_horizon_cache_serves_stale_and_revalidates_once_in_background(monkeypatch):
    original = make_snapshot("AAPL", 100)
    refreshed = make_snapshot("AAPL", 110)
    market_data._snapshot_cache["AAPL"] = (time.monotonic() - 1000, original)
    monkeypatch.setitem(market_data._CACHE_TTL_BY_HORIZON_SECONDS, "SWING", 60)
    calls = {"count": 0}
    completed = threading.Event()

    def refresh(_symbol):
        calls["count"] += 1
        completed.set()
        return refreshed

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", refresh)

    stale = market_data.fetch_snapshot("AAPL", horizon="SWING")
    assert stale.price == 100
    assert market_data.snapshot_cache_state("AAPL", "SWING")["cache_state"] == "STALE"
    assert completed.wait(timeout=1.0)

    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        state = market_data.snapshot_cache_state("AAPL", "SWING")
        if state["cache_state"] == "FRESH":
            break
        time.sleep(0.01)

    assert calls["count"] == 1
    assert market_data.fetch_snapshot("AAPL", horizon="SWING").price == 110
    assert calls["count"] == 1


def test_scanner_rate_limits_same_browser_client_with_clear_retry_after(monkeypatch):
    main.clear_scan_rate_limits()
    monkeypatch.setattr(main, "SCAN_MIN_INTERVAL_SECONDS", 600)
    monkeypatch.setattr(main, "fetch_snapshot", lambda symbol, horizon="MEDIUM": make_snapshot(symbol))
    client = TestClient(main.app)
    headers = {"X-Toro-Client-ID": "test-browser-01"}

    first = client.get("/scan?symbols=AAPL", headers=headers)
    second = client.get("/scan?symbols=AAPL", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["detail"]["code"] == "SCAN_RATE_LIMITED"
    assert int(second.headers["retry-after"]) > 0


def test_scanner_supports_asset_subset_and_explicit_symbols(monkeypatch):
    monkeypatch.setattr(
        main,
        "fetch_snapshot",
        lambda symbol, horizon="MEDIUM": make_snapshot(symbol),
    )
    response = TestClient(main.app).get("/scan?asset_class=US_EQUITY&symbols=AAPL,MSFT")

    assert response.status_code == 200
    assert response.json()["selected_count"] == 2
    assert {item["symbol"] for item in response.json()["items"]} == {"AAPL", "MSFT"}


def test_fundamentals_cache_can_be_cleared_for_tests():
    market_data.clear_fundamentals_cache()
    assert market_data._fundamentals_cache == {}
