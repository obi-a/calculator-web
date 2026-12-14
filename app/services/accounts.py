"""Account workflows own transactions; email is delivered only after commit."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from uuid import UUID

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import hash_password, verify_and_update_password, verify_password
from app.auth.tokens import Purpose, consume_token, invalidate_tokens, issue_token
from app.email import action_email, notification_email
from app.errors import AccountError
from app.models.account_token import AccountToken
from app.models.user import User, utcnow
from app.schemas.base import UserCreate
from app.schemas.user import PasswordChange, UserUpdate

# Make an unknown account perform a password check too.
DUMMY_PASSWORD_HASH = hash_password("This is not an account password")
EMAIL_ADAPTER = TypeAdapter(EmailStr)


@dataclass
class AccountResult:
    user: User
    messages: list[EmailMessage] = field(default_factory=list)


@contextmanager
def transaction(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) == "23505":
            raise AccountError("Username or email already exists") from exc
        raise
    except Exception:
        db.rollback()
        raise


def lock_account(db: Session, current_user: User) -> User:
    version = current_user.token_version
    user = db.scalar(
        select(User)
        .where(User.id == current_user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active or user.token_version != version:
        raise AccountError("Your session has expired. Please sign in again.", 401)
    return user


def normalize_email_identifier(identifier: str) -> str:
    try:
        return str(EMAIL_ADAPTER.validate_python(identifier))
    except ValidationError:
        return identifier


def check_unique(
    db: Session, username: str, email: str, user_id: UUID | None = None
) -> None:
    query = select(User.id).where(
        or_(
            User.username == username,
            User.email == email,
            User.email == normalize_email_identifier(username),
            User.username == email,
        )
    )
    if user_id is not None:
        query = query.where(User.id != user_id)
    if db.scalar(query) is not None:
        raise AccountError("Username or email already exists")
    # Keep username spelling and case, but compare email-like usernames using
    # the same domain/Unicode normalization as email login, in either direction.
    email_usernames = select(User.username).where(User.username.contains("@"))
    if user_id is not None:
        email_usernames = email_usernames.where(User.id != user_id)
    if any(
        normalize_email_identifier(existing) == email
        for existing in db.scalars(email_usernames)
    ):
        raise AccountError("Username or email already exists")


def require_password(user: User, password: str | None) -> None:
    if password is None or not verify_password(password, user.password_hash):
        raise AccountError("Current password is incorrect")


def register_account(
    db: Session, data: UserCreate, send_confirmation: bool = True
) -> AccountResult:
    with transaction(db):
        check_unique(db, data.username, str(data.email))
        user = User(
            username=data.username,
            email=str(data.email),
            first_name=data.first_name or None,
            last_name=data.last_name or None,
            password_hash=hash_password(data.password),
            is_active=True,
            is_verified=False,
        )
        db.add(user)
        db.flush()
        messages = []
        if send_confirmation:
            raw = issue_token(db, user, Purpose.VERIFY, user.email)
            messages.append(action_email(user.email, Purpose.VERIFY, raw))
    return AccountResult(user, messages)


def authenticate(db: Session, identifier: str, password: str) -> User:
    email_identifier = normalize_email_identifier(identifier)
    with transaction(db):
        matches = db.scalars(
            select(User)
            .where(
                or_(
                    User.username == identifier,
                    User.email == email_identifier,
                )
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        user = matches[0] if len(matches) == 1 else None
        valid, replacement = verify_and_update_password(
            password,
            user.password_hash if user else DUMMY_PASSWORD_HASH,
        )
        if user is None or not valid or not user.is_active:
            raise AccountError("Invalid username or password", 401)
        if replacement:
            user.password_hash = replacement
        user.last_login = utcnow()
    return user


def update_profile(db: Session, current_user: User, data: UserUpdate) -> AccountResult:
    messages = []
    with transaction(db):
        user = lock_account(db, current_user)
        changes = data.model_dump(exclude_unset=True, exclude={"current_password"})
        if (
            "username" in changes and changes["username"] != user.username
        ) or "email" in changes:
            require_password(user, data.current_password)
        username = changes.get("username", user.username)
        proposed_email = str(changes.get("email", user.email))
        check_unique(db, username, proposed_email, user.id)
        user.username = username
        for name in ("first_name", "last_name"):
            if name in changes:
                setattr(user, name, changes[name] or None)
        if "email" in changes:
            # Submitting the current address cancels any pending replacement.
            user.pending_email = (
                proposed_email if proposed_email != user.email else None
            )
            db.execute(
                delete(AccountToken).where(
                    AccountToken.user_id == user.id,
                    AccountToken.purpose == Purpose.EMAIL_CHANGE,
                )
            )
            if user.pending_email:
                raw = issue_token(db, user, Purpose.EMAIL_CHANGE, user.pending_email)
                messages = [
                    action_email(user.pending_email, Purpose.EMAIL_CHANGE, raw),
                    notification_email(
                        user.email, "An email address change was requested"
                    ),
                ]
    return AccountResult(user, messages)


def revoke_credentials(db: Session, user: User) -> None:
    user.token_version += 1
    user.pending_email = None
    invalidate_tokens(db, user)


def change_password(
    db: Session, current_user: User, data: PasswordChange
) -> list[EmailMessage]:
    with transaction(db):
        user = lock_account(db, current_user)
        require_password(user, data.current_password)
        if verify_password(data.new_password, user.password_hash):
            raise AccountError("Choose a password different from your current password")
        user.password_hash = hash_password(data.new_password)
        revoke_credentials(db, user)
        message = notification_email(user.email, "Your password was changed")
    return [message]


def request_confirmation(db: Session, current_user: User) -> list[EmailMessage]:
    with transaction(db):
        user = lock_account(db, current_user)
        if user.pending_email:
            purpose, email = Purpose.EMAIL_CHANGE, user.pending_email
        elif not user.is_verified:
            purpose, email = Purpose.VERIFY, user.email
        else:
            return []
        raw = issue_token(db, user, purpose, email)
        message = action_email(email, purpose, raw)
    return [message]


def confirm_email(db: Session, raw: str) -> None:
    with transaction(db):
        user, _ = consume_token(db, raw, Purpose.VERIFY)
        user.is_verified = True


def confirm_email_change(db: Session, raw: str) -> list[EmailMessage]:
    with transaction(db):
        user, token = consume_token(db, raw, Purpose.EMAIL_CHANGE)
        check_unique(db, user.username, token.email, user.id)
        previous = user.email
        user.email = token.email
        user.is_verified = True
        revoke_credentials(db, user)
        messages = [
            notification_email(previous, "Your account email was changed"),
            notification_email(user.email, "Your account email was changed"),
        ]
    return messages


def request_password_reset(db: Session, email: str) -> list[EmailMessage]:
    with transaction(db):
        user = db.scalar(
            select(User)
            .where(User.email == email)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None or not user.is_active:
            return []
        raw = issue_token(db, user, Purpose.RESET, user.email)
        message = action_email(user.email, Purpose.RESET, raw)
    return [message]


def reset_password(db: Session, raw: str, new_password: str) -> list[EmailMessage]:
    with transaction(db):
        user, _ = consume_token(db, raw, Purpose.RESET)
        user.password_hash = hash_password(new_password)
        user.is_verified = True
        revoke_credentials(db, user)
        message = notification_email(user.email, "Your password was reset")
    return [message]
