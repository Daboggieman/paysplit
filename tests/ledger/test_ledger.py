"""Ledger acceptance tests (Spec §8, Ledger group) — the money record's law:
balanced always, append-only, idempotent, rollback-safe.
"""

import pytest

from app.db import get_connection
from app.engine.split import calculate_split  # noqa: F401 (import proves purity)
from app.ledger.service import (
    UnbalancedTransaction,
    account_id_by_kind,
    balance,
    balances_for_user,
    post_transaction,
)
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
    return client, {"Authorization": f"Bearer {token}"}


def make_user_ids(client):
    """A user (via the real signup flow) and the ids of their system accounts."""
    _, headers = make_user(client)
    me = client.get("/api/v1/auth/me", headers=headers).get_json()
    user_id = me["id"]
    return user_id, {
        "wallet": account_id_by_kind(user_id, "wallet"),
        "salary_source": account_id_by_kind(user_id, "salary_source"),
        "in_transit": account_id_by_kind(user_id, "in_transit"),
    }


# --- the zero-sum law --------------------------------------------------------


def test_unbalanced_entries_are_refused_in_code(client):
    user_id, ids = make_user_ids(client)

    # 100 out of the wallet, only 90 arriving elsewhere: a 10 kobo hole.
    with pytest.raises(UnbalancedTransaction):
        post_transaction(
            user_id=user_id,
            kind="pot_transfer",
            idempotency_key="test:unbalanced",
            entries=[(ids["wallet"], -100), (ids["salary_source"], 90)],
        )


def test_zero_amount_entries_are_refused(client):
    user_id, ids = make_user_ids(client)

    with pytest.raises(UnbalancedTransaction):
        post_transaction(
            user_id=user_id,
            kind="pot_transfer",
            idempotency_key="test:zero",
            entries=[(ids["wallet"], 0), (ids["salary_source"], 0)],
        )


# --- balanced postings and derived balances ----------------------------------


def test_deposit_and_balances(client):
    user_id, ids = make_user_ids(client)

    result = post_transaction(
        user_id=user_id,
        kind="deposit",
        idempotency_key="deposit:test:2026-12",
        entries=[(ids["salary_source"], -60_000_000), (ids["wallet"], 60_000_000)],
        description="Simulated December salary",
    )

    assert result["already_posted"] is False
    assert balance(ids["wallet"]) == 60_000_000
    assert balance(ids["salary_source"]) == -60_000_000


def test_posting_twice_with_same_key_writes_one_transaction(client):
    user_id, ids = make_user_ids(client)
    entries = [(ids["salary_source"], -60_000_000), (ids["wallet"], 60_000_000)]

    first = post_transaction(user_id, "deposit", "deposit:dup", entries)
    second = post_transaction(user_id, "deposit", "deposit:dup", entries)

    assert first["already_posted"] is False
    assert second["already_posted"] is True
    assert first["transaction_id"] == second["transaction_id"]
    assert balance(ids["wallet"]) == 60_000_000  # credited ONCE


def test_whole_ledger_sums_to_zero_after_many_movements(client):
    user_id, ids = make_user_ids(client)

    post_transaction(user_id, "deposit", "k:1", [(ids["salary_source"], -100_000), (ids["wallet"], 100_000)])
    post_transaction(user_id, "pot_transfer", "k:2", [(ids["wallet"], -40_000), (ids["in_transit"], 40_000)])
    post_transaction(user_id, "refund", "k:3", [(ids["in_transit"], -40_000), (ids["wallet"], 40_000)])

    # The database-level guard from the Database doc §7, run as a test:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM ("
            "  SELECT transaction_id FROM ledger_entries"
            "  GROUP BY transaction_id HAVING SUM(amount) <> 0"
            ") broken"
        )
        assert cur.fetchone()[0] == 0


def test_balances_for_user_lists_every_account(client):
    user_id, ids = make_user_ids(client)
    post_transaction(user_id, "deposit", "k:1", [(ids["salary_source"], -100_000), (ids["wallet"], 100_000)])

    accounts = balances_for_user(user_id)

    assert {a["kind"]: a["balance"] for a in accounts} == {
        "wallet": 100_000,
        "salary_source": -100_000,
        "in_transit": 0,
    }


# --- all-or-nothing writes -----------------------------------------------------


def test_crash_mid_transaction_leaves_nothing_written(client):
    user_id, ids = make_user_ids(client)

    class Boom(Exception):
        pass

    def crashing_post():
        # The exact shape every service uses: `with get_connection() as conn`.
        # An exception inside means psycopg rolls the WHOLE block back.
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ledger_transactions (user_id, kind, idempotency_key) "
                "VALUES (%s, %s, %s) RETURNING id",
                (user_id, "deposit", "crash:test"),
            )
            transaction_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO ledger_entries (transaction_id, account_id, amount) "
                "VALUES (%s, %s, %s)",
                (transaction_id, ids["wallet"], 500),
            )
            raise Boom("crash before commit")

    with pytest.raises(Boom):
        crashing_post()

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM ledger_transactions WHERE idempotency_key = 'crash:test'")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT COUNT(*) FROM ledger_entries WHERE amount = 500")
        assert cur.fetchone()[0] == 0
