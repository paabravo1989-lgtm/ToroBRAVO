"""Public crypto OHLCV ingestion with exchange fallbacks.

Read-only market data only. This module never creates exchange orders and does
not accept API keys.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

import ccxt

TIMEFRAME_MS = {"1d": 86_400_000, "4h": 14_400_000, "1h": 3_600_000}
REQUIRED_CANDLES = {"1d": 220, "4h": 220, "1h": 80}
MAX_DATA_AGE_MS = {"1d": 2 * 86_400_000, "4h": 8 * 3_600_000, "1h": 2 * 3_600_000}
SUPPORTED_BASES = {"BTC", "ETH", "SOL", "XRP"}
TIMEFRAMES = ("1d", "4h", "1h")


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


def _exchange_factories() -> list[tuple[str, Callable[[], Any]]]:
    return [
        ("Binance", lambda: ccxt.binance({"enableRateLimit": True, "timeout": 15_000})),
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
        try:
            exchange = factory()
            frames: dict[str, list[list[float]]] = {}
            for timeframe in TIMEFRAMES:
                raw = exchange.fetch_ohlcv(pair, timeframe=timeframe, limit=300)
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
            return frames, provider_name, pair
        except Exception as exc:
            diagnostics.append(f"{provider_name}: {type(exc).__name__}")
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
