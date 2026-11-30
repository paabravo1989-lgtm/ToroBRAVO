import os
from datetime import datetime, timezone, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .models import AssetClass, Horizon, PaperOrderIn
from .universe import UNIVERSE
from .market_data import fetch_snapshot
from .scoring import score_snapshot
from .store import init_db, create_order, account, set_starting_cash
from .crypto_market import fetch_crypto_frames, fetch_crypto_history, crypto_provider_status
from .crypto_backtesting import BacktestConfig, run_crypto_backtest
from .crypto_validation import run_crypto_walk_forward
from .crypto_strategy import analyze_crypto_frames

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

@app.on_event("startup")
def startup(): init_db()

def paper_writes_enabled() -> bool:
    return os.getenv("PAPER_TRADING_ENABLED", "true").lower() == "true"

@app.get("/health")
def health():
    return {
        "status":"ok",
        "project":"TORO BRAVO",
        "version":"1.0.0",
        "mode":"paper_only",
        "real_execution":False,
        "paper_trading_enabled":paper_writes_enabled(),
        "crypto_market_primary_provider":"Binance",
        "crypto_market_authentication_required":False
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

@app.get("/scan")
def scan(horizon:Horizon=Horizon.MEDIUM,asset_class:AssetClass|None=None,
         symbols:str|None=Query(default=None,description="Símbolos separados por coma")):
    instruments=UNIVERSE if asset_class is None else [x for x in UNIVERSE if x.asset_class==asset_class]
    if symbols:
        wanted={x.strip().upper() for x in symbols.split(",")}
        instruments=[x for x in instruments if x.symbol.upper() in wanted]
    results=[]; errors=[]
    for inst in instruments:
        try:
            snap=fetch_snapshot(inst.symbol)
            results.append(score_snapshot(snap,horizon))
        except Exception as e:
            errors.append({"symbol":inst.symbol,"error":str(e)})
    results.sort(key=lambda x:x.score,reverse=True)
    return {"count":len(results),"items":results,"errors":errors,
            "provider_notice":"Yahoo Finance via yfinance; disponibilidad, retrasos y cobertura no garantizados."}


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


@app.get("/paper/account")
def paper_account(): return account()

class CapitalIn(BaseModel):
    amount:float=Field(gt=0)
    currency:str=Field(default="MXN",min_length=3,max_length=3)
@app.post("/paper/account/capital")
def paper_capital(data:CapitalIn):
    if not paper_writes_enabled():
        raise HTTPException(status_code=403,detail="Paper trading público deshabilitado hasta integrar autenticación y persistencia por usuario")
    try:return set_starting_cash(data.amount,data.currency)
    except ValueError as e:raise HTTPException(status_code=409,detail=str(e))

@app.post("/paper/orders")
def paper_order(order:PaperOrderIn):
    # Local paper simulation only until authenticated per-user persistence is deployed.
    if not paper_writes_enabled():
        raise HTTPException(status_code=403,detail="Paper trading público deshabilitado hasta integrar autenticación y persistencia por usuario")
    try:
        snap=fetch_snapshot(order.symbol)
        if snap.as_of < datetime.now(timezone.utc)-timedelta(days=5):
            raise ValueError("La última cotización disponible está demasiado desactualizada")
        return create_order(order.symbol,order.side,order.quantity,snap.price,snap.currency,order.note)
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e))
    except Exception as e:raise HTTPException(status_code=502,detail=f"No se pudo validar precio de mercado: {e}")
