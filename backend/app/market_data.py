from datetime import datetime, timezone, timedelta
import json
import logging
import os
import random
import re
import threading
import time
from typing import Any

import pandas as pd
from .universe import UNIVERSE
from .models import MarketSnapshot, AssetClass
from .crypto_market import fetch_crypto_frames, TIMEFRAME_MS
from .market_observability import record_provider_event, sanitize_log_text
from .market_usage import estimate_request_bytes, record_provider_request

def _last_num(series):
    try:
        x = series.dropna().iloc[-1]
        return float(x)
    except Exception:
        return None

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


_YAHOO_REQUEST_CONTEXT = threading.local()
_YAHOO_SESSION_LOCK = threading.RLock()


def _install_yahoo_traffic_hook(ticker) -> None:
    """Count yfinance HTTP calls at the shared session transport boundary."""
    try:
        session = ticker._data._session
    except Exception:
        return
    with _YAHOO_SESSION_LOCK:
        if getattr(session, "_toro_bravo_traffic_hook", False):
            return
        original_request = session.request

        def measured_request(method, url, *args, **kwargs):
            symbol = getattr(_YAHOO_REQUEST_CONTEXT, "current", None)
            if not symbol:
                return original_request(method, url, *args, **kwargs)
            headers = kwargs.get("headers")
            body = kwargs.get("data", kwargs.get("json"))
            request_bytes = estimate_request_bytes(method, url, headers, body)
            started = time.perf_counter()
            response_bytes = 0
            status = None
            success = False
            try:
                response = original_request(method, url, *args, **kwargs)
                status = getattr(response, "status_code", None)
                content = getattr(response, "content", None)
                if content is None:
                    content = getattr(response, "text", "")
                response_bytes = len(content if isinstance(content, bytes) else str(content).encode("utf-8"))
                success = status is None or int(status) < 400
                return response
            except Exception as exc:
                status = _extract_http_status(exc)
                raise
            finally:
                record_provider_request(
                    provider="Yahoo Finance",
                    symbol=symbol,
                    request_bytes_sent=request_bytes,
                    response_bytes_received=response_bytes,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    success=success,
                    http_status=status,
                )

        try:
            session.request = measured_request
            session._toro_bravo_traffic_hook = True
        except (AttributeError, TypeError):
            logging.getLogger("toro_bravo.market").warning(json.dumps({
                "event": "market_provider_traffic_hook_unavailable",
                "provider": "Yahoo Finance",
                "reason": "SESSION_DOES_NOT_ALLOW_REQUEST_WRAPPER",
            }, ensure_ascii=False))


def _yahoo_symbol_context(symbol: str):
    class _Context:
        def __enter__(self):
            self.previous = getattr(_YAHOO_REQUEST_CONTEXT, "current", None)
            _YAHOO_REQUEST_CONTEXT.current = symbol

        def __exit__(self, exc_type, exc, tb):
            _YAHOO_REQUEST_CONTEXT.current = self.previous

    return _Context()


def _fetch_snapshot_uncached(symbol: str) -> MarketSnapshot:
    """Fetch only the daily OHLCV data required by the quantitative indicators."""
    inst = next((x for x in UNIVERSE if x.symbol.upper() == symbol.upper()), None)
    if inst is None:
        raise ValueError(f"Símbolo no incluido en el universo: {symbol}")
    if inst.asset_class == AssetClass.CRYPTO:
        return _fetch_crypto_snapshot(inst)

    try:
        import yfinance as yf
    except ImportError as exc:
        raise RuntimeError("Falta instalar yfinance. Ejecuta: pip install -r requirements.txt") from exc

    ticker = yf.Ticker(inst.symbol)
    _install_yahoo_traffic_hook(ticker)
    start_date = (
        datetime.now(timezone.utc) - timedelta(days=YAHOO_HISTORY_LOOKBACK_DAYS)
    ).date().isoformat()
    with _yahoo_symbol_context(inst.symbol):
        hist = ticker.history(
            start=start_date,
            interval="1d",
            auto_adjust=True,
            timeout=YAHOO_REQUEST_TIMEOUT_SECONDS,
        )

    if hist is None or hist.empty or "Close" not in hist:
        raise RuntimeError(f"El proveedor no devolvió histórico para {symbol}")
    # 220 observations cover SMA200 plus a 20-bar buffer for other factors.
    hist = hist.tail(YAHOO_INDICATOR_BARS)
    if len(hist) < 200:
        raise RuntimeError(
            f"Histórico insuficiente para SMA200: {len(hist)} barras; se requieren 200."
        )

    close = hist["Close"].dropna()
    volume = hist["Volume"].dropna() if "Volume" in hist else pd.Series(dtype=float)
    price = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) > 1 else None
    ema20 = _last_num(close.ewm(span=20, adjust=False).mean())
    ema50 = _last_num(close.ewm(span=50, adjust=False).mean())
    sma200 = _last_num(close.rolling(200).mean())
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = _last_num(100 - (100 / (1 + rs)))
    if rsi is None and len(close) >= 15:
        rsi = 100.0
    relvol = None
    if len(volume) >= 21:
        avg = float(volume.iloc[-21:-1].mean())
        if avg > 0:
            relvol = float(volume.iloc[-1]) / avg
    atr_pct = None
    if all(column in hist.columns for column in ("High", "Low", "Close")) and len(hist) >= 15:
        true_range = pd.concat(
            [
                hist["High"] - hist["Low"],
                (hist["High"] - hist["Close"].shift()).abs(),
                (hist["Low"] - hist["Close"].shift()).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr = _last_num(true_range.rolling(14).mean())
        if atr is not None:
            atr_pct = atr / price * 100

    as_of = close.index[-1]
    if getattr(as_of, "tzinfo", None) is None:
        as_of = as_of.tz_localize("UTC")
    else:
        as_of = as_of.tz_convert("UTC")

    # Fundamentals are deliberately excluded from the scan path. They are
    # fetched only through fetch_fundamentals(), with an independent 24-hour cache.
    return MarketSnapshot(
        symbol=inst.symbol,
        name=inst.name,
        asset_class=inst.asset_class,
        exchange=inst.exchange,
        currency=inst.currency,
        price=price,
        previous_close=prev,
        change_pct=((price / prev) - 1) * 100 if prev else None,
        ema20=ema20,
        ema50=ema50,
        sma200=sma200,
        rsi14=rsi,
        relative_volume=relvol,
        atr_pct=atr_pct,
        revenue_growth=None,
        roe=None,
        roic=None,
        fcf_yield=None,
        pe=None,
        market_cap=None,
        provider="Yahoo Finance via yfinance",
        as_of=as_of.to_pydatetime(),
        is_demo=False,
    )


_FUNDAMENTALS_TTL_SECONDS = max(
    3600.0, float(os.getenv("MARKET_FUNDAMENTALS_TTL_SECONDS", "86400"))
)
_fundamentals_lock = threading.RLock()
_fundamentals_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def clear_fundamentals_cache() -> None:
    with _fundamentals_lock:
        _fundamentals_cache.clear()


def fetch_fundamentals(symbol: str) -> dict[str, Any]:
    """Explicit, lazy Yahoo fundamentals request with a long independent TTL."""
    inst = next((x for x in UNIVERSE if x.symbol.upper() == symbol.upper()), None)
    if inst is None:
        raise ValueError(f"Símbolo no incluido en el universo: {symbol}")
    if inst.asset_class == AssetClass.CRYPTO:
        raise ValueError("Fundamentals Yahoo no están disponibles para este activo cripto.")
    cache_key = inst.symbol.upper()
    now = time.monotonic()
    with _fundamentals_lock:
        cached = _fundamentals_cache.get(cache_key)
    if cached and now - cached[0] < _FUNDAMENTALS_TTL_SECONDS:
        return {**cached[1], "cache_hit": True}

    import yfinance as yf

    ticker = yf.Ticker(inst.symbol)
    _install_yahoo_traffic_hook(ticker)
    with _yahoo_symbol_context(inst.symbol):
        info = ticker.get_info() or {}

    def value(key):
        raw = info.get(key)
        try:
            return float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    result = {
        "symbol": inst.symbol,
        "name": info.get("shortName") or inst.name,
        "currency": info.get("currency") or inst.currency,
        "market_cap": value("marketCap"),
        "pe": value("trailingPE"),
        "roe": value("returnOnEquity"),
        "roic": value("returnOnAssets"),
        "revenue_growth": value("revenueGrowth"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "cache_hit": False,
    }
    with _fundamentals_lock:
        _fundamentals_cache[cache_key] = (time.monotonic(), result)
    return result


YAHOO_REQUEST_TIMEOUT_SECONDS = max(
    1.0, float(os.getenv("YAHOO_REQUEST_TIMEOUT_SECONDS", "12"))
)
YAHOO_HISTORY_LOOKBACK_DAYS = max(
    300, int(os.getenv("YAHOO_HISTORY_LOOKBACK_DAYS", "330"))
)
YAHOO_INDICATOR_BARS = max(
    200, int(os.getenv("YAHOO_INDICATOR_BARS", "220"))
)


# In-process snapshot cache. Stale entries are served while one background
# refresh runs, but a refresh is scheduled only by an explicit scanner request.
_CACHE_TTL_SECONDS = max(0.0, float(os.getenv("MARKET_CACHE_TTL_SECONDS", "180")))
_CACHE_TTL_BY_HORIZON_SECONDS = {
    "SWING": max(60.0, float(os.getenv("MARKET_CACHE_TTL_SWING_SECONDS", "300"))),
    "MEDIUM": max(60.0, float(os.getenv("MARKET_CACHE_TTL_MEDIUM_SECONDS", "1800"))),
    "LONG": max(60.0, float(os.getenv("MARKET_CACHE_TTL_LONG_SECONDS", "14400"))),
}
YAHOO_REQUEST_TIMEOUT_SECONDS = max(1.0, float(os.getenv("YAHOO_REQUEST_TIMEOUT_SECONDS", "12")))
YAHOO_HISTORY_LOOKBACK_DAYS = max(300, int(os.getenv("YAHOO_HISTORY_LOOKBACK_DAYS", "330")))
YAHOO_INDICATOR_BARS = max(200, int(os.getenv("YAHOO_INDICATOR_BARS", "220")))
_FETCH_RETRY_ATTEMPTS = max(1, int(os.getenv("MARKET_FETCH_RETRY_ATTEMPTS", "2")))
_FETCH_RETRY_BASE_SECONDS = max(0.0, float(os.getenv("MARKET_FETCH_RETRY_BASE_SECONDS", "0.35")))
_cache_lock = threading.RLock()
_snapshot_cache: dict[str, tuple[float, MarketSnapshot]] = {}
_snapshot_refreshing: set[str] = set()


def clear_snapshot_cache() -> None:
    """Clear the process-local cache (also used by deterministic tests)."""
    with _cache_lock:
        _snapshot_cache.clear()
        _snapshot_refreshing.clear()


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


def _cache_ttl_for_horizon(horizon: str) -> float:
    return _CACHE_TTL_BY_HORIZON_SECONDS.get(str(horizon).upper(), _CACHE_TTL_BY_HORIZON_SECONDS["MEDIUM"])


def snapshot_cache_state(symbol: str, horizon: str = "MEDIUM") -> dict[str, Any]:
    cache_key = symbol.strip().upper()
    with _cache_lock:
        cached = _snapshot_cache.get(cache_key)
        refreshing = cache_key in _snapshot_refreshing
    if not cached:
        return {"cache_state": "MISS", "cache_age_seconds": None, "refreshing": False}
    age = max(0.0, time.monotonic() - cached[0])
    stale = age >= _cache_ttl_for_horizon(horizon)
    return {
        "cache_state": "STALE" if stale else "FRESH",
        "cache_age_seconds": round(age, 1),
        "refreshing": refreshing,
    }


def _refresh_snapshot_background(cache_key: str) -> None:
    started = time.perf_counter()
    try:
        snapshot = _fetch_snapshot_uncached(cache_key)
        with _cache_lock:
            _snapshot_cache[cache_key] = (time.monotonic(), snapshot)
        record_provider_event(
            provider=_cache_provider(snapshot),
            symbol=cache_key,
            latency_ms=(time.perf_counter() - started) * 1000,
            success=True,
            as_of=snapshot.as_of,
        )
    except Exception as exc:
        record_provider_event(
            provider=_provider_for_symbol(cache_key),
            symbol=cache_key,
            latency_ms=(time.perf_counter() - started) * 1000,
            success=False,
            error=f"{type(exc).__name__}: {str(exc)[:240]}",
            http_status=_extract_http_status(exc),
        )
    finally:
        with _cache_lock:
            _snapshot_refreshing.discard(cache_key)


def _schedule_snapshot_refresh(cache_key: str) -> None:
    with _cache_lock:
        if cache_key in _snapshot_refreshing:
            return
        _snapshot_refreshing.add(cache_key)
    worker = threading.Thread(
        target=_refresh_snapshot_background,
        args=(cache_key,),
        name=f"market-refresh-{cache_key}",
        daemon=True,
    )
    worker.start()


def fetch_snapshot(symbol: str, horizon: str = "MEDIUM") -> MarketSnapshot:
    """Fetch an on-demand snapshot with horizon TTL and stale-while-revalidate."""
    cache_key = symbol.strip().upper()
    now = time.monotonic()
    ttl = _cache_ttl_for_horizon(horizon)
    with _cache_lock:
        cached = _snapshot_cache.get(cache_key)
    if cached:
        age = max(0.0, now - cached[0])
        snapshot = cached[1]
        if age < ttl:
            record_provider_event(
                provider=_cache_provider(snapshot),
                symbol=cache_key,
                latency_ms=0,
                success=True,
                as_of=snapshot.as_of,
                cache_hit=True,
            )
            return snapshot
        # The explicit scan request receives stale-but-last-valid data now;
        # at most one background provider refresh is started for this symbol.
        _schedule_snapshot_refresh(cache_key)
        record_provider_event(
            provider=_cache_provider(snapshot),
            symbol=cache_key,
            latency_ms=0,
            success=True,
            as_of=snapshot.as_of,
            cache_hit=True,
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
            with _cache_lock:
                _snapshot_cache[cache_key] = (time.monotonic(), snapshot)
            record_provider_event(
                provider=_cache_provider(snapshot),
                symbol=cache_key,
                latency_ms=latency_ms,
                success=True,
                as_of=snapshot.as_of,
            )
            return snapshot
        except Exception as exc:
            last_error = exc
            latency_ms = (time.perf_counter() - started) * 1000
            http_status = _extract_http_status(exc)
            if provider_hint != "Binance":
                record_provider_event(
                    provider=provider_hint,
                    symbol=cache_key,
                    latency_ms=latency_ms,
                    success=False,
                    error=f"{type(exc).__name__}: {str(exc)[:240]}",
                    http_status=http_status,
                )
            else:
                logger.warning(json.dumps({
                    "event": "market_provider_chain_error",
                    "provider": "CCXT public fallback chain",
                    "symbol": cache_key,
                    "latency_ms": round(latency_ms, 2),
                    "http_status": http_status,
                    "error": sanitize_log_text(f"{type(exc).__name__}: {str(exc)[:240]}"),
                    "attempt": attempt,
                }, ensure_ascii=False))
            if attempt < _FETCH_RETRY_ATTEMPTS:
                delay = _FETCH_RETRY_BASE_SECONDS * (2 ** (attempt - 1)) * random.uniform(0.8, 1.2)
                time.sleep(delay)

    assert last_error is not None
    raise last_error
