"""Errors shared by account services and HTTP handlers."""

from pydantic import BaseModel


class AccountError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class ErrorResponse(BaseModel):
    error: str


def error_responses(*codes: int) -> dict:
    return {code: {"model": ErrorResponse} for code in codes}
