from datetime import datetime, timezone
import json
import logging
import os
import random
import re
import threading
import time

import pandas as pd
import requests
from .universe import UNIVERSE
from .models import MarketSnapshot, AssetClass
from .crypto_market import fetch_crypto_frames, TIMEFRAME_MS
from .market_observability import record_provider_event, sanitize_log_text
from .market_timeouts import (
    MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS,
    MARKET_FETCH_RETRY_ATTEMPTS,
    MARKET_FETCH_RETRY_BASE_SECONDS,
    YAHOO_REQUEST_TIMEOUT_SECONDS,
)

def _last_num(series):
    try:
        x = series.dropna().iloc[-1]
        return float(x)
    except Exception:
        return None


def _extract_fundamental_ratios(info: dict) -> dict[str, float | None]:
    """Map Yahoo Finance profitability ratios without conflating ROA and ROIC."""
    def ratio(key: str) -> float | None:
        value = info.get(key)
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    return {
        "revenue_growth": ratio("revenueGrowth"),
        "roe": ratio("returnOnEquity"),
        "roa": ratio("returnOnAssets"),
        "roic": ratio("returnOnInvestedCapital"),
    }

def _fetch_crypto_snapshot(inst) -> MarketSnapshot:
    """Build the crypto scanner snapshot from the configured public exchange source."""
    frames, provider, pair = fetch_crypto_frames(inst.symbol)
    candles = frames["1d"]
    hist = pd.DataFrame(
        candles,
        columns=["timestamp", "Open", "High", "Low", "Close", "Volume"],
    )
    close = hist["Close"].astype(float)
    high = hist["High"].astype(float)
    low = hist["Low"].astype(float)
    volume = hist["Volume"].astype(float)

    price = float(close.iloc[-1])
    previous_close = float(close.iloc[-2]) if len(close) > 1 else None
    ema20 = _last_num(close.ewm(span=20, adjust=False).mean())
    ema50 = _last_num(close.ewm(span=50, adjust=False).mean())
    sma200 = _last_num(close.rolling(200).mean())

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi14 = _last_num(100 - (100 / (1 + rs)))
    if rsi14 is None and len(close) >= 15:
        rsi14 = 100.0

    relative_volume = None
    if len(volume) >= 21:
        average_volume = float(volume.iloc[-21:-1].mean())
        if average_volume > 0:
            relative_volume = float(volume.iloc[-1]) / average_volume

    atr_pct = None
    if len(hist) >= 15:
        previous_close_series = close.shift(1)
        true_range = pd.concat(
            [
                high - low,
                (high - previous_close_series).abs(),
                (low - previous_close_series).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr = _last_num(true_range.rolling(14).mean())
        if atr is not None and price > 0:
            atr_pct = atr / price * 100

    last_closed_at_ms = int(hist["timestamp"].iloc[-1]) + TIMEFRAME_MS["1d"]
    as_of = datetime.fromtimestamp(last_closed_at_ms / 1000, tz=timezone.utc)
    provider_label = (
        "Binance Spot public API"
        if provider == "Binance"
        else f"{provider} Spot fallback (Binance unavailable)"
    )

    return MarketSnapshot(
        symbol=inst.symbol,
        name=inst.name,
        asset_class=inst.asset_class,
        exchange=f"{provider} Spot",
        currency="USDT",
        price=price,
        previous_close=previous_close,
        change_pct=((price / previous_close) - 1) * 100 if previous_close else None,
        ema20=ema20,
        ema50=ema50,
        sma200=sma200,
        rsi14=rsi14,
        relative_volume=relative_volume,
        atr_pct=atr_pct,
        revenue_growth=None,
        roe=None,
        roic=None,
        fcf_yield=None,
        pe=None,
        market_cap=None,
        provider=provider_label,
        as_of=as_of,
        is_demo=False,
    )


class _DeadlineRequestsSession(requests.Session):
    """requests-compatible yfinance session with a shared wall-clock budget."""

    def __init__(self, *, request_timeout_seconds: float, total_budget_seconds: float):
        super().__init__()
        self._request_timeout_seconds = max(0.05, request_timeout_seconds)
        self._deadline = time.monotonic() + max(0.1, total_budget_seconds)

    def request(self, method, url, **kwargs):
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout("Yahoo client attempt deadline exceeded")
        cap = min(self._request_timeout_seconds, remaining)
        requested = kwargs.get("timeout")
        if isinstance(requested, tuple):
            kwargs["timeout"] = tuple(
                min(float(value), cap) if value is not None else cap
                for value in requested
            )
        elif requested is None:
            kwargs["timeout"] = cap
        else:
            kwargs["timeout"] = min(float(requested), cap)
        return super().request(method, url, **kwargs)


def _fetch_yahoo_data(yf, symbol: str):
    """Fetch history and optional quote metadata under one bounded HTTP session.

    yfinance 1.7.0 exposes timeout on Ticker.history/download, but not on
    Ticker.get_info. Its internal timezone/cookie/info calls can also use
    larger defaults. The session caps every HTTP request and shares a single
    total budget across those calls.
    """
    with _DeadlineRequestsSession(
        request_timeout_seconds=YAHOO_REQUEST_TIMEOUT_SECONDS,
        total_budget_seconds=MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS,
    ) as session:
        ticker = yf.Ticker(symbol, session=session)
        history = ticker.history(
            period="1y",
            interval="1d",
            auto_adjust=True,
            timeout=YAHOO_REQUEST_TIMEOUT_SECONDS,
        )
        try:
            info = ticker.get_info() or {}
        except Exception as exc:
            logging.getLogger("toro_bravo.market").warning(json.dumps({
                "event": "market_provider_auxiliary_error",
                "provider": "Yahoo Finance",
                "symbol": symbol,
                "operation": "fundamentals",
                "error": sanitize_log_text(f"{type(exc).__name__}: {str(exc)[:240]}"),
                "http_status": _extract_http_status(exc),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }, ensure_ascii=False))
            info = {}
    return history, info


def _fetch_snapshot_uncached(symbol: str) -> MarketSnapshot:
    inst = next((x for x in UNIVERSE if x.symbol.upper() == symbol.upper()), None)
    if inst is None:
        raise ValueError(f"Símbolo no incluido en el universo: {symbol}")
    if inst.asset_class == AssetClass.CRYPTO:
        return _fetch_crypto_snapshot(inst)
    try:
        import yfinance as yf
    except ImportError as exc:
        raise RuntimeError('Falta instalar yfinance. Ejecuta: pip install -r requirements.txt') from exc
    hist, info = _fetch_yahoo_data(yf, inst.symbol)
    if hist is None or hist.empty or "Close" not in hist:
        raise RuntimeError(f"El proveedor no devolvió histórico para {symbol}")
    close = hist["Close"].dropna()
    volume = hist["Volume"].dropna() if "Volume" in hist else pd.Series(dtype=float)
    price = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) > 1 else None
    ema20 = _last_num(close.ewm(span=20, adjust=False).mean())
    ema50 = _last_num(close.ewm(span=50, adjust=False).mean())
    sma200 = _last_num(close.rolling(200).mean())
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = _last_num(100 - (100 / (1 + rs)))
    if rsi is None and len(close) >= 15:
        rsi = 100.0
    relvol = None
    if len(volume) >= 21:
        avg = float(volume.iloc[-21:-1].mean())
        if avg > 0: relvol = float(volume.iloc[-1]) / avg
    atr_pct = None
    if all(c in hist.columns for c in ["High","Low","Close"]) and len(hist) >= 15:
        tr = pd.concat([
            hist["High"] - hist["Low"],
            (hist["High"] - hist["Close"].shift()).abs(),
            (hist["Low"] - hist["Close"].shift()).abs()
        ], axis=1).max(axis=1)
        atr = _last_num(tr.rolling(14).mean())
        if atr is not None: atr_pct = atr / price * 100
    def ratio(key):
        v = info.get(key)
        try: return float(v) if v is not None else None
        except (TypeError, ValueError): return None
    fundamentals = _extract_fundamental_ratios(info)
    asof = close.index[-1]
    if getattr(asof, "tzinfo", None) is None:
        asof = asof.tz_localize("UTC")
    else:
        asof = asof.tz_convert("UTC")
    return MarketSnapshot(
        symbol=inst.symbol, name=info.get("shortName") or inst.name,
        asset_class=inst.asset_class, exchange=inst.exchange, currency=info.get("currency") or inst.currency,
        price=price, previous_close=prev,
        change_pct=((price/prev)-1)*100 if prev else None,
        ema20=ema20, ema50=ema50, sma200=sma200, rsi14=rsi,
        relative_volume=relvol, atr_pct=atr_pct,
        revenue_growth=fundamentals["revenue_growth"],
        roe=fundamentals["roe"],
        roa=fundamentals["roa"],
        roic=fundamentals["roic"],
        fcf_yield=None,
        pe=ratio("trailingPE"), market_cap=ratio("marketCap"),
        provider="Yahoo Finance via yfinance", as_of=asof.to_pydatetime(), is_demo=False
    )


# In-process TTL cache. Only validated successful snapshots enter this cache.
_CACHE_TTL_SECONDS = max(0.0, float(os.getenv("MARKET_CACHE_TTL_SECONDS", "180")))
_FETCH_RETRY_ATTEMPTS = MARKET_FETCH_RETRY_ATTEMPTS
_FETCH_RETRY_BASE_SECONDS = MARKET_FETCH_RETRY_BASE_SECONDS
_cache_lock = threading.RLock()
_snapshot_cache: dict[str, tuple[float, MarketSnapshot]] = {}


def clear_snapshot_cache() -> None:
    """Clear the process-local cache (also used by deterministic tests)."""
    with _cache_lock:
        _snapshot_cache.clear()


def _provider_for_symbol(symbol: str) -> str:
    inst = next((x for x in UNIVERSE if x.symbol.upper() == symbol.upper()), None)
    return "Binance" if inst and inst.asset_class == AssetClass.CRYPTO else "Yahoo Finance"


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


def _cache_provider(snapshot: MarketSnapshot) -> str:
    value = (snapshot.exchange or snapshot.provider or "").lower()
    provider_names = {"okx": "OKX", "bybit": "Bybit", "binance": "Binance", "yahoo": "Yahoo Finance"}
    for name, display_name in provider_names.items():
        if name in value:
            return display_name
    return _provider_for_symbol(snapshot.symbol)


def fetch_snapshot(symbol: str) -> MarketSnapshot:
    """Fetch a validated snapshot with TTL cache, bounded retries and telemetry."""
    cache_key = symbol.strip().upper()
    now = time.monotonic()
    with _cache_lock:
        cached = _snapshot_cache.get(cache_key)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        snapshot = cached[1]
        record_provider_event(
            provider=_cache_provider(snapshot), symbol=cache_key, latency_ms=0,
            success=True, as_of=snapshot.as_of, cache_hit=True,
        )
        return snapshot

    provider_hint = _provider_for_symbol(cache_key)
    last_error: Exception | None = None
    logger = logging.getLogger("toro_bravo.market")
    for attempt in range(1, _FETCH_RETRY_ATTEMPTS + 1):
        started = time.perf_counter()
        try:
            snapshot = _fetch_snapshot_uncached(cache_key)
            latency_ms = (time.perf_counter() - started) * 1000
            actual_provider = _cache_provider(snapshot)
            with _cache_lock:
                _snapshot_cache[cache_key] = (time.monotonic(), snapshot)
            record_provider_event(
                provider=actual_provider, symbol=cache_key, latency_ms=latency_ms,
                success=True, as_of=snapshot.as_of,
            )
            return snapshot
        except Exception as exc:
            last_error = exc
            latency_ms = (time.perf_counter() - started) * 1000
            http_status = _extract_http_status(exc)
            # Crypto provider-level attempts are logged by crypto_market.py; do
            # not misattribute a failed fallback chain to Binance alone.
            if provider_hint != "Binance":
                record_provider_event(
                    provider=provider_hint, symbol=cache_key, latency_ms=latency_ms,
                    success=False, error=f"{type(exc).__name__}: {str(exc)[:240]}",
                    http_status=http_status,
                )
            else:
                logger.warning(json.dumps({
                    "event": "market_provider_chain_error", "provider": "CCXT public fallback chain",
                    "symbol": cache_key, "latency_ms": round(latency_ms, 2),
                    "http_status": http_status, "error": sanitize_log_text(f"{type(exc).__name__}: {str(exc)[:240]}"),
                    "attempt": attempt,
                }, ensure_ascii=False))
            if attempt < _FETCH_RETRY_ATTEMPTS:
                delay = _FETCH_RETRY_BASE_SECONDS * (2 ** (attempt - 1)) * random.uniform(0.8, 1.2)
                time.sleep(delay)

    assert last_error is not None
    raise last_error
