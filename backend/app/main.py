from __future__ import annotations

import os
import re
from typing import Any

import ccxt
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .indicators import analyze_ohlcv

load_dotenv()

app = FastAPI(
    title="TORO BRAVO INTELLIGENCE API",
    description=(
        "Crypto market data and deterministic technical analysis. "
        "The score is a heuristic, not a probability or financial advice."
    ),
    version="0.1.1",
)

origins = [
    value.strip()
    for value in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if value.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

# Public spot-market adapters. No API keys or private trading permissions are used.
# Providers are tried in order; temporary outages or regional blocks do not stop
# the analysis if another public exchange can provide the same market candles.
market_exchanges = [
    ("Binance", ccxt.binance({"enableRateLimit": True, "timeout": 15000})),
    ("OKX", ccxt.okx({
        "enableRateLimit": True,
        "timeout": 15000,
        "options": {"defaultType": "spot"},
    })),
    ("Bybit", ccxt.bybit({
        "enableRateLimit": True,
        "timeout": 15000,
        "options": {"defaultType": "spot"},
    })),
]

SUPPORTED_TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,20}/[A-Z0-9]{2,20}$")


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "toro-bravo-api",
        "version": "0.1.1",
        "market_providers": [name for name, _ in market_exchanges],
    }


def fetch_candles(
    symbol: str, timeframe: str, limit: int
) -> tuple[list[list[Any]], str]:
    normalized_symbol = symbol.upper().strip()
    if not SYMBOL_PATTERN.fullmatch(normalized_symbol):
        raise HTTPException(status_code=422, detail="Invalid symbol. Use format BTC/USDT.")
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported timeframe. Choose one of: {', '.join(sorted(SUPPORTED_TIMEFRAMES))}.",
        )

    provider_errors: list[str] = []
    for provider_name, provider in market_exchanges:
        try:
            rows = provider.fetch_ohlcv(
                normalized_symbol,
                timeframe=timeframe,
                limit=limit,
            )
            if not rows:
                provider_errors.append(f"{provider_name}: empty response")
                continue

            # CCXT normalizes OHLCV to ascending chronological order across exchanges.
            return rows, f"{provider_name} public spot market data via CCXT"
        except ccxt.BaseError as exc:
            provider_errors.append(f"{provider_name}: {type(exc).__name__}")
        except Exception as exc:
            # Do not expose URLs, response bodies, or provider internals to clients.
            provider_errors.append(f"{provider_name}: {type(exc).__name__}")

    summary = "; ".join(provider_errors)
    raise HTTPException(
        status_code=502,
        detail=(
            "All public market-data providers failed. "
            "Please retry in a moment. Provider diagnostics: " + summary
        ),
    )


@app.get("/api/v1/market/ohlcv")
def get_ohlcv(
    symbol: str = Query(default="BTC/USDT", min_length=3, max_length=21),
    timeframe: str = Query(default="4h"),
    limit: int = Query(default=300, ge=1, le=1000),
) -> dict[str, Any]:
    rows, source = fetch_candles(symbol, timeframe, limit)
    return {
        "symbol": symbol.upper().strip(),
        "timeframe": timeframe,
        "count": len(rows),
        "latest_candle_timestamp": rows[-1][0],
        "candles": [
            {
                "timestamp": row[0],
                "open": row[1],
                "high": row[2],
                "low": row[3],
                "close": row[4],
                "volume": row[5],
            }
            for row in rows
        ],
        "source": source,
    }


@app.get("/api/v1/analysis")
def get_analysis(
    symbol: str = Query(default="BTC/USDT", min_length=3, max_length=21),
    timeframe: str = Query(default="4h"),
    limit: int = Query(default=300, ge=220, le=1000),
) -> dict[str, Any]:
    rows, source = fetch_candles(symbol, timeframe, limit)
    try:
        result = analyze_ohlcv(rows)
    except (ValueError, IndexError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid OHLCV data: {exc}") from exc
    return {
        "symbol": symbol.upper().strip(),
        "timeframe": timeframe,
        "candles_used": len(rows),
        "latest_candle_timestamp": rows[-1][0],
        "source": source,
        "analysis": result,
        "notice": "Heuristic technical score; not a probability, forecast, or investment advice.",
    }
