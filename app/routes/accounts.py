"""HTTP contracts for browser sessions and account management."""

from email.message import EmailMessage

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from sqlalchemy.orm import Session

from app.auth.browser import clear_session, set_session
from app.auth.dependencies import get_current_active_user
from app.auth.security import create_access_token
from app.auth.throttle import (
    allow_email,
    email_retry_after,
    limit_auth_requests,
    require_email_allowed,
)
from app.database import get_db
from app.email import send_email
from app.errors import error_responses
from app.models.user import User
from app.schemas.base import UserCreate, UserLogin
from app.schemas.user import (
    EmailRequest,
    Message,
    PasswordChange,
    PasswordReset,
    Token,
    TokenRequest,
    UserRead,
    UserUpdate,
    VerificationResponse,
)
from app.services import accounts

router = APIRouter(tags=["users"], responses=error_responses(400, 401, 403, 429))


def schedule_mail(tasks: BackgroundTasks, messages: list[EmailMessage]) -> None:
    for message in messages:
        tasks.add_task(send_email, message)


@router.post(
    "/register",
    response_model=UserRead,
    status_code=201,
    dependencies=[Depends(limit_auth_requests)],
)
def browser_register(
    data: UserCreate,
    response: Response,
    tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    result = accounts.register_account(db, data, allow_email(str(data.email)))
    set_session(response, result.user)
    schedule_mail(tasks, result.messages)
    return result.user


@router.post(
    "/users/register",
    response_model=UserRead,
    status_code=201,
    dependencies=[Depends(limit_auth_requests)],
)
def register(data: UserCreate, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    result = accounts.register_account(db, data, allow_email(str(data.email)))
    schedule_mail(tasks, result.messages)
    return result.user


@router.post(
    "/login", response_model=UserRead, dependencies=[Depends(limit_auth_requests)]
)
def browser_login(data: UserLogin, response: Response, db: Session = Depends(get_db)):
    user = accounts.authenticate(db, data.username, data.password)
    set_session(response, user)
    return user


@router.post(
    "/users/login", response_model=Token, dependencies=[Depends(limit_auth_requests)]
)
def api_login(data: UserLogin, db: Session = Depends(get_db)):
    user = accounts.authenticate(db, data.username, data.password)
    return Token(
        access_token=create_access_token(user.id, user.token_version),
        user=UserRead.model_validate(user),
    )


@router.post("/logout", status_code=204)
def logout():
    # Also works for an expired session; the same CSRF checks still apply.
    response = Response(status_code=204)
    clear_session(response)
    return response


@router.get("/users/me", response_model=UserRead)
def read_current_user(user: User = Depends(get_current_active_user)):
    return user


@router.patch(
    "/users/me", response_model=UserRead, dependencies=[Depends(limit_auth_requests)]
)
def update_profile(
    data: UserUpdate,
    tasks: BackgroundTasks,
    user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    target = str(data.email) if data.email else None
    # A profile email change must not be silently staged without a confirmation.
    if target and target != user.email:
        require_email_allowed(target)
    result = accounts.update_profile(db, user, data)
    schedule_mail(tasks, result.messages)
    return result.user


@router.post(
    "/users/me/password", status_code=204, dependencies=[Depends(limit_auth_requests)]
)
def change_password(
    data: PasswordChange,
    tasks: BackgroundTasks,
    user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    schedule_mail(tasks, accounts.change_password(db, user, data))
    response = Response(status_code=204)
    clear_session(response)
    return response


@router.post(
    "/users/me/verification",
    response_model=VerificationResponse,
    status_code=202,
    responses={
        200: {"model": VerificationResponse, "description": "Email already confirmed"}
    },
    dependencies=[Depends(limit_auth_requests)],
)
def resend_confirmation(
    tasks: BackgroundTasks,
    response: Response,
    user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    messages = []
    target = user.pending_email or user.email
    if user.pending_email or not user.is_verified:
        require_email_allowed(target)
        messages = accounts.request_confirmation(db, user)
        schedule_mail(tasks, messages)
    # The service refreshes account state under its row lock, so this also
    # handles confirmation in another browser while the request is in flight.
    queued = bool(messages)
    retry_after = email_retry_after(target) if queued else 0
    if retry_after:
        response.headers["Retry-After"] = str(retry_after)
    response.status_code = 202 if queued else 200
    return VerificationResponse(
        message=(
            "Confirmation email requested. Check your inbox and use the newest link."
            if queued
            else "Your email is already confirmed. No additional email is needed."
        ),
        user=UserRead.model_validate(user),
        email_queued=queued,
        retry_after=retry_after,
    )


@router.post(
    "/users/forgot-password",
    response_model=Message,
    status_code=202,
    dependencies=[Depends(limit_auth_requests)],
)
def forgot_password(
    data: EmailRequest, tasks: BackgroundTasks, db: Session = Depends(get_db)
):
    if allow_email(str(data.email)):
        schedule_mail(tasks, accounts.request_password_reset(db, str(data.email)))
    return Message(
        message="If an account exists for this email, a reset link will arrive shortly. Check your inbox or try again later."
    )


@router.post(
    "/users/reset-password",
    status_code=204,
    dependencies=[Depends(limit_auth_requests)],
)
def reset_password(
    data: PasswordReset, tasks: BackgroundTasks, db: Session = Depends(get_db)
):
    schedule_mail(tasks, accounts.reset_password(db, data.token, data.new_password))
    response = Response(status_code=204)
    clear_session(response)
    return response


@router.post(
    "/users/verify-email", status_code=204, dependencies=[Depends(limit_auth_requests)]
)
def verify_email(data: TokenRequest, db: Session = Depends(get_db)):
    accounts.confirm_email(db, data.token)
    return Response(status_code=204)


@router.post(
    "/users/confirm-email-change",
    status_code=204,
    dependencies=[Depends(limit_auth_requests)],
)
def confirm_email_change(
    data: TokenRequest, tasks: BackgroundTasks, db: Session = Depends(get_db)
):
    schedule_mail(tasks, accounts.confirm_email_change(db, data.token))
    response = Response(status_code=204)
    clear_session(response)
    return response
