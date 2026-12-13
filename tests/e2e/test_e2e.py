"""Exercise the landing page and entry into the authenticated calculator."""

from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.helpers import login_through_form

pytestmark = pytest.mark.e2e


def test_homepage_and_login_navigation(page, fastapi_server):
    page.goto(fastapi_server)
    expect(
        page.get_by_role("heading", name="Welcome to the Calculations App", exact=True)
    ).to_be_visible()
    expect(page.locator("form")).to_have_count(0)
    expect(page.get_by_role("link", name="Open calculator", exact=True)).to_be_hidden()
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/home-page.png", full_page=True)
    page.get_by_role("link", name="Login", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/login")
    expect(page.get_by_label("Email or username")).to_be_visible()


def test_signed_in_homepage_opens_calculator(page, fastapi_server, registered_account):
    login_through_form(page, fastapi_server, registered_account)
    page.goto(fastapi_server)
    expect(page.get_by_role("link", name="Open calculator", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Login", exact=True)).to_be_hidden()
    with page.expect_response(f"{fastapi_server}/calculations") as response:
        page.get_by_role("link", name="Open calculator", exact=True).click()
    assert response.value.status == 200
    assert "authorization" not in response.value.request.headers
    assert "cookie" in response.value.request.all_headers()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    expect(page.get_by_label("First number", exact=True)).to_be_visible()
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")


def test_homepage_mobile_registration_navigation(page, fastapi_server):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(fastapi_server)
    expect(
        page.get_by_role("heading", name="Welcome to the Calculations App", exact=True)
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/home-mobile.png", full_page=True)
    page.get_by_role("link", name="Register", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/register")
    expect(page.get_by_label("Confirm password", exact=True)).to_be_visible()
