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

# Degrade market health only when orphaned client queries strictly exceed this threshold.
MARKET_ORPHAN_DEGRADED_THRESHOLD = _int_env(
    "MARKET_ORPHAN_DEGRADED_THRESHOLD", 0, 0
)
