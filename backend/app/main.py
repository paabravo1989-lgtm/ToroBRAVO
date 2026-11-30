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
    version="0.1.0",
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

exchange = ccxt.binance({"enableRateLimit": True, "timeout": 15000})
SUPPORTED_TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,20}/[A-Z0-9]{2,20}$")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "toro-bravo-api", "version": "0.1.0"}


def fetch_candles(symbol: str, timeframe: str, limit: int) -> list[list[Any]]:
    normalized_symbol = symbol.upper().strip()
    if not SYMBOL_PATTERN.fullmatch(normalized_symbol):
        raise HTTPException(status_code=422, detail="Invalid symbol. Use format BTC/USDT.")
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported timeframe. Choose one of: {', '.join(sorted(SUPPORTED_TIMEFRAMES))}.",
        )
    try:
        rows = exchange.fetch_ohlcv(normalized_symbol, timeframe=timeframe, limit=limit)
    except ccxt.BaseError as exc:
        raise HTTPException(status_code=502, detail=f"Market data provider error: {type(exc).__name__}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unexpected market data provider error.") from exc
    if not rows:
        raise HTTPException(status_code=502, detail="Market data provider returned no candles.")
    return rows


@app.get("/api/v1/market/ohlcv")
def get_ohlcv(
    symbol: str = Query(default="BTC/USDT", min_length=3, max_length=21),
    timeframe: str = Query(default="4h"),
    limit: int = Query(default=300, ge=1, le=1000),
) -> dict[str, Any]:
    rows = fetch_candles(symbol, timeframe, limit)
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
        "source": "Binance public market data via CCXT",
    }


@app.get("/api/v1/analysis")
def get_analysis(
    symbol: str = Query(default="BTC/USDT", min_length=3, max_length=21),
    timeframe: str = Query(default="4h"),
    limit: int = Query(default=300, ge=220, le=1000),
) -> dict[str, Any]:
    rows = fetch_candles(symbol, timeframe, limit)
    try:
        result = analyze_ohlcv(rows)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "symbol": symbol.upper().strip(),
        "timeframe": timeframe,
        "candles_used": len(rows),
        "latest_candle_timestamp": rows[-1][0],
        "source": "Binance public market data via CCXT",
        "analysis": result,
        "notice": "Heuristic technical score; not a probability, forecast, or investment advice.",
    }
