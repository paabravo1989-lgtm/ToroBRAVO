from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main, paper_api
from app.paper_store import PaperStoreError, PaperPrincipal


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("PAPER_ALLOWED_USER_ID", "owner-user-id")
    return TestClient(main.app)


def test_paper_account_requires_bearer_token(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    response = client.get("/paper/account")
    assert response.status_code == 401


def test_paper_account_rejects_non_allowlisted_user(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")

    def denied(_token):
        raise PaperStoreError("Esta cuenta no está autorizada.", 403)

    monkeypatch.setattr(paper_api, "verify_access_token", denied)
    response = client.get("/paper/account", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 403


def test_paper_account_returns_persistent_state_for_owner(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    monkeypatch.setattr(
        paper_api,
        "verify_access_token",
        lambda _token: PaperPrincipal("owner-user-id", "valid-access-token"),
    )
    monkeypatch.setattr(
        paper_api,
        "get_account_state",
        lambda _principal: {
            "account": {"id": "account-id", "base_currency": "MXN"},
            "cash_balances": [
                {"currency": "MXN", "initial_cash": 100000, "available_cash": 95000}
            ],
            "orders": [],
            "funding_events": [],
        },
    )

    response = client.get(
        "/paper/account",
        headers={"Authorization": "Bearer valid-access-token"},
    )
    assert response.status_code == 200
    assert response.json()["cash_ledger"] == 95000
    assert response.json()["cash_balances"][0]["currency"] == "MXN"


def test_order_uses_verified_market_price_and_currency(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    principal = PaperPrincipal("owner-user-id", "valid-access-token")
    monkeypatch.setattr(paper_api, "verify_access_token", lambda _token: principal)
    snapshot = SimpleNamespace(
        is_demo=False,
        as_of=datetime.now(timezone.utc),
        currency="USDT",
        symbol="BTC-USD",
        price=65000.0,
        provider="OKX Spot fallback",
    )
    monkeypatch.setattr(paper_api, "fetch_snapshot", lambda _symbol: snapshot)
    captured = {}

    def execute(_principal, **kwargs):
        captured.update(kwargs)
        return (
            {"id": "order-id", "status": "SIMULATED"},
            {
                "account": {"id": "account-id"},
                "cash_balances": [],
                "orders": [],
                "funding_events": [],
            },
        )

    monkeypatch.setattr(paper_api, "execute_order", execute)
    response = client.post(
        "/paper/orders",
        headers={"Authorization": "Bearer valid-access-token"},
        json={
            "symbol": "BTC-USD",
            "side": "BUY",
            "quantity": 0.01,
            "note": "test",
        },
    )

    assert response.status_code == 200
    assert captured["reference_price"] == 65000.0
    assert captured["currency"] == "USDT"
    assert captured["provider"] == "OKX Spot fallback"


def test_paper_order_rejects_stale_market_data(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    monkeypatch.setattr(
        paper_api,
        "verify_access_token",
        lambda _token: PaperPrincipal("owner-user-id", "valid-access-token"),
    )
    snapshot = SimpleNamespace(
        is_demo=False,
        as_of=datetime(2020, 1, 1, tzinfo=timezone.utc),
        currency="USD",
        symbol="AAPL",
        price=100.0,
        provider="Yahoo Finance",
    )
    monkeypatch.setattr(paper_api, "fetch_snapshot", lambda _symbol: snapshot)
    response = client.post(
        "/paper/orders",
        headers={"Authorization": "Bearer valid-access-token"},
        json={"symbol": "AAPL", "side": "BUY", "quantity": 1},
    )
    assert response.status_code == 422
    assert "desactualizada" in response.json()["detail"]


def test_private_mode_protects_research_api_but_keeps_render_health_public(client, monkeypatch):
    monkeypatch.setenv("PAPER_TRADING_ENABLED", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("PAPER_ALLOWED_USER_ID", "owner-user-id")
    monkeypatch.setattr(
        main,
        "verify_access_token",
        lambda _token: PaperPrincipal("owner-user-id", "valid-access-token"),
    )

    assert client.get("/health/api").status_code == 200
    assert client.get("/universe").status_code == 401

    private_response = client.get(
        "/universe",
        headers={"Authorization": "Bearer valid-access-token"},
    )
    assert private_response.status_code == 200
    assert private_response.json()["count"] == 22
