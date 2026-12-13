"""Public account contracts never include credential or token-version fields."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.base import AccountEmail, CurrentPassword, Name, NewPassword, Username


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    username: str
    email: AccountEmail
    pending_email: AccountEmail | None = None
    first_name: str | None = None
    last_name: str | None = None
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class AccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UserUpdate(AccountRequest):
    username: Username | None = None
    email: AccountEmail | None = None
    first_name: Name | None = None
    last_name: Name | None = None
    current_password: CurrentPassword | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def validate_changes(self):
        fields = self.model_fields_set - {"current_password"}
        if not fields:
            raise ValueError("Provide at least one profile field")
        if any(
            field in fields and getattr(self, field) is None
            for field in ("username", "email")
        ):
            raise ValueError("Username and email cannot be null")
        return self


class PasswordChange(AccountRequest):
    current_password: CurrentPassword = Field(repr=False)
    new_password: NewPassword = Field(repr=False)


class EmailRequest(AccountRequest):
    email: AccountEmail


class TokenRequest(AccountRequest):
    token: str = Field(min_length=32, max_length=128, repr=False)


class PasswordReset(TokenRequest):
    new_password: NewPassword = Field(repr=False)


class Message(BaseModel):
    message: str


class VerificationResponse(Message):
    user: UserRead
    email_queued: bool
    retry_after: int = Field(default=0, ge=0)
