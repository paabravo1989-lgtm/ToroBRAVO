from datetime import datetime, timezone
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import main, market_data
from app.market_observability import market_health, registry
from app.models import MarketSnapshot
from app.universe import UNIVERSE


@pytest.fixture(autouse=True)
def reset_provider_state(monkeypatch):
    market_data.clear_snapshot_cache()
    registry.reset()
    monkeypatch.setattr(market_data, "_FETCH_RETRY_ATTEMPTS", 1)
    monkeypatch.setattr(market_data, "_CACHE_TTL_SECONDS", 180.0)
    monkeypatch.setattr(market_data, "_CACHE_TTL_BY_HORIZON_SECONDS", {"SWING": 180.0, "MEDIUM": 180.0, "LONG": 180.0})
    yield
    market_data.clear_snapshot_cache()
    registry.reset()


def snapshot_for(symbol: str) -> MarketSnapshot:
    instrument = next(item for item in UNIVERSE if item.symbol == symbol)
    return MarketSnapshot(
        symbol=instrument.symbol,
        name=instrument.name,
        asset_class=instrument.asset_class,
        exchange=instrument.exchange,
        currency=instrument.currency,
        price=100.0,
        previous_close=99.0,
        change_pct=1.01,
        provider="Yahoo Finance via yfinance",
        as_of=datetime.now(timezone.utc),
        is_demo=False,
    )


def test_health_separates_api_liveness_from_market_data_health():
    client = TestClient(main.app)

    api = client.get("/health/api")
    market = client.get("/health/market")
    combined = client.get("/health")

    assert api.status_code == 200
    assert api.json()["status"] == "OK"
    assert market.status_code == 200
    assert market.json()["status"] == "SIN_DATOS"
    assert combined.json()["api"]["status"] == "OK"
    assert "providers" in combined.json()["market"]


def test_scanner_returns_503_when_every_asset_provider_fails(monkeypatch):
    def unavailable(_symbol: str):
        raise RuntimeError("provider request HTTP 451 region restricted")

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", unavailable)
    response = TestClient(main.app).get("/scan?symbols=AAPL,NVDA")

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["status"] == "PROVEEDOR_NO_DISPONIBLE"
    assert detail["successful_count"] == 0
    assert {item["symbol"] for item in detail["errors"]} == {"AAPL", "NVDA"}
    assert all(item["http_status"] == 451 for item in detail["errors"])
    yahoo = market_health()["providers"]["Yahoo Finance"]
    assert yahoo["status"] == "CAIDO"
    assert yahoo["last_http_status"] == 451


def test_scanner_returns_partial_results_and_timestamp(monkeypatch):
    def partial(symbol: str):
        if symbol == "NVDA":
            raise RuntimeError("Yahoo Finance HTTP 503")
        return snapshot_for(symbol)

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", partial)
    response = TestClient(main.app).get("/scan?symbols=AAPL,NVDA")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "PARCIAL"
    assert payload["successful_count"] == 1
    assert payload["count"] == 1
    assert payload["last_data_timestamp"]
    assert payload["items"][0]["symbol"] == "AAPL"
    assert payload["errors"][0]["symbol"] == "NVDA"
    assert payload["errors"][0]["http_status"] == 503


def test_provider_recovery_changes_health_and_scanner_state(monkeypatch):
    calls = {"count": 0}

    def flaky(symbol: str):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("Yahoo Finance HTTP 503")
        return snapshot_for(symbol)

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", flaky)
    client = TestClient(main.app)

    failed = client.get("/scan?symbols=AAPL")
    assert failed.status_code == 503
    assert market_health()["providers"]["Yahoo Finance"]["status"] == "CAIDO"

    recovered = client.get("/scan?symbols=AAPL")
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "SIN_OPORTUNIDADES"
    assert recovered.json()["last_data_timestamp"]
    provider = client.get("/health/market").json()["providers"]["Yahoo Finance"]
    assert provider["status"] == "OK"
    assert provider["last_valid_data_at"]
    assert provider["last_http_status"] is None


def test_snapshot_cache_prevents_repeated_provider_calls(monkeypatch):
    calls = {"count": 0}

    def source(symbol: str):
        calls["count"] += 1
        return snapshot_for(symbol)

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", source)
    first = market_data.fetch_snapshot("AAPL")
    second = market_data.fetch_snapshot("AAPL")

    assert first.price == second.price
    assert calls["count"] == 1


def test_scanner_limits_provider_concurrency(monkeypatch):
    active = {"count": 0, "peak": 0}
    lock = threading.Lock()

    def delayed(symbol: str, horizon="MEDIUM"):
        with lock:
            active["count"] += 1
            active["peak"] = max(active["peak"], active["count"])
        time.sleep(0.04)
        with lock:
            active["count"] -= 1
        return snapshot_for(symbol)

    monkeypatch.setattr(main, "fetch_snapshot", delayed)
    monkeypatch.setattr(main, "_GLOBAL_SCAN_SEMAPHORE", threading.BoundedSemaphore(2))
    monkeypatch.setattr(main, "SCAN_ASSET_TIMEOUT_SECONDS", 2.0)
    response = TestClient(main.app).get("/scan?symbols=AAPL,MSFT,NVDA,AMZN")

    assert response.status_code == 200
    assert active["peak"] <= 2
    assert active["peak"] == 2


def test_scanner_enforces_per_asset_timeout(monkeypatch):
    def too_slow(_symbol: str, horizon="MEDIUM"):
        time.sleep(0.08)
        return snapshot_for("AAPL")

    monkeypatch.setattr(main, "fetch_snapshot", too_slow)
    monkeypatch.setattr(main, "SCAN_ASSET_TIMEOUT_SECONDS", 0.01)
    response = TestClient(main.app).get("/scan?symbols=AAPL")

    assert response.status_code == 503
    error = response.json()["detail"]["errors"][0]
    assert error["error_type"] == "TimeoutError"
    assert "Timeout" in error["error"]


def test_http_status_parser_handles_ccxt_url_style_errors():
    assert main._http_status_from_error(
        "binance GET https://data-api.binance.vision/api/v3/ping 451 unavailable"
    ) == 451
    assert main._http_status_from_error(
        "binance GET https://data-api.binance.vision/api/v3/ping 403 Forbidden"
    ) == 403


def test_retry_retries_once_then_recovers(monkeypatch):
    calls = {"count": 0}

    def intermittent(symbol: str):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("temporary Yahoo outage HTTP 503")
        return snapshot_for(symbol)

    monkeypatch.setattr(market_data, "_fetch_snapshot_uncached", intermittent)
    monkeypatch.setattr(market_data, "_FETCH_RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(market_data, "_FETCH_RETRY_BASE_SECONDS", 0.0)

    result = market_data.fetch_snapshot("AAPL")

    assert result.symbol == "AAPL"
    assert calls["count"] == 2
    assert market_health()["providers"]["Yahoo Finance"]["status"] == "OK"


def test_cache_labels_crypto_fallback_by_actual_exchange():
    snapshot = snapshot_for("BTC-USD").model_copy(update={
        "exchange": "OKX Spot",
        "provider": "OKX Spot fallback (Binance unavailable)",
    })

    assert market_data._cache_provider(snapshot) == "OKX"


def test_cache_hit_does_not_mark_failed_upstream_as_recovered():
    as_of = datetime.now(timezone.utc)
    registry.record(
        provider="Yahoo Finance", symbol="AAPL", latency_ms=25,
        success=True, as_of=as_of,
    )
    registry.record(
        provider="Yahoo Finance", symbol="AAPL", latency_ms=12,
        success=False, error="HTTP 403", http_status=403,
    )
    registry.record(
        provider="Yahoo Finance", symbol="AAPL", latency_ms=0,
        success=True, as_of=as_of, cache_hit=True,
    )

    provider = market_health()["providers"]["Yahoo Finance"]
    assert provider["status"] == "DEGRADADO"
    assert provider["last_http_status"] == 403
