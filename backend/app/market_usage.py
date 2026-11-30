"""In-process accounting of external market-provider traffic.

Counts service-initiated HTTP requests and estimates request bytes sent plus
response bytes received. This is not Render's billing meter; use Render
Service Metrics and Billing for authoritative usage.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import json
import logging
import threading
from typing import Any

from .market_observability import sanitize_log_text

logger = logging.getLogger("toro_bravo.market")
WINDOW_SECONDS = 3600.0
PROVIDERS = ("Yahoo Finance", "Binance", "OKX", "Bybit")


def _byte_length(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, bytearray):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8", errors="replace"))
    try:
        return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))
    except Exception:
        return len(str(value).encode("utf-8", errors="replace"))


def estimate_request_bytes(method: Any, url: Any, headers: Any = None, body: Any = None) -> int:
    """Approximate bytes submitted by the provider client (URL + headers + body)."""
    header_bytes = 0
    if isinstance(headers, dict):
        for key, value in headers.items():
            header_bytes += _byte_length(key) + _byte_length(value) + 4
    return _byte_length(method) + _byte_length(url) + header_bytes + _byte_length(body)


class ProviderTraffic:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: dict[str, deque[tuple[float, int, int]]] = {
            name: deque() for name in PROVIDERS
        }
        self._totals: dict[str, dict[str, int]] = {
            name: {
                "requests_total": 0,
                "request_bytes_sent_total": 0,
                "response_bytes_received_total": 0,
                "failed_requests_total": 0,
            }
            for name in PROVIDERS
        }

    def reset(self) -> None:
        with self._lock:
            for values in self._events.values():
                values.clear()
            for values in self._totals.values():
                for key in values:
                    values[key] = 0

    def record(
        self,
        *,
        provider: str,
        symbol: str,
        request_bytes_sent: int,
        response_bytes_received: int,
        latency_ms: float,
        success: bool,
        http_status: int | None = None,
    ) -> None:
        provider_name = next(
            (name for name in PROVIDERS if name.lower() in str(provider).lower()),
            str(provider or "Unknown"),
        )
        now = datetime.now(timezone.utc)
        monotonic_now = __import__("time").monotonic()
        request_bytes = max(0, int(request_bytes_sent or 0))
        response_bytes = max(0, int(response_bytes_received or 0))
        safe_symbol = sanitize_log_text(symbol) or "Unknown"
        with self._lock:
            events = self._events.setdefault(provider_name, deque())
            totals = self._totals.setdefault(provider_name, {
                "requests_total": 0,
                "request_bytes_sent_total": 0,
                "response_bytes_received_total": 0,
                "failed_requests_total": 0,
            })
            events.append((monotonic_now, request_bytes, response_bytes))
            totals["requests_total"] += 1
            totals["request_bytes_sent_total"] += request_bytes
            totals["response_bytes_received_total"] += response_bytes
            if not success:
                totals["failed_requests_total"] += 1
            self._prune(monotonic_now)

            rolling_requests = len(events)
            rolling_request_bytes = sum(item[1] for item in events)
            rolling_response_bytes = sum(item[2] for item in events)

        payload = {
            "event": "market_provider_traffic",
            "timestamp": now.isoformat(),
            "provider": provider_name,
            "symbol": safe_symbol,
            "request_count_last_hour": rolling_requests,
            "request_bytes_sent_last_hour": rolling_request_bytes,
            "response_bytes_received_last_hour": rolling_response_bytes,
            "request_bytes_sent": request_bytes,
            "response_bytes_received": response_bytes,
            "latency_ms": round(max(0.0, float(latency_ms)), 2),
            "success": bool(success),
            "http_status": http_status,
        }
        logger.info(json.dumps(payload, ensure_ascii=False))

    def _prune(self, now: float) -> None:
        cutoff = now - WINDOW_SECONDS
        for events in self._events.values():
            while events and events[0][0] < cutoff:
                events.popleft()

    def snapshot(self) -> dict[str, Any]:
        monotonic_now = __import__("time").monotonic()
        with self._lock:
            self._prune(monotonic_now)
            per_provider: dict[str, dict[str, int]] = {}
            for provider in PROVIDERS:
                events = self._events.get(provider, deque())
                totals = self._totals.get(provider, {})
                per_provider[provider] = {
                    **totals,
                    "request_count_last_hour": len(events),
                    "request_bytes_sent_last_hour": sum(item[1] for item in events),
                    "response_bytes_received_last_hour": sum(item[2] for item in events),
                }
        return {
            "window_seconds": int(WINDOW_SECONDS),
            "providers": per_provider,
            "totals_last_hour": {
                key: sum(item[key] for item in per_provider.values())
                for key in (
                    "request_count_last_hour",
                    "request_bytes_sent_last_hour",
                    "response_bytes_received_last_hour",
                )
            },
            "totals_lifetime": {
                key: sum(item[key] for item in per_provider.values())
                for key in (
                    "requests_total",
                    "request_bytes_sent_total",
                    "response_bytes_received_total",
                    "failed_requests_total",
                )
            },
        }


traffic = ProviderTraffic()


def record_provider_request(**kwargs: Any) -> None:
    traffic.record(**kwargs)


def provider_traffic() -> dict[str, Any]:
    return traffic.snapshot()
