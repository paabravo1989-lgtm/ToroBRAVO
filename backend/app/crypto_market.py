"""Public crypto OHLCV ingestion with exchange fallbacks.

Read-only market data only. This module never creates exchange orders and does
not accept API keys.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable
import re
import time

import ccxt
from .market_observability import record_provider_event
from .market_usage import estimate_request_bytes, record_provider_request

TIMEFRAME_MS = {"1d": 86_400_000, "4h": 14_400_000, "1h": 3_600_000}
BINANCE_PUBLIC_API_URL = "https://data-api.binance.vision/api/v3"
PRIMARY_CRYPTO_PROVIDER = "Binance"
CRYPTO_PROVIDER_FALLBACKS = ("OKX", "Bybit")
REQUIRED_CANDLES = {"1d": 220, "4h": 220, "1h": 80}
MAX_DATA_AGE_MS = {"1d": 2 * 86_400_000, "4h": 8 * 3_600_000, "1h": 2 * 3_600_000}
SUPPORTED_BASES = {"BTC", "ETH", "SOL", "XRP"}
TIMEFRAMES = ("1d", "4h", "1h")


def _extract_http_status(exc: Exception) -> int | None:
    for candidate in (
        getattr(exc, "status_code", None),
        getattr(exc, "http_status", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        try:
            code = int(candidate)
            if 100 <= code <= 599:
                return code
        except (TypeError, ValueError):
            pass
    match = re.search(r"(?:HTTP(?:Error)?\s*|status(?:_code)?[=: ]+|(?:GET|POST|PUT|DELETE)\s+\S+\s+)([1-5]\d\d)\b", str(exc), re.IGNORECASE)
    return int(match.group(1)) if match else None


def normalize_crypto_pair(symbol: str) -> str:
    value = symbol.strip().upper().replace("-", "/")
    if "/" in value:
        base, quote = value.split("/", 1)
    else:
        base, quote = value, "USDT"
    if quote in {"USD", "USDC"}:
        # Public spot adapters use USDT where the original universe uses USD.
        quote = "USDT"
    if base not in SUPPORTED_BASES or quote != "USDT":
        raise ValueError(
            "Símbolo no soportado. Usa BTC-USD, ETH-USD, SOL-USD o XRP-USD."
        )
    return f"{base}/USDT"


def _create_binance_public_exchange() -> Any:
    """Create a public-only Binance Spot client.

    Binance documents data-api.binance.vision as the unauthenticated
    market-data-only REST host. No API key or secret is accepted or loaded.
    """
    exchange = ccxt.binance({
        "enableRateLimit": True,
        "timeout": 15_000,
        "options": {"defaultType": "spot"},
    })
    api_urls = exchange.urls.setdefault("api", {})
    api_urls["public"] = BINANCE_PUBLIC_API_URL
    # Explicitly keep private authentication unavailable in this client.
    exchange.apiKey = None
    exchange.secret = None
    return exchange


def _exchange_factories() -> list[tuple[str, Callable[[], Any]]]:
    """Ordered source policy: Binance public Spot first, then public fallbacks."""
    return [
        (PRIMARY_CRYPTO_PROVIDER, _create_binance_public_exchange),
        ("OKX", lambda: ccxt.okx({
            "enableRateLimit": True,
            "timeout": 15_000,
            "options": {"defaultType": "spot"},
        })),
        ("Bybit", lambda: ccxt.bybit({
            "enableRateLimit": True,
            "timeout": 15_000,
            "options": {"defaultType": "spot"},
        })),
    ]


def _install_exchange_traffic_hook(exchange: Any, provider: str, symbol: str) -> None:
    """Capture outbound HTTP calls and response byte sizes for a CCXT instance."""
    if getattr(exchange, "_toro_bravo_traffic_hook", False) or not hasattr(exchange, "fetch"):
        return
    original_fetch = exchange.fetch
    exchange.enableLastHttpResponse = True

    def measured_fetch(url, method="GET", headers=None, body=None):
        request_bytes = estimate_request_bytes(method, url, headers, body)
        started = time.perf_counter()
        status = None
        response_bytes = 0
        success = False
        try:
            result = original_fetch(url, method, headers, body)
            status = getattr(exchange, "last_http_status", None)
            raw_response = getattr(exchange, "last_http_response", None)
            if raw_response is not None:
                response_bytes = len(
                    raw_response if isinstance(raw_response, bytes)
                    else str(raw_response).encode("utf-8")
                )
            success = True
            return result
        except Exception as exc:
            status = _extract_http_status(exc)
            raw_response = getattr(exchange, "last_http_response", None)
            if raw_response is not None:
                response_bytes = len(
                    raw_response if isinstance(raw_response, bytes)
                    else str(raw_response).encode("utf-8")
                )
            raise
        finally:
            record_provider_request(
                provider=provider,
                symbol=symbol,
                request_bytes_sent=request_bytes,
                response_bytes_received=response_bytes,
                latency_ms=(time.perf_counter() - started) * 1000,
                success=success,
                http_status=status,
            )

    exchange.fetch = measured_fetch
    exchange._toro_bravo_traffic_hook = True


def crypto_provider_status() -> dict[str, Any]:
    """Public source policy safe to expose from the read-only market API."""
    return {
        "asset_class": "CRYPTO",
        "primary_provider": PRIMARY_CRYPTO_PROVIDER,
        "primary_market": "Spot",
        "primary_rest_base_url": BINANCE_PUBLIC_API_URL,
        "fallback_providers": list(CRYPTO_PROVIDER_FALLBACKS),
        "authentication_required": False,
        "api_key_configured": False,
        "private_account_access": False,
        "order_execution_enabled": False,
        "selection_policy": "Use Binance first; fall back to OKX then Bybit only if Binance cannot supply all required timeframes.",
    }


def closed_ohlcv(
    rows: list[list[Any]],
    timeframe: str,
    now_ms: int | None = None,
) -> list[list[float]]:
    """Validate OHLCV rows and discard the still-forming latest candle."""
    if timeframe not in TIMEFRAME_MS:
        raise ValueError(f"Temporalidad no soportada: {timeframe}")
    if now_ms is None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    duration = TIMEFRAME_MS[timeframe]
    cleaned: list[list[float]] = []
    for row in rows or []:
        if len(row) < 6:
            continue
        try:
            timestamp, open_, high, low, close, volume = map(float, row[:6])
        except (TypeError, ValueError):
            continue
        values = (timestamp, open_, high, low, close, volume)
        if any(value != value or abs(value) == float("inf") for value in values):
            continue
        if close <= 0 or low <= 0 or high < low or volume < 0:
            continue
        if timestamp + duration > now_ms:
            continue
        cleaned.append([timestamp, open_, high, low, close, volume])

    cleaned.sort(key=lambda candle: candle[0])
    deduped: dict[float, list[float]] = {row[0]: row for row in cleaned}
    return list(deduped.values())


def fetch_crypto_frames(
    symbol: str,
    exchange_factories: list[tuple[str, Callable[[], Any]]] | None = None,
    now_ms: int | None = None,
) -> tuple[dict[str, list[list[float]]], str, str]:
    """Fetch 1D/4H/1H candles from one provider, falling back as a group.

    A single provider is used for all three frames to avoid mixing exchanges.
    If any timeframe is unavailable, stale, or too short, the next provider
    is tried.
    """
    pair = normalize_crypto_pair(symbol)
    if now_ms is None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    factories = exchange_factories or _exchange_factories()
    diagnostics: list[str] = []

    for provider_name, factory in factories:
        exchange = None
        provider_started = time.perf_counter()
        try:
            exchange = factory()
            _install_exchange_traffic_hook(exchange, provider_name, pair)
            frames: dict[str, list[list[float]]] = {}
            for timeframe in TIMEFRAMES:
                # Minimum closed bars required for the 200-period daily SMA,
                # 4H context, and 1H entry checks; no blanket 300-bar download.
                raw = exchange.fetch_ohlcv(
                    pair, timeframe=timeframe, limit=REQUIRED_CANDLES[timeframe]
                )
                candles = closed_ohlcv(raw, timeframe, now_ms=now_ms)
                minimum = REQUIRED_CANDLES[timeframe]
                if len(candles) < minimum:
                    raise ValueError(
                        f"{timeframe}: {len(candles)} velas cerradas; se requieren {minimum}"
                    )
                age = now_ms - int(candles[-1][0]) - TIMEFRAME_MS[timeframe]
                if age > MAX_DATA_AGE_MS[timeframe]:
                    raise ValueError(f"{timeframe}: última vela cerrada desactualizada")
                frames[timeframe] = candles
            latest_daily_ms = int(frames["1d"][-1][0]) + TIMEFRAME_MS["1d"]
            record_provider_event(
                provider=provider_name, symbol=pair,
                latency_ms=(time.perf_counter() - provider_started) * 1000,
                success=True,
                as_of=datetime.fromtimestamp(latest_daily_ms / 1000, tz=timezone.utc),
            )
            return frames, provider_name, pair
        except Exception as exc:
            http_status = _extract_http_status(exc)
            record_provider_event(
                provider=provider_name, symbol=pair,
                latency_ms=(time.perf_counter() - provider_started) * 1000,
                success=False, error=f"{type(exc).__name__}: {str(exc)[:240]}",
                http_status=http_status,
            )
            diagnostics.append(f"{provider_name}: {type(exc).__name__} HTTP {http_status or '—'}")
        finally:
            if exchange is not None:
                try:
                    exchange.close()
                except Exception:
                    pass

    raise RuntimeError(
        "No se pudieron obtener velas recientes suficientes de ningún proveedor. "
        + "; ".join(diagnostics)
    )



def fetch_crypto_history(
    symbol: str,
    days: int = 365,
    exchange_factories: list[tuple[str, Callable[[], Any]]] | None = None,
    now_ms: int | None = None,
    limit: int = 300,
) -> tuple[dict[str, list[list[float]]], str, str, dict[str, float]]:
    """Paginate public OHLCV history from a single provider for all timeframes.

    Uses the same exchange for 1D, 4H and 1H. Any failed or materially
    incomplete timeframe invalidates that provider attempt; no mixed-source
    histories are returned. The caller should cache successful responses.
    """
    if not 180 <= days <= 1095:
        raise ValueError("El periodo histórico debe estar entre 180 y 1095 días.")
    if not 50 <= limit <= 1000:
        raise ValueError("El límite de velas por consulta debe estar entre 50 y 1000.")
    pair = normalize_crypto_pair(symbol)
    if now_ms is None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    test_start_ms = now_ms - days * TIMEFRAME_MS["1d"]
    warmup_days = 220  # EMA200 warm-up; these candles are excluded from reported P&L.
    start_ms = test_start_ms - warmup_days * TIMEFRAME_MS["1d"]
    factories = exchange_factories or _exchange_factories()
    diagnostics: list[str] = []
    coverage: dict[str, float] = {}

    for provider_name, factory in factories:
        exchange = None
        try:
            exchange = factory()
            frames: dict[str, list[list[float]]] = {}
            provider_coverage: dict[str, float] = {}

            for timeframe in TIMEFRAMES:
                duration = TIMEFRAME_MS[timeframe]
                cursor = start_ms - (start_ms % duration)
                raw_rows: list[list[Any]] = []
                previous_last: int | None = None
                # 1095 days of 1H data needs at most 90 pages at a 300-row limit.
                max_pages = 200
                for _ in range(max_pages):
                    page = exchange.fetch_ohlcv(
                        pair,
                        timeframe=timeframe,
                        since=cursor,
                        limit=limit,
                    )
                    if not page:
                        break
                    page_sorted = sorted(page, key=lambda row: row[0])
                    raw_rows.extend(page_sorted)
                    last_timestamp = int(page_sorted[-1][0])
                    if previous_last is not None and last_timestamp <= previous_last:
                        break
                    previous_last = last_timestamp
                    next_cursor = last_timestamp + duration
                    if next_cursor <= cursor:
                        break
                    cursor = next_cursor
                    if last_timestamp + duration >= now_ms - duration:
                        break
                else:
                    raise RuntimeError(f"{timeframe}: se alcanzó el límite de páginas")

                candles = closed_ohlcv(raw_rows, timeframe, now_ms=now_ms)
                candles = [row for row in candles if row[0] >= start_ms]
                expected = max(1, int((days + warmup_days) * TIMEFRAME_MS["1d"] / duration))
                coverage_pct = min(100.0, len(candles) / expected * 100.0)
                provider_coverage[timeframe] = round(coverage_pct, 2)
                # Do not report a backtest as representative when too many bars
                # are missing. A 90% floor permits occasional venue maintenance.
                if coverage_pct < 90.0:
                    raise ValueError(
                        f"{timeframe}: cobertura {coverage_pct:.1f}% inferior al 90%"
                    )
                if not candles:
                    raise ValueError(f"{timeframe}: sin velas cerradas")
                latest_age = now_ms - int(candles[-1][0]) - duration
                max_age = MAX_DATA_AGE_MS[timeframe]
                if latest_age > max_age:
                    raise ValueError(f"{timeframe}: última vela cerrada desactualizada")
                frames[timeframe] = candles

            coverage = provider_coverage
            return frames, provider_name, pair, coverage
        except Exception as exc:
            diagnostics.append(f"{provider_name}: {type(exc).__name__} ({str(exc)[:180]})")
        finally:
            if exchange is not None:
                try:
                    exchange.close()
                except Exception:
                    pass

    raise RuntimeError(
        "No se pudo descargar un historial completo de un solo proveedor. "
        + "; ".join(diagnostics)
    )
