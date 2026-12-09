"""Exercise account forms against the real API and PostgreSQL database."""

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import requests
from playwright.sync_api import expect

from app.models.user import User

pytestmark = pytest.mark.e2e


@pytest.fixture
def account_data(db_session, fastapi_server):
    suffix = uuid4().hex[:12]
    return {
        "username": f"browser_{suffix}",
        "email": f"browser_{suffix}@example.com",
        "password": "BrowserPass123",
    }


@pytest.fixture
def registered_account(account_data, fastapi_server):
    response = requests.post(f"{fastapi_server}/users/register", json=account_data, timeout=10)
    assert response.status_code == 201, response.text
    return {**account_data, "id": response.json()["id"]}


def fill_registration(page, data):
    page.get_by_label("Username", exact=True).fill(data["username"])
    page.get_by_label("Email", exact=True).fill(data["email"])
    page.get_by_label("Password", exact=True).fill(data["password"])
    page.get_by_label("Confirm password", exact=True).fill(data["password"])


def login_through_form(page, base_url, account, identifier=None):
    page.goto(f"{base_url}/login")
    page.get_by_label("Email or username").fill(identifier or account["email"])
    page.get_by_label("Password", exact=True).fill(account["password"])
    with page.expect_response(lambda response: response.url == f"{base_url}/login"
                              and response.request.method == "POST") as response:
        page.get_by_role("button", name="Log in", exact=True).click()
    assert response.value.status == 200
    expect(page.get_by_role("status")).to_contain_text("Login successful!")
    return response.value.json()


def test_registration_success(page, fastapi_server, account_data, db_session):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    with page.expect_response(lambda response: response.url == f"{fastapi_server}/register"
                              and response.request.method == "POST") as response:
        page.get_by_role("button", name="Create account", exact=True).click()
    assert response.value.status == 201
    expect(page.get_by_role("status")).to_have_text("Registration successful! You can now log in.")
    saved_user = db_session.query(User).filter_by(username=account_data["username"]).one()
    assert saved_user.verify_password(account_data["password"])
    assert saved_user.password_hash != account_data["password"]
    expect(page.get_by_label("Password", exact=True)).to_be_empty()
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/registration-success.png", full_page=True)
    page.get_by_role("link", name="Log in", exact=True).last.click()
    page.get_by_label("Email or username").fill(account_data["email"])
    page.get_by_label("Password", exact=True).fill(account_data["password"])
    page.get_by_role("button", name="Log in", exact=True).click()
    expect(page.get_by_role("status")).to_contain_text("Login successful!")
    page.screenshot(path="test-results/login-success.png", full_page=True)


@pytest.mark.parametrize(("field", "value", "message"), [
    ("Username", "ab", "Username must be between 3 and 50 characters."),
    ("Email", "invalid-email", "Please enter a valid email address"),
    ("Password", "Aa1", "Password must be at least 6 characters"),
    ("Password", "lowercase123", "include an uppercase letter"),
    ("Password", "UPPERCASE123", "a lowercase letter"),
    ("Password", "NoDigitsHere", "and a number"),
    ("Password", "Aa1" + "é" * 35, "Password must not exceed 72 UTF-8 bytes."),
    ("Confirm password", "Different123", "Passwords do not match."),
])
def test_registration_client_validation(page, fastapi_server, account_data, field, value, message):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    page.get_by_label(field, exact=True).fill(value)
    submitted = []
    page.on("request", lambda request: submitted.append(request) if request.method == "POST" else None)
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text(message)
    expect(page.get_by_label(field, exact=True)).to_have_attribute("aria-invalid", "true")
    assert not submitted, "Invalid input should be rejected before an API request"


@pytest.mark.parametrize("password", ["Abc123", "Aa1" + "é" * 34 + "x"])
def test_registration_accepts_password_boundaries(page, fastapi_server, account_data, password):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, {**account_data, "password": password})
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page.get_by_role("status")).to_contain_text("Registration successful!")


@pytest.mark.parametrize("duplicate_field", ["username", "email"])
def test_duplicate_registration(page, fastapi_server, registered_account, duplicate_field):
    page.goto(f"{fastapi_server}/register")
    payload = {"username": f"other_{uuid4().hex[:12]}", "email": f"{uuid4().hex}@example.com",
               "password": "BrowserPass123"}
    payload[duplicate_field] = registered_account[duplicate_field]
    fill_registration(page, payload)
    with page.expect_response(lambda response: response.request.method == "POST") as response:
        page.get_by_role("button", name="Create account", exact=True).click()
    assert response.value.status == 400
    expect(page.get_by_role("alert")).to_have_text("Username or email already exists")
    expect(page.get_by_role("button", name="Create account", exact=True)).to_be_enabled()


@pytest.mark.parametrize("identifier", ["email", "username"])
def test_login_and_authenticated_session(page, fastapi_server, registered_account, identifier):
    token_data = login_through_form(page, fastapi_server, registered_account, registered_account[identifier])
    stored_token = page.evaluate("localStorage.getItem('access_token')")
    assert stored_token == token_data["access_token"]
    assert token_data["user"]["id"] == registered_account["id"]
    expect(page.get_by_label("Password", exact=True)).to_be_empty()

    with page.expect_response(f"{fastapi_server}/users/me") as response:
        page.get_by_role("link", name="Manage saved calculations").click()
    assert response.value.status == 200
    assert response.value.request.headers["authorization"] == f"Bearer {stored_token}"
    assert response.value.json()["id"] == registered_account["id"]
    expect(page.locator("#account-name")).to_have_text(f"Signed in as {registered_account['username']}")

    with page.expect_response(f"{fastapi_server}/users/me") as response:
        page.reload()
    assert response.value.status == 200
    expect(page.get_by_role("button", name="Log out")).to_be_visible()
    page.get_by_role("button", name="Log out").click()
    expect(page).to_have_url(f"{fastapi_server}/login")
    assert page.evaluate("localStorage.getItem('access_token')") is None
    expect(page.get_by_role("link", name="Create account", exact=True)).to_be_visible()


@pytest.mark.parametrize("password", ["WrongPassword123", "x"])
def test_invalid_login(page, fastapi_server, registered_account, password):
    page.goto(f"{fastapi_server}/login")
    page.get_by_label("Email or username").fill(registered_account["email"])
    page.get_by_label("Password", exact=True).fill(password)
    with page.expect_response(lambda response: response.request.method == "POST") as response:
        page.get_by_role("button", name="Log in", exact=True).click()
    assert response.value.status == 401
    expect(page.get_by_role("alert")).to_have_text("Invalid username or password")
    assert page.evaluate("localStorage.getItem('access_token')") is None


def test_empty_login(page, fastapi_server):
    page.goto(f"{fastapi_server}/login")
    page.get_by_role("button", name="Log in", exact=True).click()
    expect(page.get_by_role("alert")).to_have_text("Please fill in all required fields.")


@pytest.mark.parametrize("token", ["invalid-token", "expired"])
def test_rejected_session_is_cleared(page, fastapi_server, registered_account, token):
    if token == "expired":
        token = User.create_access_token({"sub": registered_account["id"]}, timedelta(seconds=-1))
    page.goto(fastapi_server)
    page.evaluate("token => localStorage.setItem('access_token', token)", token)
    with page.expect_response(f"{fastapi_server}/users/me") as response:
        page.reload()
    assert response.value.status == 401
    expect(page.get_by_role("status")).to_have_text("Your session has expired. Please log in again.")
    assert page.evaluate("localStorage.getItem('access_token')") is None
    expect(page.get_by_role("link", name="Log in", exact=True)).to_be_visible()
