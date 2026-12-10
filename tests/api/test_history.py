"""History endpoint acceptance (build step 9): the record you can read.

Drives a FULL cycle through the public API (deposit + split), then checks
both history views show exactly what happened — and that user A never
sees user B's money.
"""

import pytest

from conftest import wipe_all_tables


@pytest.fixture(autouse=True)
def clean_db():
    yield
    wipe_all_tables()


PASSWORD = "correct horse battery staple"


def make_user(client):
    from uuid import uuid4

    email = f"{uuid4().hex}@auth-test.example"
    client.post(
        "/api/v1/auth/signup", json={"email": email, "password": PASSWORD, "pay_day": 25}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    ).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def open_gate(app):
    app.config["SIMULATION_ENABLED"] = True
    yield


def user_id(client, headers):
    return client.get("/api/v1/auth/me", headers=headers).get_json()["id"]


def test_ledger_and_runs_show_a_full_cycle(client, open_gate):
    headers = make_user(client)

    # Destinations: one pot, one external.
    pot_id = client.post(
        "/api/v1/destinations", headers=headers, json={"label": "Savings", "kind": "pot"}
    ).get_json()["id"]
    mother_id = client.post(
        "/api/v1/destinations",
        headers=headers,
        json={"label": "Mother", "kind": "external", "bank_name": "Sim Bank",
              "account_number": "1234567890", "account_name": "MOTHER"},
    ).get_json()["id"]
    client.post("/api/v1/rules", headers=headers, json={
        "type": "percent", "value": 1000, "priority": 1, "destination_id": pot_id})
    client.post("/api/v1/rules", headers=headers, json={
        "type": "fixed", "value": 10_000_000, "priority": 2, "destination_id": mother_id})

    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})
    client.post("/api/v1/simulate/run-split", headers=headers, json={})

    # --- ledger ------------------------------------------------------------
    ledger = client.get("/api/v1/ledger", headers=headers).get_json()
    kinds = [t["kind"] for t in ledger]
    assert kinds == ["settle", "reserve", "pot_transfer", "deposit"]  # newest first

    deposit_tx = next(t for t in ledger if t["kind"] == "deposit")
    entry_amounts = sorted(e["amount"] for e in deposit_tx["entries"])
    assert entry_amounts == [-60_000_000, 60_000_000]  # the two sides
    entry_total = sum(e["amount"] for e in deposit_tx["entries"])
    assert entry_total == 0

    # --- runs --------------------------------------------------------------
    runs = client.get("/api/v1/runs", headers=headers).get_json()
    assert len(runs) == 1
    run = runs[0]
    assert run["status"] == "completed"
    assert run["leftover_amount"] == 44_000_000  # 600,000 - 60,000 - 100,000 (kobo)
    allocation_labels = {a["destination_label"]: a["amount"] for a in run["allocations"]}
    assert allocation_labels == {"Savings": 6_000_000, "Mother": 10_000_000}


def test_user_a_never_sees_user_bs_history(client, open_gate):
    headers_a = make_user(client)
    headers_b = make_user(client)

    client.post("/api/v1/simulate/deposit", headers=headers_a, json={"amount": 5_000_000})

    ledger_b = client.get("/api/v1/ledger", headers=headers_b).get_json()
    runs_b = client.get("/api/v1/runs", headers=headers_b).get_json()

    assert ledger_b == []
    assert runs_b == []


def test_history_requires_token(client):
    assert client.get("/api/v1/ledger").status_code in (401, 422)
    assert client.get("/api/v1/runs").status_code in (401, 422)


def test_ledger_pagination(client, open_gate):
    headers = make_user(client)
    pot_id = client.post(
        "/api/v1/destinations", headers=headers, json={"label": "Savings", "kind": "pot"}
    ).get_json()["id"]
    client.post("/api/v1/rules", headers=headers, json={
        "type": "percent", "value": 1000, "priority": 1, "destination_id": pot_id})

    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 1_000_000})
    client.post("/api/v1/simulate/run-split", headers=headers, json={})
    # Two transactions now: the deposit and the pot_transfer.

    page1 = client.get("/api/v1/ledger?page=1&page_size=1", headers=headers).get_json()
    page2 = client.get("/api/v1/ledger?page=2&page_size=1", headers=headers).get_json()

    assert len(page1) == 1
    assert len(page2) == 1
    assert page1[0]["kind"] == "pot_transfer"   # newest first
    assert page2[0]["kind"] == "deposit"
    # No half-movements: every page's transaction carries BOTH its sides.
    assert len(page1[0]["entries"]) == 2
    assert len(page2[0]["entries"]) == 2
