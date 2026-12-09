"""Auth acceptance tests (Spec §8, API-and-security group).

These are integration tests: they talk to the real dev database. Emails are
unique per run and users created here are cleaned up afterwards, so the dev
database never accumulates test users.
"""

import uuid

import pytest


@pytest.fixture(autouse=True)
def cleanup_test_users():
    """Remove every user this test module created, after each test."""
    yield
    from app.db import get_connection

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE email LIKE %s", ("%@auth-test.example",))


def unique_email() -> str:
    return f"{uuid.uuid4().hex}@auth-test.example"


def signup(client, email=None, password="correct horse battery staple", pay_day=25):
    return client.post(
        "/api/v1/auth/signup",
        json={"email": email or unique_email(), "password": password, "pay_day": pay_day},
    )


def login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


# --- signup -----------------------------------------------------------------


def test_signup_creates_user_and_three_system_accounts(client):
    email = unique_email()
    response = signup(client, email=email)

    assert response.status_code == 201
    body = response.get_json()
    assert body["user"]["email"] == email  # stored lowercase
    assert body["user"]["pay_day"] == 25
    kinds = {account["kind"] for account in body["accounts"]}
    assert kinds == {"wallet", "salary_source", "in_transit"}


def test_signup_lowercases_the_email(client):
    Mixed = unique_email().replace("@", "A@")  # one uppercase letter
    response = signup(client, email=Mixed)

    assert response.status_code == 201
    assert response.get_json()["user"]["email"] == Mixed.lower()


def test_signup_rejects_duplicate_email(client):
    email = unique_email()
    assert signup(client, email=email).status_code == 201

    response = signup(client, email=email)

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


def test_signup_rejects_invalid_pay_day(client):
    response = signup(client, pay_day=29)

    assert response.status_code == 422  # APIFlask schema validation


# --- login ------------------------------------------------------------------


def test_login_returns_token_and_user(client):
    email = unique_email()
    signup(client, email=email)

    response = login(client, email, "correct horse battery staple")

    assert response.status_code == 200
    body = response.get_json()
    assert body["access_token"]
    assert body["user"]["email"] == email


def test_login_wrong_password_is_generic_401(client):
    email = unique_email()
    signup(client, email=email)

    response = login(client, email, "wrong password entirely")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_unknown_email_gives_identical_error(client):
    # No user enumeration: the response for an unknown email must be
    # byte-identical to the response for a wrong password.
    response_wrong_password = login(client, unique_email(), "whatever-password")
    response_unknown_email = login(client, "never-signed-up@auth-test.example", "whatever-password")

    assert response_wrong_password.get_json() == response_unknown_email.get_json()


# --- the protected endpoint --------------------------------------------------


def auth_header(client) -> dict:
    email = unique_email()
    signup(client, email=email)
    token = login(client, email, "correct horse battery staple").get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_current_user(client):
    headers = auth_header(client)

    response = client.get("/api/v1/auth/me", headers=headers)

    assert response.status_code == 200
    assert response.get_json()["email"].endswith("@auth-test.example")
    assert "password_hash" not in response.get_json()


def test_me_without_token_is_rejected(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code in (401, 422)  # flask-jwt-extended rejects


def test_me_with_garbage_token_is_rejected(client):
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-real-token"}
    )

    assert response.status_code in (401, 422)


def test_password_hash_never_appears_in_any_auth_response(client):
    email = unique_email()
    password = "correct horse battery staple"
    signup_response = signup(client, email=email, password=password)
    login_response = login(client, email, password)
    me_response = client.get("/api/v1/auth/me", headers=auth_header(client))

    for response in (signup_response, login_response, me_response):
        assert "password_hash" not in response.get_data(as_text=True)
