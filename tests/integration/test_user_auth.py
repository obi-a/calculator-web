"""Account lifecycle security against PostgreSQL and the real HTTP routes."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID

import bcrypt
import pytest
from sqlalchemy import select

from app.auth.security import verify_password
from app.auth.tokens import digest_token
from app.config import settings
from app.errors import AccountError
from app.models.account_token import AccountToken
from app.models.user import User
from app.services.accounts import reset_password
from tests.conftest import TestingSessionLocal
from tests.helpers import NEW_PASSWORD, PASSWORD, email_token, register_and_login

BROWSER_HEADERS = {"Origin": "http://testserver", "X-CSRF-Protection": "1"}
DATA = {"username": "alice", "email": "alice@example.com", "password": PASSWORD}


def browser_account(client):
    response = client.post("/register", json=DATA, headers=BROWSER_HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_browser_registration_cookie_and_confirmation_gate(api_client, db_session):
    user = browser_account(api_client)
    assert not user["is_verified"]
    assert "access_token" not in user and "password_hash" not in user
    cookie = api_client.cookies.get("access_token")
    assert cookie
    response = api_client.get("/users/me")
    assert response.json()["id"] == user["id"]
    assert api_client.get("/dashboard").status_code == 200
    assert api_client.get("/calculations").status_code == 403
    raw = email_token(api_client.outbox[-1])
    stored = db_session.scalar(select(AccountToken))
    assert stored.digest == digest_token(raw) and stored.digest != raw
    assert (
        api_client.post(
            "/users/verify-email", json={"token": raw}, headers=BROWSER_HEADERS
        ).status_code
        == 204
    )
    assert api_client.get("/calculations").json() == []
    assert (
        api_client.post(
            "/users/verify-email", json={"token": raw}, headers=BROWSER_HEADERS
        ).status_code
        == 400
    )
    saved = db_session.get(User, UUID(user["id"]))
    assert saved.password_hash.startswith("$argon2id$")
    assert verify_password(PASSWORD, saved.password_hash)


def test_cookie_attributes_and_production_configuration(api_client, monkeypatch):
    response = api_client.post("/register", json=DATA, headers=BROWSER_HEADERS)
    cookie = response.headers["set-cookie"].lower()
    assert (
        "httponly" in cookie and "samesite=lax" in cookie and "max-age=1800" in cookie
    )
    assert "domain=" not in cookie and "path=/" in cookie
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, JWT_SECRET_KEY="short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="production")
    secure = Settings(
        _env_file=None,
        APP_ENV="production",
        APP_ORIGIN="https://calculator.example",
        SESSION_COOKIE_SECURE=True,
        SMTP_SECURITY="starttls",
    )
    assert secure.SESSION_COOKIE_SECURE


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://evil.example", "X-CSRF-Protection": "1"},
        {"Origin": "http://testserver"},
        {"Origin": "null", "X-CSRF-Protection": "1"},
    ],
)
def test_browser_auth_requires_csrf_protection(api_client, headers):
    assert api_client.post("/register", json=DATA, headers=headers).status_code == 403
    assert not api_client.outbox


def test_cookie_profile_writes_require_csrf(api_client):
    browser_account(api_client)
    assert (
        api_client.patch("/users/me", json={"first_name": "Changed"}).status_code == 403
    )
    assert api_client.post("/logout").status_code == 403


def test_logout_clears_cookie_and_protected_pages_redirect(api_client):
    assert api_client.get("/profile", follow_redirects=False).status_code == 303
    browser_account(api_client)
    assert (
        api_client.get("/login", follow_redirects=False).headers["location"]
        == "/dashboard"
    )
    response = api_client.post("/logout", headers=BROWSER_HEADERS)
    assert response.status_code == 204
    assert api_client.cookies.get("access_token") is None
    assert api_client.get("/users/me").status_code == 401


@pytest.mark.parametrize("field", ["username", "email"])
def test_duplicate_registration_rollback(api_client, db_session, field):
    api_client.post("/users/register", json=DATA)
    duplicate = {
        **DATA,
        "username": "bob",
        "email": "bob@example.com",
        field: DATA[field],
    }
    assert api_client.post("/users/register", json=duplicate).status_code == 400
    assert db_session.query(User).count() == 1
    assert (
        api_client.post(
            "/users/register",
            json={**DATA, "username": "bob", "email": "bob@example.com"},
        ).status_code
        == 201
    )


@pytest.mark.parametrize("password", ["x" * 15, "x" * 128, "é" * 100])
def test_password_boundaries_and_no_truncation(api_client, password):
    assert (
        api_client.post(
            "/users/register", json={**DATA, "password": password}
        ).status_code
        == 201
    )
    assert (
        api_client.post(
            "/users/login", json={"username": DATA["email"], "password": password}
        ).status_code
        == 200
    )
    suffix = api_client.post(
        "/users/login", json={"username": DATA["email"], "password": password + "!"}
    )
    assert suffix.status_code in {400, 401}


def test_profile_updates_persist_and_sensitive_fields_need_password(
    api_client, authenticated, db_session
):
    user, headers = authenticated
    assert (
        api_client.patch(
            "/users/me", json={"username": "updated"}, headers=headers
        ).status_code
        == 400
    )
    response = api_client.patch(
        "/users/me",
        json={
            "username": "updated",
            "first_name": " Alice ",
            "last_name": None,
            "current_password": PASSWORD,
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["username"] == "updated"
    db_session.expire_all()
    stored = db_session.get(User, UUID(user["id"]))
    assert stored.first_name == "Alice" and stored.last_name is None
    assert (
        api_client.post(
            "/users/login", json={"username": "updated", "password": PASSWORD}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"password_hash": "injected"},
        {"is_verified": True},
        {"id": "other"},
        {"token_version": 0},
        {"is_active": False},
    ],
)
def test_profile_prevents_mass_assignment(api_client, authenticated, payload):
    _, headers = authenticated
    assert (
        api_client.patch("/users/me", json=payload, headers=headers).status_code == 400
    )


def test_email_change_keeps_old_address_until_confirmed_and_revokes_sessions(
    api_client, authenticated, db_session
):
    user, headers = authenticated
    original = user["email"]
    response = api_client.patch(
        "/users/me",
        json={"email": "new@example.com", "current_password": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["email"] == original
    assert response.json()["pending_email"] == "new@example.com"
    message = next(
        mail for mail in reversed(api_client.outbox) if mail["To"] == "new@example.com"
    )
    raw = email_token(message)
    # Email-change tokens cannot be used as password-reset or signup-confirmation tokens.
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": NEW_PASSWORD}
        ).status_code
        == 400
    )
    assert (
        api_client.post("/users/verify-email", json={"token": raw}).status_code == 400
    )
    assert (
        api_client.post("/users/confirm-email-change", json={"token": raw}).status_code
        == 204
    )
    assert api_client.get("/users/me", headers=headers).status_code == 401
    assert (
        api_client.post(
            "/users/login", json={"username": original, "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            "/users/login", json={"username": "new@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )
    db_session.expire_all()
    assert db_session.get(User, UUID(user["id"])).pending_email is None


def test_email_change_conflict_rolls_back(api_client, authenticated, db_session):
    _, headers = authenticated
    response = api_client.patch(
        "/users/me",
        json={"email": "pending@example.com", "current_password": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    raw = email_token(api_client.outbox[-2])
    api_client.post(
        "/users/register",
        json={**DATA, "username": "other", "email": "pending@example.com"},
    )
    assert (
        api_client.post("/users/confirm-email-change", json={"token": raw}).status_code
        == 400
    )
    assert (
        api_client.get("/users/me", headers=headers).json()["pending_email"]
        == "pending@example.com"
    )


def test_password_change_invalidates_all_sessions_and_pending_links(
    api_client, authenticated, db_session
):
    user, headers = authenticated
    second = api_client.post(
        "/users/login", json={"username": user["username"], "password": PASSWORD}
    ).json()
    api_client.post("/users/forgot-password", json={"email": user["email"]})
    raw = email_token(api_client.outbox[-1])
    old_hash = db_session.get(User, UUID(user["id"])).password_hash
    rejected = api_client.post(
        "/users/me/password",
        json={"current_password": "wrong", "new_password": NEW_PASSWORD},
        headers=headers,
    )
    assert rejected.status_code == 400
    assert api_client.get("/users/me", headers=headers).status_code == 200
    assert db_session.get(User, UUID(user["id"])).password_hash == old_hash
    assert (
        api_client.post(
            "/users/me/password",
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
            headers=headers,
        ).status_code
        == 204
    )
    for token in [headers["Authorization"].split()[1], second["access_token"]]:
        assert (
            api_client.get(
                "/users/me", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 401
        )
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": PASSWORD}
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/users/login", json={"username": user["username"], "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            "/users/login",
            json={"username": user["username"], "password": NEW_PASSWORD},
        ).status_code
        == 200
    )


def test_forgot_password_does_not_disclose_accounts(api_client):
    api_client.post("/users/register", json=DATA)
    known = api_client.post("/users/forgot-password", json={"email": DATA["email"]})
    count = len(api_client.outbox)
    unknown = api_client.post(
        "/users/forgot-password", json={"email": "unknown@example.com"}
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(api_client.outbox) == count


def test_recovery_of_unverified_account_cleans_pending_state(api_client, db_session):
    user = api_client.post("/users/register", json=DATA).json()
    login = api_client.post(
        "/users/login", json={"username": DATA["username"], "password": PASSWORD}
    ).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    api_client.patch(
        "/users/me",
        json={"email": "pending@example.com", "current_password": PASSWORD},
        headers=headers,
    )
    api_client.post("/users/forgot-password", json={"email": DATA["email"]})
    raw = email_token(api_client.outbox[-1])
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": NEW_PASSWORD}
        ).status_code
        == 204
    )
    assert api_client.get("/users/me", headers=headers).status_code == 401
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": PASSWORD}
        ).status_code
        == 400
    )
    db_session.expire_all()
    saved = db_session.get(User, UUID(user["id"]))
    assert (
        saved.is_verified and saved.pending_email is None and saved.token_version == 1
    )
    assert db_session.query(AccountToken).count() == 0


@pytest.mark.parametrize("kind", ["expired", "replaced", "wrong-purpose"])
def test_rejected_recovery_links_preserve_password(api_client, db_session, kind):
    api_client.post("/users/register", json=DATA)
    verification = email_token(api_client.outbox[-1])
    api_client.post("/users/forgot-password", json={"email": DATA["email"]})
    raw = email_token(api_client.outbox[-1])
    if kind == "expired":
        db_session.get(AccountToken, digest_token(raw)).expires_at = datetime.now(
            UTC
        ) - timedelta(seconds=1)
        db_session.commit()
    elif kind == "replaced":
        api_client.post("/users/forgot-password", json={"email": DATA["email"]})
    else:
        raw = verification
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": NEW_PASSWORD}
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/users/login", json={"username": DATA["username"], "password": PASSWORD}
        ).status_code
        == 200
    )


def test_concurrent_recovery_has_exactly_one_winner(api_client, db_session):
    api_client.post("/users/register", json=DATA)
    api_client.post("/users/forgot-password", json={"email": DATA["email"]})
    raw = email_token(api_client.outbox[-1])
    barrier = Barrier(2)

    def redeem():
        with TestingSessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                reset_password(db, raw, NEW_PASSWORD)
                return True
            except AccountError:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: redeem(), range(2)))
    assert sorted(outcomes) == [False, True]


def test_bcrypt_login_upgrades_hash(api_client, db_session):
    user = User(
        username="legacy",
        email="legacy@example.com",
        password_hash=bcrypt.hashpw(b"Legacy123", bcrypt.gensalt()).decode(),
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    db_session.commit()
    assert (
        api_client.post(
            "/users/login", json={"username": "legacy", "password": "Legacy123"}
        ).status_code
        == 200
    )
    db_session.refresh(user)
    assert user.password_hash.startswith("$argon2id$")


def test_throttling_is_independent_of_account_existence(api_client, monkeypatch):
    from limits.storage import MemoryStorage
    from limits.strategies import MovingWindowRateLimiter

    from app.auth import throttle

    monkeypatch.setattr(throttle, "limiter", MovingWindowRateLimiter(MemoryStorage()))
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT", "1/minute")
    assert (
        api_client.post(
            "/users/forgot-password", json={"email": "unknown@example.com"}
        ).status_code
        == 202
    )
    limited = api_client.post(
        "/users/forgot-password", json={"email": "another@example.com"}
    )
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0


def test_email_limits_suppress_known_and_unknown_accounts_identically(
    api_client, monkeypatch
):
    from limits.storage import MemoryStorage
    from limits.strategies import MovingWindowRateLimiter

    from app.auth import throttle

    monkeypatch.setattr(throttle, "limiter", MovingWindowRateLimiter(MemoryStorage()))
    monkeypatch.setattr(settings, "EMAIL_MINUTE_LIMIT", "1/minute")
    api_client.post("/users/register", json=DATA)
    count = len(api_client.outbox)
    assert (
        api_client.post(
            "/users/forgot-password", json={"email": DATA["email"]}
        ).status_code
        == 202
    )
    assert len(api_client.outbox) == count
    assert (
        api_client.post(
            "/users/forgot-password", json={"email": "unknown@example.com"}
        ).status_code
        == 202
    )
    assert (
        api_client.post(
            "/users/forgot-password", json={"email": "unknown@example.com"}
        ).status_code
        == 202
    )
    assert len(api_client.outbox) == count


def test_reset_preserves_other_accounts_and_owned_records(api_client, db_session):
    first, first_headers = register_and_login(api_client, "first")
    second, second_headers = register_and_login(api_client, "second")
    calculation = api_client.post(
        "/calculations",
        json={"a": 10, "b": 2, "type": "add", "user_id": first["id"]},
        headers=first_headers,
    ).json()
    api_client.post("/users/forgot-password", json={"email": first["email"]})
    raw = email_token(api_client.outbox[-1])
    assert (
        api_client.post(
            "/users/reset-password", json={"token": raw, "new_password": NEW_PASSWORD}
        ).status_code
        == 204
    )
    assert api_client.get("/users/me", headers=first_headers).status_code == 401
    assert api_client.get("/users/me", headers=second_headers).status_code == 200
    login = api_client.post(
        "/users/login", json={"username": first["username"], "password": NEW_PASSWORD}
    ).json()
    response = api_client.get(
        f"/calculations/{calculation['id']}",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert response.status_code == 200 and response.json()["result"] == 12


def test_resend_confirmation_replaces_old_link(api_client):
    browser_account(api_client)
    first = email_token(api_client.outbox[-1])
    assert (
        api_client.post(
            "/users/me/verification", json={}, headers=BROWSER_HEADERS
        ).status_code
        == 202
    )
    second = email_token(api_client.outbox[-1])
    assert first != second
    assert (
        api_client.post(
            "/users/verify-email", json={"token": first}, headers=BROWSER_HEADERS
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/users/verify-email", json={"token": second}, headers=BROWSER_HEADERS
        ).status_code
        == 204
    )


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/calculations"),
        ("GET", "/calculations/{id}"),
        ("POST", "/calculations"),
        ("PUT", "/calculations/{id}"),
        ("DELETE", "/calculations/{id}"),
    ],
)
def test_unverified_account_cannot_access_any_saved_calculation_route(
    api_client, method, path
):
    response = api_client.post("/users/register", json=DATA)
    token = api_client.post(
        "/users/login", json={"username": DATA["username"], "password": PASSWORD}
    ).json()["access_token"]
    path = path.replace("{id}", response.json()["id"])
    options = {"headers": {"Authorization": f"Bearer {token}"}}
    if method in {"POST", "PUT"}:
        options["json"] = {
            "a": 1,
            "b": 2,
            "type": "add",
            "user_id": response.json()["id"],
        }
    assert api_client.request(method, path, **options).status_code == 403


def test_email_login_normalizes_domain_like_registration(api_client):
    assert (
        api_client.post(
            "/users/register", json={**DATA, "email": "alice@EXAMPLE.COM"}
        ).status_code
        == 201
    )
    assert (
        api_client.post(
            "/users/login", json={"username": "alice@EXAMPLE.COM", "password": PASSWORD}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "email,username",
    [
        ("alice@example.com", "alice@EXAMPLE.COM"),
        ("alice@bücher.de", "alice@xn--bcher-kva.de"),
    ],
)
@pytest.mark.parametrize("email_first", [True, False])
def test_email_username_collisions_are_rejected_in_both_registration_orders(
    api_client, email, username, email_first
):
    email_owner = {**DATA, "email": email}
    username_owner = {
        "username": username,
        "email": "other@example.com",
        "password": NEW_PASSWORD,
    }
    first, second = (
        (email_owner, username_owner) if email_first else (username_owner, email_owner)
    )
    created = api_client.post("/users/register", json=first)
    assert created.status_code == 201
    message_count = len(api_client.outbox)
    rejected = api_client.post("/users/register", json=second)
    assert rejected.status_code == 400
    assert len(api_client.outbox) == message_count
    for identifier in (first["username"], first["email"]):
        login = api_client.post(
            "/users/login",
            json={"username": identifier, "password": first["password"]},
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == created.json()["id"]


@pytest.mark.parametrize("field", ["username", "email"])
def test_profile_cannot_introduce_normalized_email_username_collision(
    api_client, authenticated, field
):
    user, headers = authenticated
    other = {
        **DATA,
        "username": "other" if field == "username" else "alice@EXAMPLE.COM",
    }
    if field == "email":
        other["email"] = "other@example.com"
    assert api_client.post("/users/register", json=other).status_code == 201
    message_count = len(api_client.outbox)
    value = "alice@EXAMPLE.COM" if field == "username" else "alice@example.com"
    response = api_client.patch(
        "/users/me",
        json={field: value, "current_password": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 400
    assert len(api_client.outbox) == message_count
    current = api_client.get("/users/me", headers=headers).json()
    assert current["username"] == user["username"]
    assert current["email"] == user["email"]
    assert current["pending_email"] is None


def test_email_confirmation_rechecks_normalized_username_collision(
    api_client, authenticated, db_session
):
    user, headers = authenticated
    staged = api_client.patch(
        "/users/me",
        json={"email": "pending@example.com", "current_password": PASSWORD},
        headers=headers,
    )
    assert staged.status_code == 200
    raw = email_token(api_client.outbox[-2])
    assert api_client.post(
        "/users/register",
        json={**DATA, "username": "pending@EXAMPLE.COM"},
    ).status_code == 201
    message_count = len(api_client.outbox)
    response = api_client.post("/users/confirm-email-change", json={"token": raw})
    assert response.status_code == 400
    assert len(api_client.outbox) == message_count
    current = api_client.get("/users/me", headers=headers).json()
    assert current["email"] == user["email"]
    assert current["pending_email"] == "pending@example.com"
    assert db_session.get(AccountToken, digest_token(raw)) is not None


def test_email_shaped_username_preserves_spelling_and_local_part_case(api_client):
    first = api_client.post(
        "/users/register", json={**DATA, "email": "Alice@example.com"}
    )
    assert first.status_code == 201
    second = api_client.post(
        "/users/register",
        json={**DATA, "username": "alice@EXAMPLE.COM", "email": "other@example.com"},
    )
    assert second.status_code == 201
    assert second.json()["username"] == "alice@EXAMPLE.COM"
    for identifier, identifier_owner in (
        ("Alice@EXAMPLE.COM", first.json()["id"]),
        ("alice@EXAMPLE.COM", second.json()["id"]),
    ):
        login = api_client.post(
            "/users/login", json={"username": identifier, "password": PASSWORD}
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == identifier_owner


def test_confirmation_cooldown_is_explicit_and_preserves_original_link(
    api_client, monkeypatch
):
    from limits.storage import MemoryStorage
    from limits.strategies import MovingWindowRateLimiter

    from app.auth import throttle

    monkeypatch.setattr(throttle, "limiter", MovingWindowRateLimiter(MemoryStorage()))
    monkeypatch.setattr(settings, "EMAIL_MINUTE_LIMIT", "1/minute")
    browser_account(api_client)
    original = email_token(api_client.outbox[-1])
    count = len(api_client.outbox)
    response = api_client.post(
        "/users/me/verification", json={}, headers=BROWSER_HEADERS
    )
    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 60
    assert "wait" in response.json()["error"]
    assert len(api_client.outbox) == count
    assert (
        api_client.post(
            "/users/verify-email", json={"token": original}, headers=BROWSER_HEADERS
        ).status_code
        == 204
    )


def test_confirmed_account_reports_status_without_consuming_email_quota(
    api_client, authenticated, monkeypatch
):
    from app.routes import accounts

    user, headers = authenticated

    def unexpected(_):
        raise AssertionError(
            "An already confirmed account must not reserve another email"
        )

    monkeypatch.setattr(accounts, "require_email_allowed", unexpected)
    count = len(api_client.outbox)
    response = api_client.post("/users/me/verification", json={}, headers=headers)
    assert response.status_code == 200
    assert response.json()["email_queued"] is False
    assert response.json()["user"]["is_verified"] is True
    assert response.json()["retry_after"] == 0
    assert "already confirmed" in response.json()["message"]
    assert len(api_client.outbox) == count


def test_confirmation_hourly_limit_reports_actual_wait(api_client, monkeypatch):
    from limits.storage import MemoryStorage
    from limits.strategies import MovingWindowRateLimiter

    from app.auth import throttle

    monkeypatch.setattr(throttle, "limiter", MovingWindowRateLimiter(MemoryStorage()))
    monkeypatch.setattr(settings, "EMAIL_HOUR_LIMIT", "2/hour")
    browser_account(api_client)
    queued = api_client.post("/users/me/verification", json={}, headers=BROWSER_HEADERS)
    assert queued.status_code == 202 and queued.json()["email_queued"] is True
    assert 60 < queued.json()["retry_after"] <= 3600
    assert int(queued.headers["retry-after"]) == queued.json()["retry_after"]
    blocked = api_client.post(
        "/users/me/verification", json={}, headers=BROWSER_HEADERS
    )
    assert blocked.status_code == 429
    assert 60 < int(blocked.headers["retry-after"]) <= 3600
    assert len(api_client.outbox) == 2


def test_confirmed_account_can_resend_pending_email_change(api_client, authenticated):
    _, headers = authenticated
    api_client.patch(
        "/users/me",
        json={"email": "pending@example.com", "current_password": PASSWORD},
        headers=headers,
    )
    count = len(api_client.outbox)
    response = api_client.post("/users/me/verification", json={}, headers=headers)
    assert response.status_code == 202
    assert response.json()["email_queued"] is True
    assert response.json()["user"]["pending_email"] == "pending@example.com"
    assert len(api_client.outbox) == count + 1
    assert api_client.outbox[-1]["To"] == "pending@example.com"
