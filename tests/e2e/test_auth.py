"""Real browser, PostgreSQL, SMTP, and Mailpit account workflows."""

from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest
from playwright.sync_api import expect

from app.auth.security import create_access_token, verify_password
from app.models.user import User
from tests.e2e.helpers import fill_registration, login_through_form
from tests.helpers import NEW_PASSWORD, PASSWORD, captured_link

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("legacy_asset", ["auth.js", "session.js"])
def test_registration_with_enter(page, fastapi_server, account_data, legacy_asset):
    # Some caches ignore query strings; imported modules also need new paths.
    legacy_requests = []

    def legacy_script(route):
        if urlsplit(route.request.url).path != f"/static/js/{legacy_asset}":
            route.continue_()
            return
        legacy_requests.append(route.request.url)
        script = ""
        if legacy_asset == "session.js":
            script = """
                export async function requestJSON(url, options = {}) {
                    const response = await fetch(url, options);
                    const data = await response.json();
                    if (!response.ok) {
                        const error = new Error(data.error);
                        error.status = response.status;
                        throw error;
                    }
                    return data;
                }
                export function postJSON(url, payload) {
                    return requestJSON(url, {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify(payload),
                    });
                }
                export const authenticatedRequest = requestJSON;
                export function announce() {}
                export function renderAccount() {}
            """
        route.fulfill(content_type="application/javascript", body=script)

    page.route(f"{fastapi_server}/static/js/**", legacy_script)
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    with page.expect_response(
        lambda response: response.url == f"{fastapi_server}/register"
        and response.request.method == "POST"
    ) as response:
        page.get_by_label("Confirm password", exact=True).press("Enter")
    registration = response.value
    headers = registration.request.all_headers()
    assert registration.status == 201, {
        "response": registration.text(),
        "origin": headers.get("origin"),
        "referer": headers.get("referer"),
        "csrf": headers.get("x-csrf-protection"),
    }
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    assert not legacy_requests


def test_registration_can_recover_from_normalized_email_username_collision(
    page, fastapi_server, registered_account
):
    suffix = uuid4().hex[:12]
    page.goto(f"{fastapi_server}/register")
    fill_registration(
        page,
        {
            "username": registered_account["email"].replace("@example.com", "@EXAMPLE.COM"),
            "email": f"other_{suffix}@example.com",
            "password": PASSWORD,
        },
    )
    with page.expect_response(
        lambda response: response.url == f"{fastapi_server}/register"
        and response.request.method == "POST"
    ) as rejected:
        page.get_by_role("button", name="Create account", exact=True).click()
    assert rejected.value.status == 400
    expect(page.locator("#errorAlert")).to_contain_text("Username or email already exists")
    expect(page).to_have_url(f"{fastapi_server}/register")
    page.get_by_label("Username", exact=True).fill(f"new_{suffix}")
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_label("Confirm password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")


def test_dashboard_avoids_cached_login_redirect(page, fastapi_server, registered_account):
    login_through_form(page, fastapi_server, registered_account)
    login_redirects = []

    def stop_redirect(route):
        login_redirects.append(route.request.url)
        route.abort()

    page.route(
        f"{fastapi_server}/static/js/auth.js*",
        lambda route: route.fulfill(
            content_type="application/javascript",
            body='window.location.replace("/login");',
        ),
    )
    page.route(f"{fastapi_server}/login*", stop_redirect)
    page.goto(f"{fastapi_server}/dashboard")
    expect(page.locator("#account-name")).to_contain_text(registered_account["username"])
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")
    assert not login_redirects


def test_delayed_anonymous_session_check_preserves_new_session(
    page, fastapi_server, registered_account
):
    session_url = f"{fastapi_server}/users/me"

    def deliver_old_response_after_new_session(route):
        assert "cookie" not in route.request.all_headers()
        anonymous_response = route.fetch()
        assert anonymous_response.status == 401
        page.context.add_cookies(
            [
                {
                    "name": "access_token",
                    "value": create_access_token(UUID(registered_account["id"]), 0),
                    "url": fastapi_server,
                    "httpOnly": True,
                    "sameSite": "Lax",
                }
            ]
        )
        route.fulfill(response=anonymous_response)

    page.route(session_url, deliver_old_response_after_new_session, times=1)
    with page.expect_response(session_url) as delayed_response:
        page.goto(fastapi_server)
    delayed_response.value.finished()
    page.goto(f"{fastapi_server}/dashboard")
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    expect(page.locator("#account-name")).to_contain_text(registered_account["username"])


def test_registration_waits_for_submit_handler(page, fastapi_server, account_data):
    pending_scripts = []
    submitted = []
    page.route("**/js/auth.js", lambda route: pending_scripts.append(route), times=1)
    page.on(
        "request",
        lambda request: submitted.append(request) if request.method == "POST" else None,
    )
    page.goto(f"{fastapi_server}/register", wait_until="commit")
    fill_registration(page, account_data)
    button = page.get_by_role("button", name="Create account", exact=True)
    expect(button).to_be_disabled()
    page.get_by_label("Confirm password", exact=True).press("Enter")
    assert not submitted
    assert len(pending_scripts) == 1
    pending_scripts[0].continue_()
    expect(button).to_be_enabled()
    with page.expect_response(
        lambda response: response.url == f"{fastapi_server}/register"
        and response.request.method == "POST"
    ) as response:
        page.get_by_label("Confirm password", exact=True).press("Enter")
    assert response.value.status == 201
    expect(page).to_have_url(f"{fastapi_server}/dashboard")


def test_service_worker_retires_without_deleting_cached_data(page, fastapi_server):
    page.goto(fastapi_server)
    page.evaluate("""async () => {
        const cache = await caches.open("test-preserved-data");
        await cache.put("/preserved-data", new Response("keep this data"));
        await navigator.serviceWorker.register("/sw.js");
    }""")
    page.wait_for_function("""async () =>
        (await navigator.serviceWorker.getRegistrations()).length === 0
    """)
    assert page.evaluate("""async () =>
        (await caches.match("/preserved-data")).text()
    """) == "keep this data"
    page.reload()
    expect(page.get_by_role("heading", name="Welcome to the Calculations App")).to_be_visible()


def test_registration_opens_limited_dashboard_then_confirmation_unlocks_calculator(
    page, fastapi_server, account_data, db_session
):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    expect(page.locator("#verificationNotice")).to_be_visible()
    expect(
        page.get_by_role("button", name="Save calculation", exact=True)
    ).to_be_hidden()
    stored = db_session.query(User).filter_by(username=account_data["username"]).one()
    assert verify_password(account_data["password"], stored.password_hash)
    assert page.evaluate("localStorage.getItem('access_token')") is None
    cookies = page.context.cookies()
    assert any(
        cookie["name"] == "access_token" and cookie["httpOnly"] for cookie in cookies
    )
    assert "access_token" not in page.evaluate("document.cookie")
    link = captured_link(account_data["email"], "Confirm your email")
    page.goto(link)
    expect(page).to_have_url(f"{fastapi_server}/verify-email")
    # Opening a link does not consume it.
    db_session.refresh(stored)
    assert not stored.is_verified
    page.get_by_role("button", name="Confirm email", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    expect(
        page.get_by_role("button", name="Save calculation", exact=True)
    ).to_be_visible()
    expect(page.locator("#verificationNotice")).to_be_hidden()
    page.reload()
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/confirmed-dashboard.png", full_page=True)


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("Username", "ab", "Username must be between 3 and 50"),
        ("Email", "invalid", "valid email address"),
        ("Password", "too short", "between 15 and 128"),
        ("Password", "x" * 129, "between 15 and 128"),
        ("Confirm password", "does not match", "Passwords do not match"),
    ],
)
def test_registration_client_validation(
    page, fastapi_server, account_data, field, value, message
):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    page.get_by_label(field, exact=True).fill(value)
    submitted = []
    page.on(
        "request",
        lambda request: submitted.append(request) if request.method == "POST" else None,
    )
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text(message)
    expect(page.get_by_label(field, exact=True)).to_have_attribute(
        "aria-invalid", "true"
    )
    assert not submitted


@pytest.mark.parametrize("identifier", ["username", "email"])
def test_sign_in_reload_and_logout(
    page, fastapi_server, registered_account, identifier
):
    login_through_form(
        page, fastapi_server, registered_account, registered_account[identifier]
    )
    page.reload()
    expect(page.locator("#account-name")).to_contain_text(
        registered_account["username"]
    )
    page.goto(f"{fastapi_server}/register")
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    page.get_by_role("button", name="Log out").click()
    expect(page).to_have_url(f"{fastapi_server}/login")
    assert not any(
        cookie["name"] == "access_token" for cookie in page.context.cookies()
    )


def test_profile_and_password_change_flow(
    page, fastapi_server, registered_account, db_session
):
    login_through_form(page, fastapi_server, registered_account)
    page.get_by_role("link", name="Profile", exact=True).click()
    profile = page.locator("#profileForm")
    profile.get_by_label("First name (optional)", exact=True).fill("Updated")
    profile.get_by_label("Username", exact=True).fill(
        registered_account["username"] + "_new"
    )
    profile.get_by_label("Current password for username or email changes").fill(
        PASSWORD
    )
    profile.get_by_role("button", name="Save profile").click()
    expect(page.locator("#successAlert")).to_contain_text(
        "Profile updated successfully"
    )
    page.reload()
    expect(profile.get_by_label("First name (optional)", exact=True)).to_have_value(
        "Updated"
    )
    form = page.locator("#passwordForm")
    form.get_by_label("Current password", exact=True).fill("wrong")
    form.get_by_label("New password", exact=True).fill(NEW_PASSWORD)
    form.get_by_label("Confirm new password", exact=True).fill(NEW_PASSWORD)
    form.get_by_role("button", name="Change password").click()
    expect(page.locator("#errorAlert")).to_contain_text("Current password is incorrect")
    form.get_by_label("Current password", exact=True).fill(PASSWORD)
    form.get_by_label("New password", exact=True).fill(NEW_PASSWORD)
    form.get_by_label("Confirm new password", exact=True).fill(NEW_PASSWORD)
    form.get_by_role("button", name="Change password").click()
    expect(page).to_have_url(f"{fastapi_server}/login?session=password_changed")
    page.get_by_label("Email or username").fill(registered_account["email"])
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Log in", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Invalid username or password")
    page.get_by_label("Password", exact=True).fill(NEW_PASSWORD)
    page.get_by_role("button", name="Log in", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")


def test_forgot_password_email_and_single_use_reset(
    page, fastapi_server, registered_account
):
    page.goto(f"{fastapi_server}/login")
    page.get_by_role("link", name="Forgot password?", exact=True).click()
    page.get_by_label("Email", exact=True).fill(registered_account["email"])
    page.get_by_role("button", name="Send reset link").click()
    expect(page.locator("#successAlert")).to_contain_text("If an account exists")
    link = captured_link(registered_account["email"], "Reset your password")
    page.goto(link)
    expect(page).to_have_url(f"{fastapi_server}/reset-password")
    page.get_by_label("New password", exact=True).fill(NEW_PASSWORD)
    page.get_by_label("Confirm new password", exact=True).fill("wrong confirmation")
    page.get_by_role("button", name="Reset password", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Passwords do not match")
    page.get_by_label("Confirm new password", exact=True).fill(NEW_PASSWORD)
    page.get_by_role("button", name="Reset password", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/login?session=password_reset")
    login_through_form(
        page, fastapi_server, {**registered_account, "password": NEW_PASSWORD}
    )
    page.goto(link)
    page.get_by_label("New password", exact=True).fill(PASSWORD)
    page.get_by_label("Confirm new password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Reset password", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("invalid or expired")


def test_email_change_waits_for_confirmation(page, fastapi_server, registered_account):
    login_through_form(page, fastapi_server, registered_account)
    page.goto(f"{fastapi_server}/profile")
    new_email = f"changed_{uuid4().hex}@example.com"
    profile = page.locator("#profileForm")
    profile.get_by_label("Email", exact=True).fill(new_email)
    profile.get_by_label("Current password for username or email changes").fill(
        PASSWORD
    )
    profile.get_by_role("button", name="Save profile").click()
    expect(page.locator("#pendingEmail")).to_contain_text(new_email)
    expect(page.locator("#currentEmail")).to_have_text(registered_account["email"])
    page.goto(captured_link(new_email, "Confirm your new email"))
    page.get_by_role("button", name="Confirm email", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/login?session=email_changed")
    login_through_form(page, fastapi_server, {**registered_account, "email": new_email})


@pytest.mark.parametrize("token_kind", ["invalid", "expired"])
def test_invalid_sessions_redirect(
    page, fastapi_server, registered_account, token_kind
):
    token = (
        "invalid"
        if token_kind == "invalid"
        else create_access_token(
            UUID(registered_account["id"]), 0, timedelta(seconds=-1)
        )
    )
    page.context.add_cookies(
        [
            {
                "name": "access_token",
                "value": token,
                "url": fastapi_server,
                "httpOnly": True,
            }
        ]
    )
    page.goto(f"{fastapi_server}/profile")
    expect(page).to_have_url(f"{fastapi_server}/login?session=expired")
    expect(page.locator("#globalMessage")).to_contain_text("Your session has expired")


def test_profile_mobile_and_keyboard_access(page, fastapi_server, registered_account):
    login_through_form(page, fastapi_server, registered_account)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{fastapi_server}/profile")
    expect(page.get_by_role("heading", name="Your profile")).to_be_visible()
    expect(page.locator("#profile-username")).to_be_visible()
    page.locator("#profile-username").focus()
    page.keyboard.press("Tab")
    expect(page.locator("#profile-email")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/profile-mobile.png", full_page=True)


def test_resend_refreshes_a_stale_unverified_dashboard(
    page, fastapi_server, registered_account
):
    user = login_through_form(page, fastapi_server, registered_account)["user"]
    page.route(
        f"{fastapi_server}/users/me",
        lambda route: route.fulfill(json={**user, "is_verified": False}),
        times=1,
    )
    page.goto(f"{fastapi_server}/dashboard")
    expect(page.locator("#verificationNotice")).to_be_visible()
    expect(
        page.get_by_role("button", name="Save calculation", exact=True)
    ).to_be_hidden()
    with page.expect_response(f"{fastapi_server}/users/me/verification") as response:
        page.get_by_role("button", name="Resend confirmation", exact=True).click()
    assert response.value.status == 200
    expect(page.locator("#globalMessage")).to_contain_text("already confirmed")
    expect(page.locator("#verificationNotice")).to_be_hidden()
    expect(
        page.get_by_role("button", name="Save calculation", exact=True)
    ).to_be_visible()


def test_resend_displays_cooldown_then_allows_retry(page, fastapi_server, account_data):
    page.goto(f"{fastapi_server}/register")
    fill_registration(page, account_data)
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/dashboard")
    page.route(
        f"{fastapi_server}/users/me/verification",
        lambda route: route.fulfill(
            status=429,
            headers={"Retry-After": "2"},
            json={"error": "Please wait before requesting another confirmation email."},
        ),
        times=1,
    )
    page.clock.install()
    button = page.locator("#resendVerification")
    button.click()
    expect(page.locator("#globalMessage")).to_contain_text("Try again in 2 seconds")
    expect(button).to_be_disabled()
    expect(button).to_have_text("Resend in 2s")
    page.clock.fast_forward(2000)
    expect(button).to_be_enabled()
    expect(button).to_have_text("Resend confirmation")
    with page.expect_response(f"{fastapi_server}/users/me/verification") as response:
        button.click()
    assert response.value.status == 202
    expect(page.locator("#globalMessage")).to_contain_text(
        "Confirmation email requested"
    )
