import asyncio
import os
import re
import threading
import time
from datetime import datetime, timezone, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .models import AssetClass, Horizon, PaperOrderIn
from .universe import UNIVERSE
from .market_data import fetch_snapshot
from .scoring import score_snapshot
from .crypto_market import fetch_crypto_frames, fetch_crypto_history, crypto_provider_status
from .crypto_backtesting import BacktestConfig, run_crypto_backtest
from .crypto_validation import run_crypto_walk_forward
from .crypto_strategy import analyze_crypto_frames
from .market_observability import market_health, record_provider_event, query_tracker
from .market_timeouts import worst_case_snapshot_client_budget_seconds
from .build_info import BUILD_DATE
from .paper_store import PaperStoreError, verify_access_token

app=FastAPI(title="TORO BRAVO API",version="1.0.0",
 description="Investment research and simulated paper trading. No live broker execution.")

origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "*").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def enforce_private_dashboard_api(request, call_next):
    """When private paper mode is enabled, protect market/research APIs too.

    Render liveness and provider configuration stay public for health checks.
    Paper endpoints perform their own auth; OPTIONS is left to CORS middleware.
    """
    public_paths = {"/health", "/health/api", "/health/market", "/market/providers"}
    path = request.url.path
    if (
        not paper_writes_enabled()
        or request.method == "OPTIONS"
        or path in public_paths
        or path.startswith("/paper/")
    ):
        return await call_next(request)

    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer ") or not authorization[7:].strip():
        return JSONResponse(
            {"detail": "Inicia sesión para acceder a TORO BRAVO privado."},
            status_code=401,
        )
    try:
        verify_access_token(authorization[7:].strip())
    except PaperStoreError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)
    return await call_next(request)


def paper_writes_enabled() -> bool:
    required = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "PAPER_ALLOWED_USER_ID")
    return (
        os.getenv("PAPER_TRADING_ENABLED", "false").lower() == "true"
        and all(os.getenv(key, "").strip() for key in required)
    )

def _api_health() -> dict:
    return {
        "status": "OK",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "version": "1.0.0",
        "build": {"commit": os.getenv("RENDER_GIT_COMMIT", "unknown")[:7], "built_at": BUILD_DATE},
        "mode": "paper_only",
        "real_execution": False,
        "paper_trading_enabled": paper_writes_enabled(),
    }


@app.get("/health/api")
def health_api():
    """Liveness only: confirms that the API process can answer requests."""
    return _api_health()


@app.get("/health/market")
def health_market():
    """Provider health based on observed validated data, not API process liveness."""
    return market_health()


@app.get("/health")
def health():
    api = _api_health()
    market = market_health()
    status = "OK" if api["status"] == "OK" and market["status"] == "OK" else (
        "CAIDO" if market["status"] == "CAIDO" else "DEGRADADO"
    )
    return {
        "status": status,
        "project": "TORO BRAVO",
        "api": api,
        "market": market,
        "paper_trading_enabled": paper_writes_enabled(),
        "crypto_market_primary_provider": "Binance",
        "crypto_market_authentication_required": False,
    }

@app.get("/universe")
def universe(asset_class: AssetClass|None=None):
    items=UNIVERSE if asset_class is None else [x for x in UNIVERSE if x.asset_class==asset_class]
    return {"count":len(items),"items":items}

@app.get("/market/providers")
def market_providers():
    """Describe configured public market-data sources; no private account access."""
    return {
        "crypto": crypto_provider_status(),
        "equities_etfs_mexico": {
            "primary_provider": "Yahoo Finance via yfinance",
            "note": "The Binance provider is used for cryptoassets only.",
        },
    }


@app.get("/market/quote/{symbol}")
def quote(symbol:str):
    try: return fetch_snapshot(symbol)
    except Exception as e: raise HTTPException(status_code=502,detail=f"Fallo de proveedor para {symbol}: {e}")

SCAN_MAX_CONCURRENCY = max(1, int(os.getenv("SCAN_MAX_CONCURRENCY", "6")))
SCAN_ASSET_TIMEOUT_SECONDS = max(1.0, float(os.getenv("SCAN_ASSET_TIMEOUT_SECONDS", "15")))
_GLOBAL_SCAN_SEMAPHORE = threading.BoundedSemaphore(SCAN_MAX_CONCURRENCY)
CLIENT_SNAPSHOT_WORST_CASE_SECONDS = worst_case_snapshot_client_budget_seconds()
if CLIENT_SNAPSHOT_WORST_CASE_SECONDS >= SCAN_ASSET_TIMEOUT_SECONDS:
    raise RuntimeError(
        "El presupuesto de timeouts de cliente/reintentos "
        f"({CLIENT_SNAPSHOT_WORST_CASE_SECONDS:.2f}s) debe ser menor que "
        f"SCAN_ASSET_TIMEOUT_SECONDS ({SCAN_ASSET_TIMEOUT_SECONDS:.2f}s)."
    )


def _http_status_from_error(exc: Exception) -> int | None:
    for candidate in (
        getattr(exc, "status_code", None),
        getattr(exc, "http_status", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        try:
            status = int(candidate)
            if 100 <= status <= 599:
                return status
        except (TypeError, ValueError):
            pass
    match = re.search(r"(?:HTTP(?:Error)?\s*|status(?:_code)?[=: ]+|(?:GET|POST|PUT|DELETE)\s+\S+\s+)([1-5]\d\d)\b", str(exc), re.IGNORECASE)
    return int(match.group(1)) if match else None


@app.get("/scan")
async def scan(horizon: Horizon = Horizon.MEDIUM, asset_class: AssetClass | None = None,
               symbols: str | None = Query(default=None, description="Símbolos separados por coma")):
    instruments = UNIVERSE if asset_class is None else [x for x in UNIVERSE if x.asset_class == asset_class]
    if symbols:
        wanted = {x.strip().upper() for x in symbols.split(",") if x.strip()}
        instruments = [x for x in instruments if x.symbol.upper() in wanted]

    semaphore = asyncio.Semaphore(SCAN_MAX_CONCURRENCY)

    async def fetch_one(inst):
        async with semaphore:
            started = time.perf_counter()
            provider_hint = "Binance" if inst.asset_class == AssetClass.CRYPTO else "Yahoo Finance"
            query_handle = query_tracker.create(provider_hint, inst.symbol)
            try:
                def fetch_limited():
                    # The semaphore is held until the client-level timeout makes
                    # the blocking worker finish naturally.
                    acquired = _GLOBAL_SCAN_SEMAPHORE.acquire(timeout=SCAN_ASSET_TIMEOUT_SECONDS)
                    if not acquired:
                        raise TimeoutError("Timeout esperando un cupo de consulta del scanner")
                    try:
                        if not query_tracker.start(query_handle):
                            raise TimeoutError("Consulta cancelada antes de iniciar el proveedor")
                        return fetch_snapshot(inst.symbol)
                    finally:
                        query_tracker.finish(query_handle)
                        _GLOBAL_SCAN_SEMAPHORE.release()

                snapshot = await asyncio.wait_for(
                    asyncio.to_thread(fetch_limited),
                    timeout=SCAN_ASSET_TIMEOUT_SECONDS,
                )
                return score_snapshot(snapshot, horizon), None, snapshot.as_of
            except asyncio.TimeoutError:
                query_tracker.mark_timeout(query_handle)
                latency_ms = (time.perf_counter() - started) * 1000
                message = (
                    f"Timeout de cliente o scanner; presupuesto exterior "
                    f"{SCAN_ASSET_TIMEOUT_SECONDS:g} segundos"
                )
                record_provider_event(
                    provider=provider_hint, symbol=inst.symbol, latency_ms=latency_ms,
                    success=False, error=message,
                )
                return None, {
                    "symbol": inst.symbol, "provider": provider_hint,
                    "latency_ms": round(latency_ms, 2), "http_status": None,
                    "error": message, "error_type": "TimeoutError",
                }, None
            except Exception as exc:
                latency_ms = (time.perf_counter() - started) * 1000
                return None, {
                    "symbol": inst.symbol, "provider": provider_hint,
                    "latency_ms": round(latency_ms, 2),
                    "http_status": _http_status_from_error(exc),
                    "error": str(exc)[:300], "error_type": type(exc).__name__,
                }, None

    outcomes = await asyncio.gather(*(fetch_one(inst) for inst in instruments))
    results = [item for item, error, _ in outcomes if item is not None]
    errors = [error for _, error, _ in outcomes if error is not None]
    data_timestamps = [as_of for _, error, as_of in outcomes if error is None and as_of is not None]
    results.sort(key=lambda item: item.score, reverse=True)

    if not results and errors:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PROVIDER_UNAVAILABLE",
                "status": "PROVEEDOR_NO_DISPONIBLE",
                "message": "No se pudo obtener ningún activo. Revisa los errores por símbolo y el estado de proveedores.",
                "selected_count": len(instruments),
                "successful_count": 0,
                "errors": errors,
                "market_health": market_health(),
            },
        )

    opportunity_count = sum(1 for item in results if item.decision == "REVISAR")
    if errors:
        scan_status = "PARCIAL"
        message = "Datos parciales: algunos activos no pudieron consultarse."
    elif not opportunity_count:
        scan_status = "SIN_OPORTUNIDADES"
        message = "Datos disponibles; ningún activo superó los criterios de revisión."
    else:
        scan_status = "COMPLETO"
        message = "Escaneo completado con datos válidos."

    return {
        "status": scan_status,
        "message": message,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "last_data_timestamp": max(data_timestamps).isoformat() if data_timestamps else None,
        "selected_count": len(instruments),
        "successful_count": len(results),
        "count": len(results),
        "opportunity_count": opportunity_count,
        "items": results,
        "errors": errors,
        "provider_notice": "Acciones, ETFs y México: Yahoo Finance. Cripto: Binance Spot público con fallback OKX y Bybit.",
    }

CRYPTO_SIGNAL_SYMBOLS = ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD")

@app.get("/crypto/signal/{symbol}")
def crypto_signal(
    symbol: str,
    capital: float = Query(default=10_000.0, gt=0, le=1_000_000_000),
    risk_pct: float = Query(default=1.0, ge=0.1, le=2.0),
):
    """Return LONG/SHORT/WAIT analysis. This endpoint never places orders."""
    try:
        frames, provider, pair = fetch_crypto_frames(symbol)
        return analyze_crypto_frames(
            symbol=symbol,
            frames=frames,
            provider=provider,
            pair=pair,
            capital=capital,
            risk_pct=risk_pct,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Crypto signal unavailable: {type(e).__name__}")


@app.get("/crypto/signals")
def crypto_signals(
    capital: float = Query(default=10_000.0, gt=0, le=1_000_000_000),
    risk_pct: float = Query(default=1.0, ge=0.1, le=2.0),
):
    """Scan the supported crypto universe without executing any orders."""
    items, errors = [], []
    for symbol in CRYPTO_SIGNAL_SYMBOLS:
        try:
            frames, provider, pair = fetch_crypto_frames(symbol)
            items.append(
                analyze_crypto_frames(
                    symbol=symbol,
                    frames=frames,
                    provider=provider,
                    pair=pair,
                    capital=capital,
                    risk_pct=risk_pct,
                )
            )
        except Exception as e:
            errors.append({"symbol": symbol, "error": type(e).__name__, "detail": str(e)})
    items.sort(key=lambda item: item["signal_quality"], reverse=True)
    return {
        "count": len(items),
        "items": items,
        "errors": errors,
        "execution_mode": "ANALYTICAL_ONLY",
        "notice": "LONG/SHORT are research signals, not financial advice or automatic orders.",
    }


@app.get("/crypto/backtest/{symbol}")
def crypto_backtest(
    symbol: str,
    days: int = Query(default=365, ge=180, le=1095),
    capital: float = Query(default=10_000.0, gt=0, le=1_000_000_000),
    risk_pct: float = Query(default=1.0, ge=0.1, le=2.0),
    fee_pct: float = Query(default=0.10, ge=0, le=1),
    slippage_bps: float = Query(default=5.0, ge=0, le=100),
):
    """Run an on-demand historical simulation. This endpoint never places orders."""
    try:
        test_start_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - days * 86_400_000
        frames, provider, pair, coverage = fetch_crypto_history(symbol, days=days)
        config = BacktestConfig(
            starting_capital=capital,
            risk_pct=risk_pct,
            fee_pct=fee_pct,
            slippage_bps=slippage_bps,
        )
        result = run_crypto_backtest(symbol, frames, provider, pair, config, test_start_ms=test_start_ms)
        result["requested_days"] = days
        result["data_coverage_pct"] = coverage
        result["data_coverage_scope"] = "Periodo solicitado + 220 días de calentamiento EMA200 (excluidos del P&L)"
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Crypto backtest unavailable: {type(e).__name__}")



@app.get("/crypto/validation/{symbol}")
def crypto_validation(
    symbol: str,
    days: int = Query(default=1095, ge=730, le=1095),
    initial_window_days: int = Query(default=365, ge=180, le=730),
    test_window_days: int = Query(default=90, ge=30, le=180),
    capital: float = Query(default=10_000.0, gt=0, le=1_000_000_000),
    risk_pct: float = Query(default=1.0, ge=0.1, le=2.0),
    fee_pct: float = Query(default=0.10, ge=0, le=1),
    slippage_bps: float = Query(default=5.0, ge=0, le=100),
    simulations: int = Query(default=1000, ge=100, le=10_000),
    block_size: int = Query(default=3, ge=1, le=20),
):
    """Walk-forward validation plus block-bootstrap Monte Carlo. Research only."""
    try:
        evaluation_end_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        evaluation_start_ms = evaluation_end_ms - days * 86_400_000
        frames, provider, pair, coverage = fetch_crypto_history(symbol, days=days)
        config = BacktestConfig(
            starting_capital=capital,
            risk_pct=risk_pct,
            fee_pct=fee_pct,
            slippage_bps=slippage_bps,
        )
        result = run_crypto_walk_forward(
            symbol=symbol,
            frames=frames,
            provider=provider,
            pair=pair,
            config=config,
            evaluation_start_ms=evaluation_start_ms,
            evaluation_end_ms=evaluation_end_ms,
            initial_window_days=initial_window_days,
            test_window_days=test_window_days,
            monte_carlo_simulations=simulations,
            monte_carlo_block_size=block_size,
        )
        result["data_coverage_pct"] = coverage
        result["data_coverage_scope"] = "Periodo solicitado + 220 días de calentamiento EMA200"
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Crypto validation unavailable: {type(e).__name__}")




# Replace the legacy SQLite paper routes with authenticated Supabase-backed routes.
from .paper_api import router as private_paper_router
app.include_router(private_paper_router)
