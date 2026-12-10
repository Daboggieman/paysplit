"""Run-split + simulate acceptance tests (build step 8, Spec §8).

Covers: the double-split guard, the full deposit -> split -> pot/external
flow, the failure/refund path via PAYMENTS_FAIL_RATE, and the
development-only gate on /simulate.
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
    """Opens the SIMULATION gate for one test (default: closed)."""
    app.config["SIMULATION_ENABLED"] = True
    yield


def setup_worked_example(client, headers):
    """Destinations + rules matching the spec's worked example."""
    labels_ids = {}
    for label, kind in [("Emergency pot", "pot"), ("Savings pot", "pot")]:
        labels_ids[label] = client.post(
            "/api/v1/destinations", headers=headers, json={"label": label, "kind": kind}
        ).get_json()["id"]
    for label in ["Mother", "Brother"]:
        labels_ids[label] = client.post(
            "/api/v1/destinations",
            headers=headers,
            json={
                "label": label,
                "kind": "external",
                "bank_name": "Sim Bank",
                "account_number": "1234567890",
                "account_name": label.upper(),
            },
        ).get_json()["id"]

    rules = [
        ("percent", 1000, 1, "Emergency pot"),
        ("fixed", 10_000_000, 2, "Mother"),
        ("fixed", 5_000_000, 3, "Brother"),
        ("fixed", 20_000_000, 4, "Savings pot"),
    ]
    for rule_type, value, priority, label in rules:
        client.post(
            "/api/v1/rules",
            headers=headers,
            json={"type": rule_type, "value": value, "priority": priority, "destination_id": labels_ids[label]},
        )
    return labels_ids


# --- the gate ------------------------------------------------------------------


def test_simulate_endpoints_are_hidden_when_gate_is_closed(client):
    # Default conftest env: SIMULATION_ENABLED=false. With a valid token the
    # gate answers 404 — in production the endpoints don't just refuse,
    # they don't appear to exist. Without a token, auth (401) fires first.
    headers = make_user(client)
    assert client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 100}).status_code == 404
    assert client.post("/api/v1/simulate/run-split", headers=headers, json={}).status_code == 404
    assert client.post("/api/v1/simulate/deposit", json={"amount": 100}).status_code in (401, 422)


# --- deposit -------------------------------------------------------------------


def test_deposit_credits_wallet_once(client, open_gate):
    headers = make_user(client)

    first = client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})
    second = client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    assert first.get_json() == {"credited": True, "wallet_balance": 60_000_000}
    # The retry can never mint money twice (idempotency key = deposit:user:cycle).
    assert second.get_json() == {"credited": False, "wallet_balance": 60_000_000}


# --- the full split run ----------------------------------------------------------


def test_full_run_split_worked_example(client, open_gate):
    headers = make_user(client)
    setup_worked_example(client, headers)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    response = client.post("/api/v1/simulate/run-split", headers=headers, json={})

    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "completed"
    assert body["leftover"] == 19_000_000

    wallet = client.get("/api/v1/wallet", headers=headers).get_json()
    assert wallet["wallet_balance"] == 19_000_000  # exactly the leftover


def test_double_split_is_refused(client, open_gate):
    headers = make_user(client)
    setup_worked_example(client, headers)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    first = client.post("/api/v1/simulate/run-split", headers=headers, json={})
    second = client.post("/api/v1/simulate/run-split", headers=headers, json={})

    assert first.get_json()["status"] == "completed"
    assert second.get_json()["status"] == "already_split"
    # And nothing changed the second time:
    wallet = client.get("/api/v1/wallet", headers=headers).get_json()
    assert wallet["wallet_balance"] == 19_000_000


def test_external_transfer_failure_refunds_and_marks_failed(client, open_gate, monkeypatch):
    headers = make_user(client)
    setup_worked_example(client, headers)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    monkeypatch.setenv("PAYMENTS_FAIL_RATE", "1.0")  # every external transfer fails

    response = client.post("/api/v1/simulate/run-split", headers=headers, json={})

    body = response.get_json()
    assert body["status"] == "completed_with_failures"
    # Failed money went home: wallet = leftover + both refunded externals.
    # 190,000 leftover + 100,000 + 50,000 refunded = 340,000.
    wallet = client.get("/api/v1/wallet", headers=headers).get_json()
    assert wallet["wallet_balance"] == 34_000_000

    from app.db import get_connection

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT kind, COUNT(*) FROM ledger_transactions GROUP BY kind ORDER BY kind"
        )
        kinds = dict(cur.fetchall())
    assert kinds["reserve"] == 2
    assert kinds["refund"] == 2
    assert "settle" not in kinds


def test_split_requires_splitting_money_that_exists(client, open_gate):
    headers = make_user(client)

    response = client.post(
        "/api/v1/simulate/run-split", headers=headers, json={"deposit_amount": 100}
    )

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "DEPOSIT_EXCEEDS_WALLET"


def test_run_with_no_rules_leaves_everything_in_wallet(client, open_gate):
    headers = make_user(client)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    body = client.post("/api/v1/simulate/run-split", headers=headers, json={}).get_json()

    assert body["status"] == "completed"
    assert body["leftover"] == 60_000_000
    assert body["allocations"] == []


# --- the cron selection ----------------------------------------------------------


def make_user_with_pay_day(client, pay_day):
    from uuid import uuid4

    email = f"{uuid4().hex}@auth-test.example"
    client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": PASSWORD, "pay_day": pay_day},
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    ).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_cron_finds_only_unsplit_due_users(client, open_gate):
    """pay_day 1 is due from the 1st of the month; pay_day 28 is due only
    from the 28th. The test derives its expectation from the real clock."""
    from datetime import date

    from app.runs.service import current_cycle_key, run_split
    from scripts.run_due_splits import find_due_users

    always_due = make_user_with_pay_day(client, pay_day=1)
    late_month = make_user_with_pay_day(client, pay_day=28)
    id_always_due = client.get(
        "/api/v1/auth/me", headers=always_due
    ).get_json()["id"]
    id_late_month = client.get(
        "/api/v1/auth/me", headers=late_month
    ).get_json()["id"]

    cycle = current_cycle_key()
    due_ids = find_due_users(cycle)
    today = date.today()

    assert id_always_due in due_ids
    assert (id_late_month in due_ids) == (today.day >= 28)

    # After a user's split for THIS cycle, they drop out of the due list.
    client.post("/api/v1/simulate/deposit", headers=always_due, json={"amount": 1_000_000})
    run_split(id_always_due, cycle, 1_000_000)

    assert id_always_due not in find_due_users(cycle)


# --- the cron's split base -------------------------------------------------------


def test_cron_splits_the_cycles_salary_not_the_whole_wallet(client, open_gate):
    """Review finding (2026-12-09): splitting the wallet would re-offer prior
    leftovers to the rules and compound percent rules monthly. The base must
    be the cycle's DEPOSIT, recoverable from the ledger even after the split."""
    from app.runs.service import current_cycle_key, cycle_deposit_amount, run_split

    headers = make_user(client)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})
    user_id = client.get("/api/v1/auth/me", headers=headers).get_json()["id"]

    run_split(user_id, current_cycle_key(), cycle_deposit_amount(user_id, current_cycle_key()))
    # No rules exist, so everything is leftover: the wallet keeps the whole salary.
    assert client.get("/api/v1/wallet", headers=headers).get_json()["wallet_balance"] == 60_000_000

    # ...but the cycle's salary is still exactly the deposit — read from the
    # ledger, not the wallet.
    assert cycle_deposit_amount(user_id, current_cycle_key()) == 60_000_000

    # A cycle with no deposit falls back to the current wallet balance.
    assert cycle_deposit_amount(user_id, "2099-01") == 60_000_000


def test_empty_wallet_run_split_is_a_clean_422(client, open_gate):
    headers = make_user(client)

    response = client.post("/api/v1/simulate/run-split", headers=headers, json={})

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "NOTHING_TO_SPLIT"


def test_cron_split_leaves_the_same_state_as_the_manual_one(client, open_gate):
    """The cron path and the /simulate path call the SAME run_split: same
    starting state, same resulting balances (Repo-Structure rule 8)."""
    from app.runs.service import current_cycle_key, cycle_deposit_amount, run_split

    headers = make_user(client)
    setup_worked_example(client, headers)
    client.post("/api/v1/simulate/deposit", headers=headers, json={"amount": 60_000_000})

    user_id = client.get("/api/v1/auth/me", headers=headers).get_json()["id"]
    result = run_split(user_id, current_cycle_key(), cycle_deposit_amount(user_id, current_cycle_key()))

    assert result["status"] == "completed"
    assert result["leftover"] == 19_000_000
    assert client.get("/api/v1/wallet", headers=headers).get_json()["wallet_balance"] == 19_000_000
