"""The real work for auth: hash, verify, and create a user with their
three system accounts — all in ONE database transaction (Database doc §4.1).
"""

import psycopg
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_connection
from app.errors import PaySplitError

# Every new user starts with these three ledger accounts (accounts CHECK
# restricts kinds to exactly this list; the partial unique index in 001
# makes a second one impossible).
SYSTEM_ACCOUNTS = [
    ("wallet", "Wallet"),
    ("salary_source", "Salary source"),
    ("in_transit", "In transit"),
]


def _lower_email(email: str) -> str:
    """Emails are stored lowercase ALWAYS (users CHECK enforces it)."""
    return email.strip().lower()


def create_user(email: str, password: str, pay_day: int) -> dict:
    """Insert the user and their three system accounts atomically.

    Returns {'user': {...}, 'accounts': [...]}.
    """
    email = _lower_email(email)
    password_hash = generate_password_hash(password)

    with get_connection() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO users (email, password_hash, pay_day) "
                "VALUES (%s, %s, %s) "
                "RETURNING id, email, pay_day",
                (email, password_hash, pay_day),
            )
            user_id, db_email, db_pay_day = cur.fetchone()

            accounts = []
            for kind, label in SYSTEM_ACCOUNTS:
                cur.execute(
                    "INSERT INTO accounts (user_id, kind, label) "
                    "VALUES (%s, %s, %s) "
                    "RETURNING id, kind, label",
                    (user_id, kind, label),
                )
                account_id, kind, label = cur.fetchone()
                accounts.append({"id": account_id, "kind": kind, "label": label})

        except psycopg.errors.UniqueViolation:
            raise PaySplitError(
                409,
                "EMAIL_ALREADY_REGISTERED",
                "An account with this email already exists.",
            )
        # Commit happens on clean block exit; any exception rolls EVERYTHING
        # back — a user can never exist without their three accounts.

    return {
        "user": {"id": user_id, "email": db_email, "pay_day": db_pay_day},
        "accounts": accounts,
    }


def authenticate(email: str, password: str) -> dict:
    """Check a login attempt. Same generic message whether the email is
    unknown or the password is wrong — no user enumeration (Design
    Decisions H5 / old docs' practice).
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, pay_day, password_hash "
            "FROM users WHERE email = %s",
            (_lower_email(email),),
        )
        row = cur.fetchone()

    generic = PaySplitError(
        401, "INVALID_CREDENTIALS", "Invalid email or password."
    )
    if row is None:
        raise generic

    user_id, db_email, db_pay_day, password_hash = row
    if not check_password_hash(password_hash, password):
        raise generic

    return {"id": user_id, "email": db_email, "pay_day": db_pay_day}


def get_user(user_id: int) -> dict | None:
    """Load one user's public fields by id (caller passes the JWT identity)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, pay_day FROM users WHERE id = %s",
            (user_id,),
        )
        row = cur.fetchone()

    if row is None:
        return None
    return {"id": row[0], "email": row[1], "pay_day": row[2]}
