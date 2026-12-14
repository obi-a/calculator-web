"""Credential precedence and account state are checked at the HTTP boundary."""

from uuid import UUID

import pytest

from app.models.user import User


@pytest.mark.parametrize("cookie", [None, "invalid-token"])
@pytest.mark.parametrize("path,status_code", [("/users/me", 401), ("/dashboard", 303)])
def test_unauthorized_response_only_clears_a_supplied_cookie(
    api_client, cookie, path, status_code
):
    if cookie:
        api_client.cookies.set("access_token", cookie, domain="testserver.local", path="/")
    response = api_client.get(path, follow_redirects=False)
    assert response.status_code == status_code
    if cookie:
        assert "max-age=0" in response.headers["set-cookie"].lower()
        assert api_client.cookies.get("access_token") is None
    else:
        # A delayed anonymous response must not erase a newer login cookie.
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    "authorization", ["Bearer invalid", "Basic invalid", "", "Bearer"]
)
def test_explicit_bad_authorization_never_falls_back_to_cookie(
    api_client, authenticated, authorization
):
    user, headers = authenticated
    api_client.cookies.set(
        "access_token", headers["Authorization"].removeprefix("Bearer ")
    )
    assert (
        api_client.get(
            "/users/me", headers={"Authorization": authorization}
        ).status_code
        == 401
    )


def test_inactive_account_rejected(api_client, authenticated, db_session):
    user, headers = authenticated
    db_session.get(User, UUID(user["id"])).is_active = False
    db_session.commit()
    assert api_client.get("/users/me", headers=headers).status_code == 401
