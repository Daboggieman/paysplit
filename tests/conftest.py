"""Shared pytest fixtures: a fresh app and an HTTP test client for each test."""

import os

# Tests must never be able to create money: force the simulation gate off
# unless a test explicitly turns it on.
os.environ["SIMULATION_ENABLED"] = "false"
# A deterministic test-only JWT secret, set BEFORE app.config is imported.
os.environ["JWT_SECRET_KEY"] = "test-secret-key-0123456789abcdef012345"

import pytest

from app import create_app


@pytest.fixture()
def app():
    """A fresh application instance so tests can't leak state into each other."""
    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture()
def client(app):
    """A fake browser: sends requests to the app without a running server."""
    return app.test_client()


def wipe_all_tables():
    """Delete every business row, children before parents.

    The schema has NO cascade deletes on purpose (money history must never
    vanish), so tests that create data must clean up in reverse dependency
    order themselves.
    """
    from app.db import get_connection

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM ledger_entries")
        cur.execute("DELETE FROM ledger_transactions")
        cur.execute("DELETE FROM split_run_allocations")
        cur.execute("DELETE FROM split_runs")
        cur.execute("DELETE FROM split_rules")
        cur.execute("DELETE FROM destinations")
        cur.execute("DELETE FROM accounts")
        cur.execute("DELETE FROM users")
