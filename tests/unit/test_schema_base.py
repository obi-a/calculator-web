import pytest
from pydantic import ValidationError

from app.schemas.base import UserCreate, UserLogin
from app.schemas.user import UserUpdate
from tests.helpers import PASSWORD


def test_normalization_does_not_modify_password():
    user = UserCreate(
        username="  alice  ", email="Alice@EXAMPLE.COM", password=" " + PASSWORD + " "
    )
    assert user.username == "alice"
    assert user.email == "Alice@example.com"
    assert user.password == " " + PASSWORD + " "


@pytest.mark.parametrize(
    "password", ["x" * 15, "x" * 128, "é" * 100, "a long lowercase passphrase"]
)
def test_new_passwords_accept_passphrases(password):
    assert (
        UserCreate(
            username="alice", email="alice@example.com", password=password
        ).password
        == password
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"username": "ab"},
        {"email": "invalid"},
        {"password": "x" * 14},
        {"password": "x" * 129},
        {"password": None},
        {"is_verified": True},
    ],
)
def test_registration_validation(changes):
    with pytest.raises(ValidationError):
        UserCreate(
            **{
                "username": "alice",
                "email": "alice@example.com",
                "password": PASSWORD,
                **changes,
            }
        )


def test_login_accepts_legacy_password_without_new_policy():
    assert UserLogin(username="alice@example.com", password="short").password == "short"


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"current_password": PASSWORD},
        {"username": None},
        {"email": None},
        {"id": "other"},
        {"password_hash": "hash"},
        {"is_active": False},
        {"token_version": 0},
    ],
)
def test_profile_whitelist(changes):
    with pytest.raises(ValidationError):
        UserUpdate(**changes)


def test_profile_can_clear_optional_names():
    assert UserUpdate(first_name=None).model_dump(exclude_unset=True) == {
        "first_name": None
    }
