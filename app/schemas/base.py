"""Shared account field constraints; passwords are never stripped or normalized."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Username = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=50)
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
AccountEmail = Annotated[EmailStr, Field(max_length=120)]
NewPassword = Annotated[str, Field(min_length=15, max_length=128)]
CurrentPassword = Annotated[str, Field(min_length=1, max_length=128)]


class UserBase(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    first_name: Name | None = None
    last_name: Name | None = None
    email: AccountEmail
    username: Username


class PasswordMixin(BaseModel):
    password: NewPassword = Field(repr=False)


class UserCreate(UserBase, PasswordMixin):
    pass


class UserLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    password: CurrentPassword = Field(repr=False)
