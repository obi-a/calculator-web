"""Browser helpers shared by the account and calculator suites."""

import requests
from playwright.sync_api import expect

from tests.helpers import captured_link


def register_verified(base_url, data):
    response = requests.post(f"{base_url}/users/register", json=data, timeout=10)
    assert response.status_code == 201, response.text
    link = captured_link(data["email"], "Confirm your email")
    token = link.split("#token=")[1]
    assert (
        requests.post(
            f"{base_url}/users/verify-email", json={"token": token}, timeout=10
        ).status_code
        == 204
    )
    return {**data, "id": response.json()["id"]}


def fill_registration(page, data):
    for label, key in [
        ("Username", "username"),
        ("Email", "email"),
        ("Password", "password"),
        ("Confirm password", "password"),
    ]:
        page.get_by_label(label, exact=True).fill(data[key])


def login_through_form(page, base_url, account, identifier=None):
    page.goto(f"{base_url}/login")
    page.get_by_label("Email or username").fill(identifier or account["email"])
    page.get_by_label("Password", exact=True).fill(account["password"])
    with page.expect_response(
        lambda response: response.url == f"{base_url}/login"
        and response.request.method == "POST"
    ) as response:
        page.get_by_role("button", name="Log in", exact=True).click()
    assert response.value.status == 200
    expect(page).to_have_url(f"{base_url}/dashboard")
    expect(page.locator("#account-name")).to_contain_text(account["username"])
    # A separate API client may still use bearer authentication. It is never stored in the browser.
    token = requests.post(
        f"{base_url}/users/login",
        json={
            "username": account["email"],
            "password": account["password"],
        },
        timeout=10,
    )
    assert token.status_code == 200
    return token.json()
