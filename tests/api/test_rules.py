"""Destinations, rules and preview acceptance tests (build step 5).

Covers: creation rules (bank fields per kind), masking, ownership (404 for
other users' resources), priority uniqueness, soft delete, and the preview
dry run against the spec's worked example.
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
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": PASSWORD, "pay_day": 25},
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    ).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_destination(client, headers, label, kind, **bank):
    return client.post(
        "/api/v1/destinations",
        headers=headers,
        json={"label": label, "kind": kind, **bank},
    )


def create_rule(client, headers, rule_type, value, priority, destination_id):
    return client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "type": rule_type,
            "value": value,
            "priority": priority,
            "destination_id": destination_id,
        },
    )


# --- destinations -------------------------------------------------------------


def test_create_pot_destination(client):
    headers = make_user(client)

    response = create_destination(client, headers, "Emergency pot", "pot")

    assert response.status_code == 201
    body = response.get_json()
    assert body["kind"] == "pot"
    assert body["masked_account_number"] is None


def test_create_external_destination_masks_account_number(client):
    headers = make_user(client)

    response = create_destination(
        client,
        headers,
        "Mother",
        "external",
        bank_name="Sim Bank",
        account_number="1234567890",
        account_name="MOTHER OLUE",
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body["masked_account_number"] == "****7890"
    assert "1234567890" not in response.get_data(as_text=True)  # never the full number


def test_external_without_bank_fields_is_rejected(client):
    headers = make_user(client)

    response = create_destination(client, headers, "Mother", "external")

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "EXTERNAL_DESTINATION_REQUIRES_BANK_FIELDS"


def test_pot_with_bank_fields_is_rejected(client):
    headers = make_user(client)

    response = create_destination(
        client, headers, "Emergency pot", "pot", bank_name="Sim Bank"
    )

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "POT_DESTINATION_FORBIDS_BANK_FIELDS"


def test_list_returns_only_my_active_destinations(client):
    mine = make_user(client)
    other = make_user(client)
    create_destination(client, mine, "Emergency pot", "pot")
    create_destination(client, other, "Not mine", "pot")

    response = client.get("/api/v1/destinations", headers=mine)

    labels = [d["label"] for d in response.get_json()]
    assert labels == ["Emergency pot"]


# --- rules ---------------------------------------------------------------------


def test_create_and_list_rules_in_priority_order(client):
    headers = make_user(client)
    pot = create_destination(client, headers, "Pot", "pot").get_json()["id"]
    create_rule(client, headers, "fixed", 5_000_000, 2, pot)
    create_rule(client, headers, "percent", 1000, 1, pot)

    response = client.get("/api/v1/rules", headers=mine_headers(client, headers))

    priorities = [r["priority"] for r in response.get_json()]
    assert priorities == sorted(priorities)


def mine_headers(client, headers):
    return headers


def test_duplicate_active_priority_is_rejected(client):
    headers = make_user(client)
    pot = create_destination(client, headers, "Pot", "pot").get_json()["id"]
    assert create_rule(client, headers, "percent", 1000, 1, pot).status_code == 201

    response = create_rule(client, headers, "fixed", 100, 1, pot)

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "PRIORITY_ALREADY_IN_USE"


def test_percent_over_100_percent_is_rejected(client):
    headers = make_user(client)
    pot = create_destination(client, headers, "Pot", "pot").get_json()["id"]

    response = create_rule(client, headers, "percent", 10_001, 1, pot)

    assert response.status_code == 422


def test_rule_on_someone_elses_destination_is_404(client):
    mine = make_user(client)
    other_pot = create_destination(client, make_user(client), "Not mine", "pot").get_json()["id"]

    response = create_rule(client, mine, "fixed", 100, 1, other_pot)

    assert response.status_code == 404  # 404, not 403 (Spec §7)


def test_delete_rule_is_soft(client):
    headers = make_user(client)
    pot = create_destination(client, headers, "Pot", "pot").get_json()["id"]
    rule_id = create_rule(client, headers, "fixed", 100, 1, pot).get_json()["id"]

    assert client.delete(f"/api/v1/rules/{rule_id}", headers=headers).status_code == 204
    assert client.get("/api/v1/rules", headers=headers).get_json() == []
    # A second delete finds nothing active: 404.
    assert client.delete(f"/api/v1/rules/{rule_id}", headers=headers).status_code == 404


# --- preview -------------------------------------------------------------------


def test_preview_matches_the_worked_example_and_moves_nothing(client):
    from app.db import get_connection

    headers = make_user(client)
    pot_a = create_destination(client, headers, "Emergency pot", "pot").get_json()["id"]
    mother = create_destination(
        client, headers, "Mother", "external",
        bank_name="Sim Bank", account_number="1111111111", account_name="MOTHER",
    ).get_json()["id"]
    brother = create_destination(
        client, headers, "Brother", "external",
        bank_name="Sim Bank", account_number="2222222222", account_name="BROTHER",
    ).get_json()["id"]
    savings = create_destination(client, headers, "Savings pot", "pot").get_json()["id"]

    create_rule(client, headers, "percent", 1000, 1, pot_a)
    create_rule(client, headers, "fixed", 10_000_000, 2, mother)
    create_rule(client, headers, "fixed", 5_000_000, 3, brother)
    create_rule(client, headers, "fixed", 20_000_000, 4, savings)

    response = client.post(
        "/api/v1/rules/preview", headers=headers, json={"salary": 60_000_000}
    )

    assert response.status_code == 200
    body = response.get_json()
    amounts = {a["destination_label"]: a["amount"] for a in body["allocations"]}
    assert amounts == {
        "Emergency pot": 6_000_000,
        "Mother": 10_000_000,
        "Brother": 5_000_000,
        "Savings pot": 20_000_000,
    }
    assert body["leftover"] == 19_000_000

    # Nothing moves: no run, no ledger rows exist after a preview.
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM split_runs")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT COUNT(*) FROM ledger_transactions")
        assert cur.fetchone()[0] == 0


# --- the gate ------------------------------------------------------------------


def test_rules_routes_need_a_token(client):
    assert client.get("/api/v1/rules").status_code in (401, 422)
    assert client.get("/api/v1/destinations").status_code in (401, 422)
