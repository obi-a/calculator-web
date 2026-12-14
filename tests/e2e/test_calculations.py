"""Verify saved calculations through the browser, API, and PostgreSQL."""

from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import requests
from playwright.sync_api import expect

from app.auth.security import create_access_token
from app.models.calculation import Calculation
from tests.e2e.helpers import login_through_form, register_verified
from tests.helpers import PASSWORD

pytestmark = pytest.mark.e2e


@pytest.fixture
def signed_in(page, fastapi_server, registered_account):
    return login_through_form(page, fastapi_server, registered_account)


@pytest.fixture
def dashboard(page, fastapi_server, signed_in):
    with page.expect_response(f"{fastapi_server}/calculations") as response:
        page.get_by_role("link", name="My calculations", exact=True).click()
    assert response.value.status == 200
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")
    assert "authorization" not in response.value.request.headers
    assert "cookie" in response.value.request.all_headers()
    return signed_in


def fill_calculation(page, a="10", b="2", operation="add"):
    page.get_by_label("Operation type", exact=True).select_option(operation)
    page.get_by_label("First number", exact=True).fill(a)
    page.get_by_label("Second number", exact=True).fill(b)


def create_saved_calculation(base_url, token_data, **changes):
    response = requests.post(
        f"{base_url}/calculations",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
        json={
            "a": 10,
            "b": 2,
            "type": "add",
            "user_id": token_data["user"]["id"],
            **changes,
        },
        timeout=10,
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    ("operation", "label", "result"),
    [
        ("add", "Addition", 12),
        ("subtract", "Subtraction", 8),
        ("multiply", "Multiplication", 20),
        ("divide", "Division", 5),
    ],
)
def test_calculation_bread(
    page, fastapi_server, dashboard, db_session, operation, label, result
):
    fill_calculation(page, operation=operation)
    with page.expect_response(
        lambda response: response.request.method == "POST"
        and response.url == f"{fastapi_server}/calculations"
    ) as response:
        page.get_by_role("button", name="Save calculation", exact=True).click()
    assert response.value.status == 201
    created = response.value.json()
    assert response.value.request.post_data_json == {
        "a": 10,
        "b": 2,
        "type": operation,
        "user_id": dashboard["user"]["id"],
    }
    expect(page.get_by_role("status")).to_have_text(
        f"Calculation saved successfully. Result: {result}"
    )
    row = page.locator(f'tr[data-id="{created["id"]}"]')
    expect(row.get_by_role("cell")).to_have_text(
        [label, "10", "2", str(result), "ViewEditDelete"]
    )
    page.reload()
    expect(row).to_be_visible()
    row.get_by_role("link", name="View", exact=True).click()
    expect(page.locator("#calcDetails")).to_contain_text(created["id"])
    expect(page.locator(".calculation-result")).to_have_text(str(result))
    expect(page.locator("#calcDetails dd")).to_have_text(
        [str(result), label, "10", "2", created["id"]]
    )
    page.get_by_role("link", name="Edit calculation", exact=True).click()
    expect(page.get_by_label("First number", exact=True)).to_have_value("10")
    fill_calculation(page, a="6", b="7", operation="multiply")
    with page.expect_response(
        lambda response: response.request.method == "PUT"
    ) as response:
        page.get_by_role("button", name="Save changes", exact=True).click()
    assert response.value.status == 200
    assert response.value.request.post_data_json == {
        "a": 6,
        "b": 7,
        "type": "multiply",
        "user_id": dashboard["user"]["id"],
    }
    expect(page.get_by_role("status")).to_have_text(
        "Calculation updated successfully. Result: 42"
    )
    page.reload()
    expect(page.get_by_label("First number", exact=True)).to_have_value("6")
    expect(page.get_by_label("Second number", exact=True)).to_have_value("7")
    expect(page.get_by_label("Operation type", exact=True)).to_have_value("multiply")
    expect(page.locator("#savedResult")).to_have_text("42")
    stored = db_session.get(Calculation, UUID(created["id"]))
    assert (stored.a, stored.b, stored.type, stored.result) == (6, 7, "multiply", 42)
    page.get_by_role("link", name="View saved calculation", exact=True).click()
    expect(page.locator(".calculation-result")).to_have_text("42")
    if operation == "add":
        Path("test-results").mkdir(exist_ok=True)
        page.screenshot(path="test-results/calculation-details.png", full_page=True)
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(
        lambda response: response.request.method == "DELETE"
    ) as response:
        page.get_by_role("button", name="Delete calculation", exact=True).click()
    assert response.value.status == 204
    # The API suite checks the empty body; Chromium omits 204 response bodies.
    expect(page.get_by_role("status")).to_contain_text(
        "Calculation deleted successfully."
    )
    db_session.expire_all()
    assert db_session.get(Calculation, UUID(created["id"])) is None
    page.get_by_role("link", name="Back to my calculations", exact=True).click()
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")


@pytest.mark.parametrize(
    ("a", "b", "operation", "result"),
    [
        ("-2.5", "1e1", "add", "7.5"),
        ("0", "-2", "divide", "0"),
    ],
)
def test_valid_numeric_inputs(page, dashboard, a, b, operation, result):
    fill_calculation(page, a, b, operation)
    page.get_by_role("button", name="Save calculation", exact=True).click()
    expect(page.get_by_role("status")).to_have_text(
        f"Calculation saved successfully. Result: {result}"
    )


@pytest.mark.parametrize("editing", [False, True], ids=["add", "edit"])
@pytest.mark.parametrize(
    ("a", "b", "operation", "message"),
    [
        ("", "2", "add", "Enter a finite number"),
        ("10", " ", "add", "Enter a finite number"),
        ("12abc", "2", "add", "Enter a finite number"),
        ("NaN", "2", "add", "Enter a finite number"),
        ("10", "Infinity", "add", "Enter a finite number"),
        ("1e309", "2", "add", "Enter a finite number"),
        ("10", "-0", "divide", "Division by zero"),
        ("1e308", "1e308", "multiply", "Calculation result must be finite"),
        ("10", "2", "modulus", "Choose a valid operation"),
    ],
)
def test_client_validation(
    page, fastapi_server, dashboard, db_session, editing, a, b, operation, message
):
    saved = None
    if editing:
        saved = create_saved_calculation(fastapi_server, dashboard)
        page.goto(f"{fastapi_server}/dashboard/edit/{saved['id']}")
        expect(page.get_by_label("First number", exact=True)).to_have_value("10")
    fill_calculation(page, a, b, operation if operation != "modulus" else "add")
    if operation == "modulus":
        page.get_by_label("Operation type", exact=True).evaluate(
            "select => { const option = new Option('Invalid', 'modulus'); select.add(option); select.value = 'modulus'; }"
        )
    submitted = []
    page.on(
        "request",
        lambda request: submitted.append(request)
        if request.method in {"POST", "PUT"}
        else None,
    )
    page.get_by_role(
        "button", name="Save changes" if editing else "Save calculation", exact=True
    ).click()
    expect(page.get_by_role("alert")).to_contain_text(message)
    expect(page.locator('[aria-invalid="true"]')).to_be_focused()
    assert submitted == []
    assert db_session.query(Calculation).count() == int(editing)
    if saved:
        assert db_session.get(Calculation, UUID(saved["id"])).result == 12
    assert any(cookie["name"] == "access_token" for cookie in page.context.cookies())
    assert page.evaluate("localStorage.getItem('access_token')") is None


def test_browse_isolation_and_foreign_records(
    page, fastapi_server, dashboard, db_session
):
    own = create_saved_calculation(fastapi_server, dashboard)
    suffix = uuid4().hex[:12]
    credentials = {
        "username": f"other_{suffix}",
        "email": f"other_{suffix}@example.com",
        "password": PASSWORD,
    }
    register_verified(fastapi_server, credentials)
    response = requests.post(
        f"{fastapi_server}/users/login",
        json={"username": credentials["username"], "password": PASSWORD},
        timeout=10,
    )
    assert response.status_code == 200
    other = create_saved_calculation(fastapi_server, response.json(), a=100, b=5)
    page.reload()
    expect(page.locator("#calculationsTable tr")).to_have_count(1)
    expect(page.locator(f'tr[data-id="{own["id"]}"]')).to_be_visible()
    expect(page.locator(f'tr[data-id="{other["id"]}"]')).to_have_count(0)
    for action in ("view", "edit"):
        with page.expect_response(
            f"{fastapi_server}/calculations/{other['id']}"
        ) as response:
            page.goto(f"{fastapi_server}/dashboard/{action}/{other['id']}")
        assert response.value.status == 404
        expect(page.get_by_role("alert")).to_have_text("Calculation not found")
        expect(page.locator("#errorState")).to_be_visible()
        expect(page.locator("#editCard, #calculationCard")).to_be_hidden()
    assert db_session.query(Calculation).count() == 2


def test_delete_confirmation_and_other_records_survive(
    page, fastapi_server, dashboard, db_session
):
    first = create_saved_calculation(fastapi_server, dashboard)
    second = create_saved_calculation(fastapi_server, dashboard, a=50, b=2)
    page.reload()
    row = page.locator(f'tr[data-id="{first["id"]}"]')
    expect(row).to_be_visible()
    deletions = []
    page.on(
        "request",
        lambda request: deletions.append(request)
        if request.method == "DELETE"
        else None,
    )
    page.once("dialog", lambda dialog: dialog.dismiss())
    row.get_by_role("button", name="Delete", exact=True).click()
    expect(row).to_be_visible()
    assert deletions == []
    page.once("dialog", lambda dialog: dialog.accept())
    row.get_by_role("button", name="Delete", exact=True).click()
    expect(row).to_have_count(0)
    expect(page.get_by_role("status")).to_have_text("Calculation deleted successfully.")
    page.reload()
    expect(page.locator("#calculationsTable tr")).to_have_count(1)
    expect(page.locator(f'tr[data-id="{second["id"]}"]')).to_be_visible()
    assert db_session.get(Calculation, UUID(first["id"])) is None
    assert db_session.get(Calculation, UUID(second["id"])).result == 52


@pytest.mark.parametrize("action", ["view", "edit"])
def test_missing_calculation(page, fastapi_server, signed_in, action):
    with page.expect_response(
        lambda response: "/calculations/" in response.url
    ) as response:
        page.goto(f"{fastapi_server}/dashboard/{action}/{uuid4()}")
    assert response.value.status == 404
    expect(page.get_by_role("alert")).to_have_text("Calculation not found")
    expect(page.locator("#errorState")).to_be_visible()
    expect(page.get_by_role("button", name="Try again")).to_be_enabled()


@pytest.mark.parametrize(
    "path", ["/dashboard", f"/dashboard/view/{uuid4()}", f"/dashboard/edit/{uuid4()}"]
)
@pytest.mark.parametrize("token_kind", ["missing", "invalid", "expired"])
def test_protected_pages_reject_invalid_sessions(
    page, fastapi_server, registered_account, path, token_kind
):
    token = None if token_kind == "missing" else "invalid-token"
    if token_kind == "expired":
        token = create_access_token(
            UUID(registered_account["id"]), 0, timedelta(seconds=-1)
        )
    if token:
        # Set the cookie before navigation, without a homepage session check.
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
    protected_url = f"{fastapi_server}{path}"
    location = "/login" + ("?session=expired" if token else "")
    with page.expect_response(
        lambda response: response.url == protected_url
        and response.request.is_navigation_request()
    ) as navigation:
        page.goto(protected_url)
    assert navigation.value.status == 303
    assert navigation.value.headers["location"] == location
    if token:
        expect(page.locator("#globalMessage")).to_contain_text("Your session has expired")
    expect(page).to_have_url(f"{fastapi_server}{location}")
    assert page.evaluate("localStorage.getItem('access_token')") is None


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
@pytest.mark.parametrize("status", [400, 403, 500])
def test_api_error_feedback_and_retry(
    page, fastapi_server, dashboard, db_session, method, status
):
    saved = None
    if method in {"PUT", "DELETE"}:
        saved = create_saved_calculation(fastapi_server, dashboard)
        page.goto(
            f"{fastapi_server}/dashboard/{'edit' if method == 'PUT' else 'view'}/{saved['id']}"
        )
        expect(page.locator("#editCard, #calculationCard")).to_be_visible()
    if method != "DELETE":
        fill_calculation(page, "6", "7", "multiply")
    path = f"{fastapi_server}/calculations" + (f"/{saved['id']}" if saved else "")

    def fail_request(route):
        if route.request.method == method:
            route.fulfill(
                status=status, json={"error": "Calculation request was rejected."}
            )
        else:
            route.continue_()

    page.route(path, fail_request)
    button = page.get_by_role(
        "button",
        name={
            "POST": "Save calculation",
            "PUT": "Save changes",
            "DELETE": "Delete calculation",
        }[method],
        exact=True,
    )
    if method == "DELETE":
        page.once("dialog", lambda dialog: dialog.accept())
    button.click()
    expect(page.get_by_role("alert")).to_have_text("Calculation request was rejected.")
    expect(button).to_be_enabled()
    assert any(cookie["name"] == "access_token" for cookie in page.context.cookies())
    assert page.evaluate("localStorage.getItem('access_token')") is None
    assert db_session.query(Calculation).count() == int(saved is not None)
    if saved:
        assert db_session.get(Calculation, UUID(saved["id"])).result == 12
    page.unroute(path, fail_request)
    if method == "DELETE":
        page.once("dialog", lambda dialog: dialog.accept())
    button.click()
    expect(page.get_by_role("status")).to_contain_text("successfully")


def test_expired_session_during_request(
    page, fastapi_server, dashboard, registered_account
):
    expired = create_access_token(
        UUID(registered_account["id"]), 0, timedelta(seconds=-1)
    )
    page.context.add_cookies(
        [
            {
                "name": "access_token",
                "value": expired,
                "url": fastapi_server,
                "httpOnly": True,
            }
        ]
    )
    fill_calculation(page)
    page.get_by_role("button", name="Save calculation", exact=True).click()
    expect(page).to_have_url(f"{fastapi_server}/login?session=expired")
    expect(page.locator("#globalMessage")).to_have_text(
        "Your session has expired. Please log in again."
    )
    assert page.evaluate("localStorage.getItem('access_token')") is None


@pytest.mark.parametrize("failure", ["server", "network"])
def test_browse_failure_can_be_retried(page, fastapi_server, dashboard, failure):
    path = f"{fastapi_server}/calculations"

    def fail_browse(route):
        if failure == "server":
            route.fulfill(
                status=503, json={"error": "History is temporarily unavailable."}
            )
        else:
            route.abort()

    page.route(path, fail_browse)
    page.get_by_role("button", name="Reload history").click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.locator("#calculationsTable")).to_contain_text(
        "Unable to load calculations"
    )
    assert any(cookie["name"] == "access_token" for cookie in page.context.cookies())
    assert page.evaluate("localStorage.getItem('access_token')") is None
    page.unroute(path, fail_browse)
    page.get_by_role("button", name="Reload history").click()
    expect(page.locator("#calculationsTable")).to_contain_text("No calculations yet.")
    expect(page.get_by_role("alert")).to_be_hidden()


def test_dashboard_mobile_layout(page, dashboard):
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.get_by_label("First number", exact=True)).to_be_visible()
    expect(
        page.get_by_role("button", name="Save calculation", exact=True)
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/calculations-mobile.png", full_page=True)


def test_edit_preview_does_not_save_changes(
    page, fastapi_server, dashboard, db_session
):
    saved = create_saved_calculation(fastapi_server, dashboard)
    page.goto(f"{fastapi_server}/dashboard/edit/{saved['id']}")
    expect(page.locator("#savedResult")).to_have_text("12")
    fill_calculation(page, "6", "7", "multiply")
    expect(page.locator("#previewResult")).to_have_text("6 × 7 = 42")
    expect(page.locator("#savedResult")).to_have_text("12")
    record = db_session.get(Calculation, UUID(saved["id"]))
    assert (record.a, record.b, record.type) == (10, 2, "add")
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/edit-calculation.png", full_page=True)
    fill_calculation(page, "6", "0", "divide")
    expect(page.locator("#previewResult")).to_have_text(
        "Enter two valid numbers to preview the result."
    )
    expect(page.get_by_role("alert")).to_be_hidden()
