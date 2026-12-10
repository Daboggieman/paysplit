"""Database helpers (psycopg 3, raw SQL — Design Decisions A3).

One connection per use: simple and safe (a shared global connection would
interleave concurrent requests' statements). A connection pool is a parked
optimization.

Transaction shape used everywhere in this codebase:

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(...)

psycopg 3 gives the money-safety semantics for free: the block COMMITs on a
clean exit, ROLLs BACK if an exception escapes, and closes the connection
either way. Every ledger movement gets its own such block; a payment-provider
call never happens inside one (Design Decisions E4).
"""

import psycopg

from app.config import DATABASE_URL


def get_connection() -> psycopg.Connection:
    """A fresh connection from the configured URL (env DATABASE_URL).

    prepare_threshold=0 disables psycopg's automatic prepared statements:
    pooled endpoints (Neon's -pooler host runs PgBouncer in transaction
    mode) cannot carry them, and without this flag connections fail with
    random 'prepared statement ... does not exist' errors under load.
    Harmless on direct connections.
    """
    return psycopg.connect(DATABASE_URL, prepare_threshold=0)
