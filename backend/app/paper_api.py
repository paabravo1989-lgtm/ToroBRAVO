"""Authenticated private paper-trading API routes."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from .market_data import fetch_snapshot
from .paper_store import (
    PaperPrincipal,
    PaperStoreError,
    add_cash,
    execute_order,
    get_account_state,
    public_account_payload,
    verify_access_token,
)

router = APIRouter()


class CapitalIn(BaseModel):
    amount: float = Field(gt=0, le=1_000_000_000)
    currency: str = Field(default="MXN", min_length=3, max_length=3)
    note: str = Field(default="Capital inicial simulado", max_length=200)


class PrivatePaperOrderIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    side: str = Field(pattern="^(BUY|SELL|buy|sell)$")
    quantity: float = Field(gt=0, le=1_000_000_000)
    note: str = Field(default="", max_length=200)


def _principal(authorization: str | None) -> PaperPrincipal:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Inicia sesión para consultar tu portafolio privado.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="La sesión no contiene un token válido.")
    try:
        return verify_access_token(token)
    except PaperStoreError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _enabled() -> None:
    required = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "PAPER_ALLOWED_USER_ID")
    configured = all(os.getenv(key, "").strip() for key in required)
    if os.getenv("PAPER_TRADING_ENABLED", "false").lower() != "true" or not configured:
        raise HTTPException(
            status_code=403,
            detail="Paper trading permanece deshabilitado hasta completar la configuración privada de Render.",
        )


def _store_error(exc: PaperStoreError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/paper/account")
def paper_account(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _enabled()
    principal = _principal(authorization)
    try:
        return public_account_payload(get_account_state(principal))
    except PaperStoreError as exc:
        raise _store_error(exc) from exc


@router.post("/paper/account/capital")
def paper_capital(
    data: CapitalIn,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _enabled()
    principal = _principal(authorization)
    currency = data.currency.upper()
    if currency not in {"MXN", "USD", "USDT"}:
        raise HTTPException(status_code=422, detail="La moneda debe ser MXN, USD o USDT.")
    try:
        state = add_cash(principal, data.amount, currency, data.note)
        return public_account_payload(state)
    except PaperStoreError as exc:
        raise _store_error(exc) from exc


@router.post("/paper/orders")
def paper_order(
    order: PrivatePaperOrderIn,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _enabled()
    principal = _principal(authorization)
    try:
        snapshot = fetch_snapshot(order.symbol)
        if snapshot.is_demo:
            raise HTTPException(status_code=422, detail="No se permiten órdenes sobre precios de demostración.")
        now = datetime.now(timezone.utc)
        as_of = snapshot.as_of
        if as_of.tzinfo is None:
            as_of = as_of.replace(tzinfo=timezone.utc)
        if as_of < now - timedelta(days=5) or as_of > now + timedelta(minutes=5):
            raise HTTPException(status_code=422, detail="La cotización está desactualizada o tiene una fecha inválida.")
        if snapshot.currency not in {"MXN", "USD", "USDT"}:
            raise HTTPException(
                status_code=422,
                detail=f"Moneda de cotización no soportada por el ledger: {snapshot.currency}.",
            )
        result, state = execute_order(
            principal,
            symbol=snapshot.symbol,
            side=order.side,
            quantity=order.quantity,
            reference_price=snapshot.price,
            currency=snapshot.currency,
            provider=snapshot.provider,
            market_as_of=as_of.isoformat(),
            note=order.note,
        )
        return {"order": result, **public_account_payload(state)}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PaperStoreError as exc:
        raise _store_error(exc) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo validar el precio de mercado: {type(exc).__name__}.",
        ) from exc
