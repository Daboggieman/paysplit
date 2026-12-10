"""Wallet endpoint acceptance: derived balances, nothing stored."""

import pytest

from app.ledger.service import account_id_by_kind, post_transaction
from conftest import wipe_all_tables


@pytest.fixture(autouse=True)
def clean_db():
    yield
    wipe_all_tables()


PASSWORD = "correct horse battery staple"


def make_user_and_token(client):
    from uuid import uuid4

    email = f"{uuid4().hex}@auth-test.example"
    client.post(
        "/api/v1/auth/signup", json={"email": email, "password": PASSWORD, "pay_day": 25}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    ).get_json()["access_token"]
    return client, {"Authorization": f"Bearer {token}"}


def test_wallet_starts_empty(client):
    make_user_and_token(client)

    response = client.get("/api/v1/wallet", headers=make_user_and_token(client)[1])

    assert response.status_code == 200
    body = response.get_json()
    assert body["wallet_balance"] == 0
    assert body["pots"] == []
    assert body["total_in_pots"] == 0


def test_wallet_shows_deposit_and_pot_balances(client):
    _, headers = make_user_and_token(client)
    me = client.get("/api/v1/auth/me", headers=headers).get_json()
    user_id = me["id"]

    wallet = account_id_by_kind(user_id, "wallet")
    # A simulated salary deposit through the ONLY door that writes money.
    post_transaction(
        user_id, "deposit", "deposit:wallet-test",
        [(account_id_by_kind(user_id, "salary_source"), -60_000_000), (wallet, 60_000_000)],
    )

    response = client.get("/api/v1/wallet", headers=headers)

    body = response.get_json()
    assert body["wallet_balance"] == 60_000_000
    assert body["pots"] == []


def test_wallet_requires_token(client):
    assert client.get("/api/v1/wallet").status_code in (401, 422)
