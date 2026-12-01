"""Supabase Auth and PostgREST adapter for the private paper ledger.

Uses the caller's short-lived Supabase access token for every database RPC.
No service-role credential is accepted or required by this module.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import requests


class PaperStoreError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class PaperPrincipal:
    user_id: str
    access_token: str


def _config() -> tuple[str, str, str]:
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    publishable_key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
    allowed_user_id = os.getenv("PAPER_ALLOWED_USER_ID", "").strip()
    if not base_url or not publishable_key or not allowed_user_id:
        raise PaperStoreError(
            "Paper trading no está configurado: define SUPABASE_URL, "
            "SUPABASE_PUBLISHABLE_KEY y PAPER_ALLOWED_USER_ID en Render.",
            503,
        )
    return base_url, publishable_key, allowed_user_id


def verify_access_token(access_token: str) -> PaperPrincipal:
    """Ask Supabase Auth to validate the bearer token and enforce the sole owner."""
    base_url, publishable_key, allowed_user_id = _config()
    try:
        response = requests.get(
            f"{base_url}/auth/v1/user",
            headers={
                "apikey": publishable_key,
                "Authorization": f"Bearer {access_token}",
            },
            timeout=8,
        )
    except requests.RequestException as exc:
        raise PaperStoreError("No fue posible validar la sesión con Supabase Auth.", 503) from exc

    if response.status_code in (401, 403):
        raise PaperStoreError("La sesión de Supabase no es válida o ha expirado.", 401)
    if response.status_code != 200:
        raise PaperStoreError("Supabase Auth no pudo validar la sesión.", 503)

    try:
        user = response.json()
        user_id = str(user.get("id", ""))
    except (ValueError, AttributeError) as exc:
        raise PaperStoreError("Supabase Auth devolvió una respuesta inválida.", 503) from exc

    if not user_id:
        raise PaperStoreError("La sesión no contiene un identificador de usuario.", 401)
    if user_id != allowed_user_id:
        raise PaperStoreError("Esta cuenta no está autorizada para TORO BRAVO privado.", 403)
    return PaperPrincipal(user_id=user_id, access_token=access_token)


def _rpc(principal: PaperPrincipal, function: str, payload: dict[str, Any] | None = None) -> Any:
    base_url, publishable_key, _ = _config()
    try:
        response = requests.post(
            f"{base_url}/rest/v1/rpc/{function}",
            json=payload or {},
            headers={
                "apikey": publishable_key,
                "Authorization": f"Bearer {principal.access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=12,
        )
    except requests.RequestException as exc:
        raise PaperStoreError("No fue posible conectar con el ledger de Supabase.", 503) from exc

    if response.status_code in (401, 403):
        raise PaperStoreError(
            "Supabase rechazó el acceso al ledger. Verifica la sesión y el claim "
            "app_metadata.paper_trading_enabled=true de la cuenta autorizada.",
            403,
        )
    if response.status_code >= 500:
        raise PaperStoreError("El ledger de Supabase no está disponible temporalmente.", 503)
    if response.status_code >= 400:
        raise PaperStoreError(
            "Supabase rechazó la operación del ledger. Revisa moneda, capital y posición disponible.",
            422,
        )
    try:
        return response.json()
    except ValueError as exc:
        raise PaperStoreError("Supabase devolvió una respuesta inválida del ledger.", 502) from exc


def get_account_state(principal: PaperPrincipal) -> dict[str, Any]:
    result = _rpc(principal, "paper_get_account_state")
    if not isinstance(result, dict):
        raise PaperStoreError("El estado del ledger tiene un formato inválido.", 502)
    return result


def add_cash(
    principal: PaperPrincipal,
    amount: float,
    currency: str,
    note: str = "Capital inicial simulado",
) -> dict[str, Any]:
    _rpc(
        principal,
        "paper_add_cash",
        {
            "p_amount": amount,
            "p_currency": currency.upper(),
            "p_note": note,
        },
    )
    return get_account_state(principal)


def execute_order(
    principal: PaperPrincipal,
    *,
    symbol: str,
    side: str,
    quantity: float,
    reference_price: float,
    currency: str,
    provider: str,
    market_as_of: str,
    note: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    order = _rpc(
        principal,
        "paper_execute_order",
        {
            "p_symbol": symbol.upper(),
            "p_side": side.upper(),
            "p_quantity": quantity,
            "p_reference_price": reference_price,
            "p_currency": currency.upper(),
            "p_provider": provider,
            "p_market_as_of": market_as_of,
            "p_note": note,
        },
    )
    return order, get_account_state(principal)


def _build_positions(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    positions: dict[tuple[str, str], dict[str, Any]] = {}
    for order in sorted(orders, key=lambda item: item.get("created_at", "")):
        if order.get("status") != "SIMULATED":
            continue
        key = (str(order["symbol"]), str(order["currency"]))
        position = positions.setdefault(
            key,
            {"symbol": key[0], "currency": key[1], "quantity": 0.0, "cost": 0.0},
        )
        quantity = float(order["quantity"])
        gross = float(order["gross"])
        if order["side"] == "BUY":
            position["quantity"] += quantity
            position["cost"] += gross
        else:
            old_quantity = position["quantity"]
            average_cost = position["cost"] / old_quantity if old_quantity > 0 else 0.0
            position["quantity"] -= quantity
            position["cost"] = max(0.0, position["cost"] - average_cost * quantity)
            if position["quantity"] <= 1e-9:
                position["quantity"] = 0.0
                position["cost"] = 0.0

    result = []
    for position in positions.values():
        if position["quantity"] > 1e-9:
            position["average_cost"] = position["cost"] / position["quantity"]
            result.append(position)
    return sorted(result, key=lambda item: item["symbol"])


def public_account_payload(state: dict[str, Any]) -> dict[str, Any]:
    balances = state.get("cash_balances") or []
    orders = state.get("orders") or []
    funding_events = state.get("funding_events") or []
    mxn = next((item for item in balances if item.get("currency") == "MXN"), None)
    return {
        "account": state.get("account"),
        "cash_balances": balances,
        "starting_cash": float(mxn.get("initial_cash", 0)) if mxn else 0.0,
        "cash_ledger": float(mxn.get("available_cash", 0)) if mxn else 0.0,
        "account_currency": "MXN",
        "positions": _build_positions(orders),
        "orders": orders,
        "funding_events": funding_events,
    }
