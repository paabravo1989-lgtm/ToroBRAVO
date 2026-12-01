"""Client-level market data timeout budgets.

The values are intentionally below the scanner's 15-second per-asset wait.
"""
from __future__ import annotations

import os


def _float_env(name: str, default: float, minimum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


def _int_env(name: str, default: int, minimum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


# One complete yfinance or CCXT provider-chain attempt, across all requests.
MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS = _float_env(
    "MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS", 5.75, 0.1
)

# yfinance history/download timeout is expressed in seconds.
YAHOO_REQUEST_TIMEOUT_SECONDS = _float_env(
    "YAHOO_REQUEST_TIMEOUT_SECONDS", 4.0, 0.05
)

# CCXT Exchange.timeout is expressed in milliseconds.
CCXT_REQUEST_TIMEOUT_MS = _int_env("CCXT_REQUEST_TIMEOUT_MS", 2500, 50)

MARKET_FETCH_RETRY_ATTEMPTS = _int_env("MARKET_FETCH_RETRY_ATTEMPTS", 2, 1)
MARKET_FETCH_RETRY_BASE_SECONDS = _float_env(
    "MARKET_FETCH_RETRY_BASE_SECONDS", 0.35, 0.0
)
# Small safety allowance for a CCXT throttle sleep that began just before the
# shared attempt deadline (observed max rateLimit among Binance/OKX/Bybit: 110 ms).
MARKET_CLIENT_ATTEMPT_OVERRUN_MARGIN_SECONDS = 0.5


def worst_case_snapshot_client_budget_seconds() -> float:
    """Two-level budget: client attempt deadlines, backoff and CCXT throttle margin."""
    attempts = MARKET_FETCH_RETRY_ATTEMPTS
    backoff = sum(
        MARKET_FETCH_RETRY_BASE_SECONDS * (2 ** index) * 1.2
        for index in range(max(0, attempts - 1))
    )
    return (
        attempts * (
            MARKET_CLIENT_ATTEMPT_TIMEOUT_SECONDS
            + MARKET_CLIENT_ATTEMPT_OVERRUN_MARGIN_SECONDS
        )
        + backoff
    )

# Degrade market health only when orphaned client queries strictly exceed this threshold.
MARKET_ORPHAN_DEGRADED_THRESHOLD = _int_env(
    "MARKET_ORPHAN_DEGRADED_THRESHOLD", 0, 0
)
