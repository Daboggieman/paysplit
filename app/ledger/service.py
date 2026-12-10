"""The ledger service — THE ONLY module allowed to insert into
ledger_transactions / ledger_entries (Repo-Structure rule 5).

Every money movement in PaySplit goes through post_transaction():

* DOUBLE-ENTRY: the caller passes the signed entries (negative = out,
  positive = in); the service refuses any set that does not sum to zero
  (Database doc §6, rule 1 — checked in code, provable in tests).
* APPEND-ONLY: there is no update and no delete here. Corrections are new
  transactions (Design Decisions D2).
* IDEMPOTENT: posting the same idempotency_key twice returns the ORIGINAL
  transaction instead of writing a second one — the unique index on
  ledger_transactions is the final guard, not a check-then-insert.
* BALANCES ARE DERIVED: balance() is SUM over an account's entries; nothing
  is ever stored, so it can never drift from the history (D3).
"""

import psycopg

from app.db import get_connection
from app.errors import PaySplitError


class UnbalancedTransaction(Exception):
    """An entries list that does not sum to zero — a bug in the CALLER."""


def post_transaction(
    user_id: int,
    kind: str,
    idempotency_key: str,
    entries: list[tuple[int, int]],
    run_id: int | None = None,
    allocation_id: int | None = None,
    description: str | None = None,
) -> dict:
    """Write one balanced ledger transaction with its entries.

    entries: [(account_id, signed_amount), ...] — must sum to exactly zero.
    Returns {'transaction_id': ..., 'already_posted': bool}.
    """
    total = sum(amount for _, amount in entries)
    if total != 0:
        raise UnbalancedTransaction(
            f"entries for {idempotency_key!r} sum to {total}, must be 0"
        )
    if any(amount == 0 for _, amount in entries):
        raise UnbalancedTransaction("a movement that moves nothing is not a movement")

    with get_connection() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO ledger_transactions "
                "  (user_id, run_id, allocation_id, kind, idempotency_key, description) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "RETURNING id",
                (user_id, run_id, allocation_id, kind, idempotency_key, description),
            )
            transaction_id = cur.fetchone()[0]

            for account_id, amount in entries:
                cur.execute(
                    "INSERT INTO ledger_entries (transaction_id, account_id, amount) "
                    "VALUES (%s, %s, %s)",
                    (transaction_id, account_id, amount),
                )
            # Transaction + all its entries commit TOGETHER (Database doc §6,
            # rule 2) — a crash can never leave one side written.
        except psycopg.errors.UniqueViolation:
            # The key was already posted. Return the ORIGINAL transaction —
            # the caller treats this as a no-op, never a second movement.
            conn.rollback()
            cur.execute(
                "SELECT id FROM ledger_transactions WHERE idempotency_key = %s",
                (idempotency_key,),
            )
            transaction_id = cur.fetchone()[0]
            return {"transaction_id": transaction_id, "already_posted": True}

    return {"transaction_id": transaction_id, "already_posted": False}


def balance(account_id: int) -> int:
    """The sum of one account's entries — the account's balance, in kobo."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0)::BIGINT FROM ledger_entries WHERE account_id = %s",
            (account_id,),
        )
        return cur.fetchone()[0]


def balances_for_user(user_id: int) -> list[dict]:
    """Every account of the user with its derived balance."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT a.id, a.kind, a.label, COALESCE(SUM(e.amount), 0)::BIGINT "
            "FROM accounts a "
            "LEFT JOIN ledger_entries e ON e.account_id = a.id "
            "WHERE a.user_id = %s "
            "GROUP BY a.id, a.kind, a.label "
            "ORDER BY a.id",
            (user_id,),
        )
        rows = cur.fetchall()

    return [
        {"id": row[0], "kind": row[1], "label": row[2], "balance": row[3]}
        for row in rows
    ]


def account_id_by_kind(user_id: int, kind: str) -> int:
    """The one system account of this kind (wallet/salary_source/in_transit),
    or the first of this kind for pots/external. 404 if absent."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM accounts WHERE user_id = %s AND kind = %s ORDER BY id LIMIT 1",
            (user_id, kind),
        )
        row = cur.fetchone()

    if row is None:
        raise PaySplitError(404, "NOT_FOUND", f"No {kind} account.")
    return row[0]
