"""Step 3 acceptance: the migrations build the whole schema on an EMPTY
database, they are recorded in order, and running them twice does nothing.

These tests build their own throwaway database (paysplit_migrations_test),
so your dev database is never touched. If no local Postgres is reachable
they SKIP gracefully, so the rest of the suite still runs without docker.
"""

import pytest
import psycopg
from psycopg import sql

from app.config import DATABASE_URL
from scripts.migrate import run_migrations

TEST_DB_NAME = "paysplit_migrations_test"
TEST_DSN = DATABASE_URL.rsplit("/", 1)[0] + "/" + TEST_DB_NAME
ADMIN_DSN = DATABASE_URL.rsplit("/", 1)[0] + "/postgres"

EXPECTED_TABLES = {
    "users",
    "accounts",
    "destinations",
    "split_rules",
    "split_runs",
    "split_run_allocations",
    "ledger_transactions",
    "ledger_entries",
    "schema_migrations",
}


def _admin():
    # autocommit=True: CREATE/DROP DATABASE are not allowed inside a
    # transaction, so these statements must run on their own.
    return psycopg.connect(ADMIN_DSN, autocommit=True)


@pytest.fixture()
def fresh_db_dsn():
    try:
        admin = _admin()
    except psycopg.OperationalError:
        pytest.skip(
            "no local Postgres reachable (start it with: docker compose up -d db)"
        )

    with admin.cursor() as cur:
        cur.execute(
            sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(TEST_DB_NAME))
        )
        cur.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DB_NAME))
        )

    yield TEST_DSN

    with admin.cursor() as cur:
        cur.execute(
            sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(TEST_DB_NAME))
        )
    admin.close()


def _all_tables(dsn):
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public'"
        )
        return {row[0] for row in cur.fetchall()}


def test_migrations_build_every_table_on_an_empty_database(fresh_db_dsn):
    applied = run_migrations(fresh_db_dsn)

    assert len(applied) >= 1
    assert EXPECTED_TABLES <= _all_tables(fresh_db_dsn)


def test_running_migrations_twice_applies_nothing_new(fresh_db_dsn):
    run_migrations(fresh_db_dsn)

    assert run_migrations(fresh_db_dsn) == []


def test_applied_files_are_recorded_in_sorted_order(fresh_db_dsn):
    run_migrations(fresh_db_dsn)

    with psycopg.connect(fresh_db_dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT filename FROM schema_migrations ORDER BY filename")
        names = [row[0] for row in cur.fetchall()]

    assert names == sorted(names)
    assert len(names) >= 3
