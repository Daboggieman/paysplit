"""The real work for destinations: create (account + destination in ONE
transaction) and list (active only, account numbers masked).
"""

import psycopg

from app.db import get_connection
from app.errors import PaySplitError


def _validate_bank_fields(kind: str, bank_name, account_number, account_name):
    """Mirrors the destinations_bank_fields CHECK — fail BEFORE the database,
    with an error the client can read."""
    if kind == "external" and not (bank_name and account_number and account_name):
        raise PaySplitError(
            422,
            "EXTERNAL_DESTINATION_REQUIRES_BANK_FIELDS",
            "An external destination requires bank_name, account_number and account_name.",
        )
    if kind == "pot" and (bank_name or account_number or account_name):
        raise PaySplitError(
            422,
            "POT_DESTINATION_FORBIDS_BANK_FIELDS",
            "A pot destination must not carry bank details.",
        )


def create_destination(user_id: int, label: str, kind: str, bank_name, account_number, account_name) -> dict:
    _validate_bank_fields(kind, bank_name, account_number, account_name)

    # The destination is backed 1:1 by a ledger account of the same kind;
    # both rows are born together or not at all.
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO accounts (user_id, kind, label) VALUES (%s, %s, %s) "
            "RETURNING id",
            (user_id, kind, label),
        )
        account_id = cur.fetchone()[0]

        try:
            cur.execute(
                "INSERT INTO destinations "
                "  (user_id, label, kind, account_id, bank_name, account_number, account_name) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "RETURNING id, label, kind, active",
                (user_id, label, kind, account_id, bank_name, account_number, account_name),
            )
            dest_id, dest_label, dest_kind, active = cur.fetchone()
        except psycopg.errors.UniqueViolation:
            raise PaySplitError(409, "ACCOUNT_ALREADY_LINKED", "This account is already a destination.")
        # One transaction: account + destination commit together.

    return {
        "id": dest_id,
        "label": dest_label,
        "kind": dest_kind,
        "masked_account_number": _mask(account_number),
        "active": active,
    }


def list_destinations(user_id: int) -> list[dict]:
    """The user's ACTIVE destinations, their ledger account joined for masking.

    Ownership pattern (Repo-Structure rule 9): user_id is part of the WHERE,
    never assumed after the fetch.
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.label, d.kind, d.account_number, d.active "
            "FROM destinations d "
            "WHERE d.user_id = %s AND d.active "
            "ORDER BY d.id",
            (user_id,),
        )
        rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "label": row[1],
            "kind": row[2],
            "masked_account_number": _mask(row[3]),
            "active": row[4],
        }
        for row in rows
    ]


def _mask(account_number) -> str | None:
    """Last four digits only — the full number never leaves the database."""
    if account_number is None:
        return None
    return f"****{str(account_number)[-4:]}"
