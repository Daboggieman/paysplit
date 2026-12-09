"""Shared pytest fixtures: a fresh app and an HTTP test client for each test."""

import os

# Tests must never be able to create money: force the simulation gate off
# unless a test explicitly turns it on.
os.environ["SIMULATION_ENABLED"] = "false"
# A deterministic test-only JWT secret, set BEFORE app.config is imported.
os.environ["JWT_SECRET_KEY"] = "test-secret-key"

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
