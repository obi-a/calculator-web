"""Public pages render without database initialization; private shells require a session."""

import pytest
from fastapi.testclient import TestClient

from app.assets import ASSET_VERSION
from main import app


@pytest.fixture
def web_client():
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize(
    "path, text",
    [
        ("/", "Welcome to the Calculations App"),
        ("/register", "Create your account"),
        ("/login", "Welcome back"),
        ("/forgot-password", "Forgot your password?"),
        ("/reset-password", "Reset your password"),
        ("/verify-email", "Confirm your email"),
        ("/confirm-email-change", "Confirm your new email"),
    ],
)
def test_public_pages(web_client, path, text):
    response = web_client.get(path)
    assert response.status_code == 200 and text in response.text
    assert 'aria-label="Account navigation"' in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/dashboard", "/profile"])
def test_private_pages_redirect_without_session(web_client, path):
    response = web_client.get(path, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


@pytest.mark.parametrize(
    "path",
    [
        "js/auth.js",
        "js/session.js",
        "js/profile.js",
        "css/auth.css",
        "js/calculations.js",
    ],
)
@pytest.mark.parametrize("prefix", ["/static", f"/assets/{ASSET_VERSION}"])
def test_assets(web_client, path, prefix):
    response = web_client.get(f"{prefix}/{path}")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_retired_service_worker_is_not_cached(web_client):
    response = web_client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["service-worker-allowed"] == "/"


def test_api_docs_and_cookie_bearer_schemes(web_client):
    schema = web_client.get("/openapi.json").json()
    assert "APIKeyCookie" in schema["components"]["securitySchemes"]
    assert "HTTPBearer" in schema["components"]["securitySchemes"]
    assert web_client.get("/docs").status_code == 200
    assert web_client.get("/redoc").status_code == 200
