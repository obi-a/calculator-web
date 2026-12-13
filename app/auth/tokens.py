"""Issue and atomically consume purpose-bound email tokens."""

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.errors import AccountError
from app.models.account_token import AccountToken
from app.models.user import User


class Purpose(StrEnum):
    VERIFY = "verify"
    RESET = "reset"
    EMAIL_CHANGE = "email_change"


def digest_token(raw: str) -> str:
    return sha256(raw.encode()).hexdigest()


def issue_token(db: Session, user: User, purpose: Purpose, email: str) -> str:
    """The caller holds the user row lock (or has just inserted that user)."""
    db.execute(
        delete(AccountToken).where(
            AccountToken.user_id == user.id,
            AccountToken.purpose == purpose,
        )
    )
    raw = token_urlsafe(32)
    db.add(
        AccountToken(
            digest=digest_token(raw),
            user_id=user.id,
            purpose=purpose,
            email=email,
            token_version=user.token_version,
            expires_at=datetime.now(UTC)
            + timedelta(minutes=30 if purpose == Purpose.RESET else 1440),
        )
    )
    return raw


def invalidate_tokens(db: Session, user: User) -> None:
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))


def consume_token(db: Session, raw: str, purpose: Purpose) -> tuple[User, AccountToken]:
    """Lock user first, then re-read the token; concurrent redemption has one winner."""
    digest = digest_token(raw)
    candidate = db.get(AccountToken, digest)
    invalid = AccountError("This link is invalid or expired. Please request another.")
    if candidate is None:
        raise invalid
    user = db.scalar(
        select(User)
        .where(User.id == candidate.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    token = db.scalar(
        select(AccountToken)
        .where(AccountToken.digest == digest)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        user is None
        or not user.is_active
        or token is None
        or token.purpose != purpose
        or token.token_version != user.token_version
        or token.expires_at <= datetime.now(UTC)
    ):
        raise invalid
    expected_email = (
        user.pending_email if purpose == Purpose.EMAIL_CHANGE else user.email
    )
    if token.email != expected_email:
        raise invalid
    db.delete(token)
    return user, token
