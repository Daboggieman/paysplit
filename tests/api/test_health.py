"""Step 1 acceptance: the app builds, wires up, and answers a heartbeat."""


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_api_docs_page_exists(client):
    # APIFlask auto-generates the Swagger page; if this 404s the docs wiring is missing.
    response = client.get("/docs")

    assert response.status_code == 200
