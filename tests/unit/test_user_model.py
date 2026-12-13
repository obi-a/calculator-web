from datetime import UTC, datetime, timedelta
from uuid import uuid4

import bcrypt
import pytest
from jose import jwt

from app.auth.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_and_update_password,
    verify_password,
)
from app.config import settings
from app.models.user import User
from app.schemas.user import UserRead


def test_password_hashes_are_salted_argon2():
    first, second = hash_password("my long password"), hash_password("my long password")
    assert first.startswith("$argon2id$")
    assert first != second
    assert verify_password("my long password", first)
    assert not verify_password("wrong", first)


def test_bcrypt_is_upgraded_and_never_truncates_a_suffix():
    password = "é" * 36
    legacy = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    valid, replacement = verify_and_update_password(password, legacy)
    assert valid and replacement.startswith("$argon2id$")
    assert not verify_password(password + "x", legacy)


def test_invalid_hash_fails_closed():
    assert not verify_password("password", "invalid")


def test_versioned_access_token():
    identifier = uuid4()
    claims = decode_access_token(create_access_token(identifier, 3))
    assert claims.sub == identifier and claims.ver == 3
    assert (
        decode_access_token(create_access_token(identifier, 3, timedelta(seconds=-1)))
        is None
    )
    assert decode_access_token("not-a-token") is None


@pytest.mark.parametrize(
    "change",
    [{"ver": None}, {"ver": True}, {"ver": -1}, {"sub": "invalid"}, {"exp": 0}],
)
def test_invalid_claims_are_rejected(change):
    payload = {
        "sub": str(uuid4()),
        "ver": 0,
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=1)).timestamp()),
        **change,
    }
    token = jwt.encode(
        payload, settings.JWT_SECRET_KEY.get_secret_value(), algorithm="HS256"
    )
    assert decode_access_token(token) is None


def test_old_tokens_without_version_are_rejected():
    token = jwt.encode(
        {"sub": str(uuid4()), "exp": datetime.now(UTC) + timedelta(minutes=1)},
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm="HS256",
    )
    assert decode_access_token(token) is None


def test_user_read_excludes_credentials():
    user = User(
        id=uuid4(),
        username="alice",
        email="alice@example.com",
        password_hash="secret",
        is_active=True,
        is_verified=False,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert (
        not {"password", "password_hash", "token_version"}
        & UserRead.model_validate(user).model_dump().keys()
    )
