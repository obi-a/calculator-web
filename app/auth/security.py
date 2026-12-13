"""Password hashing and strictly validated, versioned access tokens."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from jose import JWTError, jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher
from pydantic import BaseModel, Field, ValidationError

from app.config import settings

password_hasher = PasswordHash((Argon2Hasher(), BcryptHasher()))
ALGORITHM = "HS256"


class AccessClaims(BaseModel):
    sub: UUID
    ver: int = Field(ge=0, strict=True)
    exp: int
    iat: int


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_and_update_password(password: str, hashed: str) -> tuple[bool, str | None]:
    # Legacy bcrypt must never silently ignore a suffix after its byte limit.
    if (
        hashed.startswith(("$2a$", "$2b$", "$2y$"))
        and len(password.encode("utf-8")) > 72
    ):
        return False, None
    try:
        return password_hasher.verify_and_update(password, hashed)
    except (UnknownHashError, ValueError):
        return False, None


def verify_password(password: str, hashed: str) -> bool:
    return verify_and_update_password(password, hashed)[0]


def create_access_token(
    user_id: UUID,
    token_version: int,
    expires_delta: timedelta | None = None,
) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "ver": token_version,
            "iat": now,
            "exp": now
            + (expires_delta if expires_delta is not None else timedelta(minutes=30)),
        },
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=ALGORITHM,
    )


def decode_access_token(token: str) -> AccessClaims | None:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require_exp": True, "require_iat": True, "require_sub": True},
        )
        return AccessClaims.model_validate(payload)
    except (JWTError, ValidationError, ValueError, TypeError):
        return None
