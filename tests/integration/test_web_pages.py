"""Check public HTML and assets without requiring a running database."""

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def web_client():
    # No lifespan is needed to render templates or serve static assets.
    client = TestClient(app)
    try:
        yield client
    finally:
        client.close()


@pytest.mark.parametrize(("path", "expected"), [
    ("/", "Hello World"),
    ("/register", "Create your account"),
    ("/login", "Welcome back"),
])
def test_public_pages(web_client, path, expected):
    response = web_client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert expected in response.text
    assert 'aria-label="Account navigation"' in response.text
    assert 'name="viewport"' in response.text
    assert "/static/js/auth.js" in response.text
    assert "/static/css/auth.css" in response.text


@pytest.mark.parametrize(("path", "content_type"), [
    ("/static/js/auth.js", "javascript"),
    ("/static/css/auth.css", "text/css"),
])
def test_auth_assets(web_client, path, content_type):
    response = web_client.get(path)
    assert response.status_code == 200
    assert content_type in response.headers["content-type"]


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid-token"}])
def test_current_user_rejects_missing_or_invalid_token(web_client, headers):
    response = web_client.get("/users/me", headers=headers)
    assert response.status_code == 401
    assert set(response.json()) == {"error"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_auth_routes_are_documented(web_client):
    paths = web_client.get("/openapi.json").json()["paths"]
    for path in ("/register", "/login", "/users/register", "/users/login"):
        assert "post" in paths[path]
        assert "400" in paths[path]["post"]["responses"]
        assert "422" not in paths[path]["post"]["responses"]
    assert paths["/register"]["post"]["responses"].get("201")
    assert paths["/users/me"]["get"]["security"] == [{"HTTPBearer": []}]
