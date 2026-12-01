from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
import yfinance
from fastapi.testclient import TestClient

from app import crypto_market, main, market_data, market_timeouts
from app.market_timeouts import worst_case_snapshot_client_budget_seconds
from app.market_observability import market_health, query_tracker, registry
from app.models import MarketSnapshot
from app.universe import UNIVERSE


def _history_frame():
    dates = pd.date_range("2025-01-01", periods=230, freq="D", tz="UTC")
    close = [100.0 + index * 0.1 for index in range(len(dates))]
    return pd.DataFrame({
        "Open": close,
        "High": [value + 1 for value in close],
        "Low": [value - 1 for value in close],
        "Close": close,
        "Volume": [1000.0] * len(dates),
    }, index=dates)


class FakeYahooTicker:
    fail_requests = False
    observed_history_timeout = None

    def __init__(self, symbol, session=None):
        self.symbol = symbol
        self.session = session

    def history(self, *, period, interval, auto_adjust, timeout):
        type(self).observed_history_timeout = timeout
        self.session.get("https://yahoo.test/chart", timeout=timeout)
        return _history_frame()

    def get_info(self):
        # yfinance 1.7.0 does not expose a timeout argument on get_info().
        # The injected Session must still cap this request.
        self.session.get("https://yahoo.test/quote-summary")
        return {"shortName": self.symbol}


def _snapshot(symbol):
    instrument = next(item for item in UNIVERSE if item.symbol == symbol)
    return MarketSnapshot(
        symbol=instrument.symbol,
        name=instrument.name,
        asset_class=instrument.asset_class,
        exchange=instrument.exchange,
        currency=instrument.currency,
        price=123.0,
        previous_close=122.0,
        change_pct=0.82,
        provider="Yahoo Finance via yfinance",
        as_of=pd.Timestamp.now(tz="UTC").to_pydatetime(),
        is_demo=False,
    )


def test_yfinance_history_and_get_info_share_capped_session(monkeypatch):
    captured_timeouts = []

    def fast_request(self, method, url, **kwargs):
        captured_timeouts.append(kwargs.get("timeout"))
        return SimpleNamespace(status_code=200, url=url, headers={}, text="{}")

    monkeypatch.setattr(requests.Session, "request", fast_request)
    monkeypatch.setattr(market_data, "YAHOO_REQUEST_TIMEOUT_SECONDS", 0.25)
    monkeypatch.setattr(market_data, "MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS", 0.8)
    fake_yfinance = SimpleNamespace(Ticker=FakeYahooTicker)

    history, info = market_data._fetch_yahoo_data(fake_yfinance, "AAPL")

    assert not history.empty
    assert info["shortName"] == "AAPL"
    assert FakeYahooTicker.observed_history_timeout == 0.25
    assert len(captured_timeouts) == 2
    assert all(0 < timeout <= 0.25 for timeout in captured_timeouts)


def test_yahoo_client_timeout_finishes_worker_and_next_scan_recovers(monkeypatch):
    client_calls = {"count": 0}
    fail = {"enabled": True}

    def simulated_request(self, method, url, **kwargs):
        client_calls["count"] += 1
        timeout = float(kwargs["timeout"])
        if fail["enabled"]:
            time.sleep(timeout + 0.003)
            raise requests.Timeout("simulated socket read timeout")
        return SimpleNamespace(status_code=200, url=url, headers={}, text="{}")

    monkeypatch.setattr(requests.Session, "request", simulated_request)
    monkeypatch.setattr(yfinance, "Ticker", FakeYahooTicker)
    monkeypatch.setattr(market_data, "YAHOO_REQUEST_TIMEOUT_SECONDS", 0.015)
    monkeypatch.setattr(market_data, "MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(market_data, "_FETCH_RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(market_data, "_FETCH_RETRY_BASE_SECONDS", 0.0)
    monkeypatch.setattr(market_data, "_CACHE_TTL_SECONDS", 0.0)
    monkeypatch.setattr(main, "SCAN_ASSET_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(main, "_GLOBAL_SCAN_SEMAPHORE", threading.BoundedSemaphore(1))
    # The route uses the real fetch_snapshot and _fetch_snapshot_uncached.
    # Only the yfinance transport and Ticker are simulated.
    client = TestClient(main.app)
    started = time.perf_counter()
    failed = client.get("/scan?symbols=AAPL")
    elapsed = time.perf_counter() - started

    assert failed.status_code == 503
    assert elapsed < 0.5
    assert client_calls["count"] >= 2
    counters = market_health()
    assert counters["in_flight_queries"] == 0
    assert counters["orphaned_queries"] == 0

    fail["enabled"] = False
    recovered = client.get("/scan?symbols=AAPL")

    assert recovered.status_code == 200
    assert recovered.json()["successful_count"] == 1
    assert recovered.json()["last_data_timestamp"]
    counters = client.get("/health/market").json()
    assert counters["in_flight_queries"] == 0
    assert counters["orphaned_queries"] == 0


def test_ccxt_clients_use_millisecond_timeout_and_rate_limit(monkeypatch):
    seen = {}

    class DummyExchange:
        def __init__(self, name):
            self.name = name
            self.urls = {"api": {}}
            self.apiKey = "not-used"
            self.secret = "not-used"

    def build(name):
        def factory(config):
            seen[name] = config
            return DummyExchange(name)
        return factory

    monkeypatch.setattr(crypto_market.ccxt, "binance", build("binance"))
    monkeypatch.setattr(crypto_market.ccxt, "okx", build("okx"))
    monkeypatch.setattr(crypto_market.ccxt, "bybit", build("bybit"))

    clients = [(name, factory()) for name, factory in crypto_market._exchange_factories()]

    assert [name for name, _ in clients] == ["Binance", "OKX", "Bybit"]
    for name in ("binance", "okx", "bybit"):
        assert seen[name]["timeout"] == market_timeouts.CCXT_REQUEST_TIMEOUT_MS
        assert seen[name]["enableRateLimit"] is True


def test_ccxt_request_timeout_is_recomputed_after_rate_limit_wait(monkeypatch):
    now = 2_000_000_000
    requested_timeouts = []

    class BoundedFakeExchange:
        enableRateLimit = True
        timeout = 10_000
        rateLimit = 0
        closed = False

        def fetch(self, *args, **kwargs):
            requested_timeouts.append(self.timeout)
            return None

        def fetch_ohlcv(self, symbol, timeframe, limit):
            self.fetch("path")
            duration = crypto_market.TIMEFRAME_MS[timeframe]
            start = now - (limit + 2) * duration
            return [
                [start + index * duration, 100, 102, 99, 101, 1000]
                for index in range(limit)
            ]

        def close(self):
            self.closed = True

    fake = BoundedFakeExchange()
    monkeypatch.setattr(crypto_market, "CCXT_REQUEST_TIMEOUT_MS", 2500)
    crypto_market.fetch_crypto_frames(
        "BTC-USD",
        exchange_factories=[("Test", lambda: fake)],
        now_ms=now,
    )

    assert fake.closed
    assert len(requested_timeouts) == 3
    assert all(0 < value <= 2500 for value in requested_timeouts)


def test_ccxt_client_timeout_stops_provider_chain(monkeypatch):
    now = 2_000_000_000
    observed = []

    class StalledExchange:
        enableRateLimit = True
        timeout = 1000
        rateLimit = 0
        closed = False

        def fetch(self, *args, **kwargs):
            observed.append(self.timeout)
            time.sleep(self.timeout / 1000 + 0.003)
            raise TimeoutError("simulated CCXT request timeout")

        def fetch_ohlcv(self, symbol, timeframe, limit):
            return self.fetch("path")

        def close(self):
            self.closed = True

    fake = StalledExchange()
    monkeypatch.setattr(crypto_market, "MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS", 0.04)
    monkeypatch.setattr(crypto_market, "CCXT_REQUEST_TIMEOUT_MS", 15)

    started = time.perf_counter()
    with pytest.raises(RuntimeError, match="No se pudieron obtener"):
        crypto_market.fetch_crypto_frames(
            "BTC-USD",
            exchange_factories=[("Stalled", lambda: fake), ("Unused", lambda: fake)],
            now_ms=now,
        )
    elapsed = time.perf_counter() - started

    assert elapsed < 0.1
    assert observed
    assert all(0 < value <= 15 for value in observed)
    assert fake.closed


def test_orphan_threshold_degrades_market_and_recovers(monkeypatch):
    monkeypatch.setattr(market_timeouts, "MARKET_ORPHAN_DEGRADED_THRESHOLD", 1)
    as_of = pd.Timestamp.now(tz="UTC").to_pydatetime()
    registry.record(
        provider="Yahoo Finance", symbol="AAPL", latency_ms=10,
        success=True, as_of=as_of,
    )
    registry.record(
        provider="Binance", symbol="BTC/USDT", latency_ms=10,
        success=True, as_of=as_of,
    )

    first = query_tracker.create("Yahoo Finance", "AAPL")
    second = query_tracker.create("Binance", "BTC/USDT")
    assert query_tracker.start(first)
    query_tracker.mark_timeout(first)
    one_orphan = market_health()
    assert one_orphan["orphaned_queries"] == 1
    assert one_orphan["degraded_by_orphans"] is False

    assert query_tracker.start(second)
    query_tracker.mark_timeout(second)
    two_orphans = market_health()
    assert two_orphans["orphaned_queries"] == 2
    assert two_orphans["degraded_by_orphans"] is True
    assert two_orphans["status"] == "DEGRADADO"
    assert two_orphans["reason"] == "CONSULTAS_HUERFANAS_SUPERAN_UMBRAL"

    query_tracker.finish(first)
    query_tracker.finish(second)
    recovered = market_health()
    assert recovered["in_flight_queries"] == 0
    assert recovered["orphaned_queries"] == 0
    assert recovered["degraded_by_orphans"] is False


def test_scanner_marks_real_orphan_and_releases_it_after_worker_finishes(monkeypatch):
    release = threading.Event()
    started = threading.Event()
    loop_ready = threading.Event()
    loop = asyncio.new_event_loop()

    def stalled(_symbol):
        started.set()
        release.wait(timeout=5.0)
        return _snapshot("AAPL")

    def run_loop():
        asyncio.set_event_loop(loop)
        loop_ready.set()
        loop.run_forever()

    monkeypatch.setattr(main, "fetch_snapshot", stalled)
    monkeypatch.setattr(main, "SCAN_ASSET_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(main, "_GLOBAL_SCAN_SEMAPHORE", threading.BoundedSemaphore(1))
    loop_thread = threading.Thread(target=run_loop, daemon=True)
    loop_thread.start()
    assert loop_ready.wait(timeout=1.0)

    try:
        future = asyncio.run_coroutine_threadsafe(main.scan(symbols="AAPL"), loop)
        with pytest.raises(Exception) as captured:
            future.result(timeout=1.0)
        assert getattr(captured.value, "status_code", None) == 503
        assert started.is_set()

        health = market_health()
        assert health["in_flight_queries"] == 1
        assert health["orphaned_queries"] == 1
        assert health["degraded_by_orphans"] is True

        release.set()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            health = market_health()
            if health["in_flight_queries"] == 0 and health["orphaned_queries"] == 0:
                break
            time.sleep(0.01)

        assert health["in_flight_queries"] == 0
        assert health["orphaned_queries"] == 0
    finally:
        release.set()
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=1.0)
        loop.close()


def test_retry_and_client_timeout_budget_fits_asset_scanner_timeout():
    budget = worst_case_snapshot_client_budget_seconds()
    assert budget == pytest.approx(12.92)
    assert budget < main.SCAN_ASSET_TIMEOUT_SECONDS
    assert main.CLIENT_SNAPSHOT_WORST_CASE_SECONDS == pytest.approx(budget)
