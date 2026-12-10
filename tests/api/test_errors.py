"""The ONE error shape, pinned at the boundaries where libraries try to
escape it (review finding, 2026-12-09): JWT failures and request-validation
failures must use the standard {"error": {"code", "message", ...}} shape too.
"""


def test_missing_token_uses_standard_error_shape(client):
    response = client.get("/api/v1/wallet")

    assert response.status_code == 401
    body = response.get_json()
    assert "error" in body
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert "msg" not in body  # the library default we replaced


def test_garbage_token_uses_standard_error_shape(client):
    response = client.get(
        "/api/v1/wallet", headers={"Authorization": "Bearer not-a-real-token"}
    )

    assert response.status_code == 401
    body = response.get_json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert "msg" not in body


def test_validation_failure_uses_standard_error_shape(client):
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": "not-an-email", "password": "short", "pay_day": 29},
    )

    assert response.status_code == 422
    body = response.get_json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "detail" not in body  # the library default we replaced
    assert body["error"]["details"] is not None  # field errors kept for the client
