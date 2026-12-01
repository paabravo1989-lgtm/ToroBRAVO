"""Market provider observability and last-valid-data registry.

This module deliberately contains no trading/backtesting logic.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import threading
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("toro_bravo.market")
logger.setLevel(logging.INFO)
if not logger.handlers:
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setLevel(logging.INFO)
    logger.addHandler(stdout_handler)
logger.propagate = False

_URL_CREDENTIALS_RE = re.compile(r"(?i)(https?://)[^\s/@:]+:[^\s/@]+@")
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:api[_-]?key|client[_-]?secret|secret|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|password|signature|jwt)=)[^&#\s]+"
)
_HEADER_SECRET_RE = re.compile(
    r"(?i)(\b(?:authorization|proxy-authorization|cookie|set-cookie)\b\s*[:=]\s*)(?:bearer\s+)?[^\r\n]+"
)
_BEARER_SECRET_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_ASSIGNMENT_SECRET_RE = re.compile(
    r"(?i)(\b(?:api[_-]?key|client[_-]?secret|secret|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|password|passwd|signature|jwt)\b\s*[:=]\s*)['\"]?[^& ,;\s'\"]+"
)


def sanitize_log_text(value: Any) -> str | None:
    """Redact credentials, authorization material, and sensitive URL parameters."""
    if value is None:
        return None
    text = str(value)
    text = _URL_CREDENTIALS_RE.sub(r"\1[REDACTED]@", text)
    text = _QUERY_SECRET_RE.sub(r"\1[REDACTED]", text)
    text = _HEADER_SECRET_RE.sub(r"\1[REDACTED]", text)
    text = _BEARER_SECRET_RE.sub("Bearer [REDACTED]", text)
    text = _ASSIGNMENT_SECRET_RE.sub(r"\1[REDACTED]", text)
    return text


PROVIDERS = ("Yahoo Finance", "Binance", "OKX", "Bybit")
MAX_AGE_SECONDS = {
    "Yahoo Finance": 5 * 24 * 60 * 60,
    "Binance": 2 * 24 * 60 * 60,
    "OKX": 2 * 24 * 60 * 60,
    "Bybit": 2 * 24 * 60 * 60,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def normalize_provider(provider: str | None) -> str:
    value = (provider or "").lower()
    if "yahoo" in value or "yfinance" in value:
        return "Yahoo Finance"
    for candidate in ("Binance", "OKX", "Bybit"):
        if candidate.lower() in value:
            return candidate
    return provider or "Unknown"


class ProviderRegistry:
    """Thread-safe process-local record of provider outcomes and valid data."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: dict[str, dict[str, Any]] = {}

    def reset(self) -> None:
        with self._lock:
            self._events.clear()

    def record(
        self,
        *,
        provider: str,
        symbol: str,
        latency_ms: float,
        success: bool,
        as_of: datetime | None = None,
        error: str | None = None,
        http_status: int | None = None,
        cache_hit: bool = False,
    ) -> None:
        provider_name = normalize_provider(provider)
        safe_provider = sanitize_log_text(provider_name) or "Unknown"
        safe_symbol = sanitize_log_text(symbol) or "Unknown"
        safe_error = sanitize_log_text(error)
        now = utc_now()
        with self._lock:
            item = self._events.setdefault(safe_provider, {
                "provider": provider_name,
                "last_valid_data_at": None,
                "last_success_at": None,
                "last_error_at": None,
                "last_error": None,
                "last_http_status": None,
                "last_symbol": None,
                "last_latency_ms": None,
                "success_count": 0,
                "error_count": 0,
                "last_upstream_outcome": None,
            })
            item["last_symbol"] = safe_symbol
            item["last_latency_ms"] = round(max(0.0, latency_ms), 2)
            if success:
                item["success_count"] += 1
                if as_of is not None:
                    if as_of.tzinfo is None:
                        as_of = as_of.replace(tzinfo=timezone.utc)
                    item["last_valid_data_at"] = as_iso(as_of)
                # Cache availability is not proof that the upstream provider recovered.
                if not cache_hit:
                    item["last_success_at"] = as_iso(now)
                    item["last_error"] = None
                    item["last_http_status"] = None
                    item["last_upstream_outcome"] = "success"
            else:
                item["error_count"] += 1
                item["last_error_at"] = as_iso(now)
                item["last_error"] = safe_error
                item["last_http_status"] = http_status
                item["last_upstream_outcome"] = "error"

        query_counts = query_tracker.snapshot()
        payload = {
            **query_counts,
            "event": "market_provider_result",
            "timestamp": as_iso(now),
            "provider": safe_provider,
            "symbol": safe_symbol,
            "latency_ms": round(max(0.0, latency_ms), 2),
            "success": success,
            "cache_hit": cache_hit,
            "http_status": http_status,
            "error": safe_error,
            "data_timestamp": as_iso(as_of),
        }
        logger.log(logging.INFO if success else logging.WARNING, json.dumps(payload, ensure_ascii=False, default=str))

    def snapshot(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or utc_now()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        with self._lock:
            events = {name: dict(value) for name, value in self._events.items()}

        providers: dict[str, dict[str, Any]] = {}
        for name in PROVIDERS:
            item = events.get(name)
            if item is None:
                providers[name] = {
                    "provider": name,
                    "status": "DEGRADADO",
                    "reason": "SIN_DATOS_VERIFICADOS_DESDE_ARRANQUE",
                    "last_valid_data_at": None,
                    "last_success_at": None,
                    "last_error_at": None,
                    "last_error": None,
                    "last_http_status": None,
                    "last_symbol": None,
                    "last_latency_ms": None,
                    "success_count": 0,
                    "error_count": 0,
                    "last_upstream_outcome": None,
                }
                continue

            last_valid = item.get("last_valid_data_at")
            last_valid_dt = None
            if last_valid:
                try:
                    last_valid_dt = datetime.fromisoformat(last_valid)
                except ValueError:
                    last_valid_dt = None
            last_error_at = item.get("last_error_at")
            reason = "DATOS_RECIENTES"
            if last_valid_dt is None:
                status = "CAIDO" if last_error_at else "DEGRADADO"
                reason = "SIN_DATOS_VALIDOS"
            else:
                age = max(0.0, (now - last_valid_dt).total_seconds())
                if age > MAX_AGE_SECONDS[name]:
                    status, reason = "CAIDO", "ULTIMO_DATO_DESACTUALIZADO"
                elif item.get("last_upstream_outcome") == "error":
                    status, reason = "DEGRADADO", "ERROR_RECIENTE_CON_ULTIMO_DATO_DISPONIBLE"
                else:
                    status = "OK"
            providers[name] = {
                **item,
                "status": status,
                "reason": reason,
                "data_age_seconds": (
                    round(max(0.0, (now - last_valid_dt).total_seconds()), 1)
                    if last_valid_dt else None
                ),
            }

        yahoo_status = providers["Yahoo Finance"]["status"]
        crypto_items = [providers[name] for name in ("Binance", "OKX", "Bybit")]
        primary_status = providers["Binance"]["status"]
        usable_fallback = any(x["status"] == "OK" for x in crypto_items[1:])
        if primary_status == "OK":
            crypto_status = "OK"
        elif usable_fallback:
            crypto_status = "DEGRADADO"
        elif all(x["status"] == "CAIDO" for x in crypto_items):
            crypto_status = "CAIDO"
        else:
            crypto_status = "DEGRADADO"

        if yahoo_status == "OK" and crypto_status == "OK":
            overall = "OK"
        elif yahoo_status == "CAIDO" and crypto_status == "CAIDO":
            overall = "CAIDO"
        else:
            overall = "DEGRADADO"

        return {
            "status": overall,
            "checked_at": as_iso(now),
            "markets": {
                "equities_etfs_mexico": {
                    "status": yahoo_status,
                    "primary_provider": "Yahoo Finance",
                    "last_valid_data_at": providers["Yahoo Finance"]["last_valid_data_at"],
                },
                "crypto": {
                    "status": crypto_status,
                    "primary_provider": "Binance",
                    "fallback_providers": ["OKX", "Bybit"],
                    "last_valid_data_at": max(
                        (x["last_valid_data_at"] for x in crypto_items if x["last_valid_data_at"]),
                        default=None,
                    ),
                },
            },
            "providers": providers,
        }


class QueryTracker:
    """Thread-safe counters for active provider workers and timed-out orphans."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._in_flight = 0
        self._orphaned = 0
        self._sequence = 0

    def reset(self) -> None:
        with self._lock:
            if self._in_flight or self._orphaned:
                raise RuntimeError("Cannot reset query tracker while provider workers are active")
            self._sequence = 0

    def create(self, provider: str, symbol: str) -> dict[str, Any]:
        with self._lock:
            self._sequence += 1
            return {
                "id": self._sequence,
                "provider": sanitize_log_text(provider) or "Unknown",
                "symbol": sanitize_log_text(symbol) or "Unknown",
                "started": False,
                "timed_out": False,
                "orphaned": False,
                "cancelled": False,
                "finished": False,
            }

    def _log(self, event: str, handle: dict[str, Any], level: int) -> None:
        payload = {
            "event": event,
            "timestamp": as_iso(utc_now()),
            "provider": handle["provider"],
            "symbol": handle["symbol"],
            "query_id": handle["id"],
            "in_flight_queries": self._in_flight,
            "orphaned_queries": self._orphaned,
        }
        logger.log(level, json.dumps(payload, ensure_ascii=False))

    def start(self, handle: dict[str, Any]) -> bool:
        with self._lock:
            if handle["cancelled"] or handle["finished"]:
                return False
            handle["started"] = True
            self._in_flight += 1
            self._log("market_query_started", handle, logging.INFO)
            return True

    def mark_timeout(self, handle: dict[str, Any]) -> None:
        with self._lock:
            if handle["finished"] or handle["timed_out"]:
                return
            handle["timed_out"] = True
            if handle["started"]:
                handle["orphaned"] = True
                self._orphaned += 1
                self._log("market_query_orphaned", handle, logging.WARNING)
            else:
                # The worker was still waiting for a semaphore slot. It must
                # not start a provider request after the HTTP waiter has left.
                handle["cancelled"] = True

    def finish(self, handle: dict[str, Any]) -> None:
        with self._lock:
            if handle["finished"]:
                return
            handle["finished"] = True
            if handle["started"]:
                self._in_flight = max(0, self._in_flight - 1)
            if handle["orphaned"]:
                self._orphaned = max(0, self._orphaned - 1)
                handle["orphaned"] = False
                self._log("market_query_orphan_recovered", handle, logging.INFO)
            elif handle["started"]:
                self._log("market_query_finished", handle, logging.INFO)

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "in_flight_queries": self._in_flight,
                "orphaned_queries": self._orphaned,
            }


query_tracker = QueryTracker()


registry = ProviderRegistry()


def record_provider_event(**kwargs: Any) -> None:
    registry.record(**kwargs)


def market_health() -> dict[str, Any]:
    from .market_timeouts import MARKET_ORPHAN_DEGRADED_THRESHOLD

    result = registry.snapshot()
    query_counts = query_tracker.snapshot()
    degraded_by_orphans = (
        query_counts["orphaned_queries"] > MARKET_ORPHAN_DEGRADED_THRESHOLD
    )
    result.update(query_counts)
    result["orphan_degraded_threshold"] = MARKET_ORPHAN_DEGRADED_THRESHOLD
    result["degraded_by_orphans"] = degraded_by_orphans
    if degraded_by_orphans:
        result["status"] = "DEGRADADO"
        result["reason"] = "CONSULTAS_HUERFANAS_SUPERAN_UMBRAL"
        result["message"] = (
            f"Hay {query_counts['orphaned_queries']} consultas proveedoras que "
            f"superaron su timeout y siguen ejecutándose; el umbral es "
            f"{MARKET_ORPHAN_DEGRADED_THRESHOLD}."
        )
    return result
