"""Use the local SMTP inbox to check repeated delivery independently of quotas."""

from secrets import token_urlsafe
from uuid import uuid4

from app.config import settings
from app.email import action_email, send_email
from tests.helpers import captured_email


def test_smtp_delivers_more_than_one_confirmation_to_same_recipient(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "localhost")
    monkeypatch.setattr(settings, "SMTP_PORT", 1025)
    monkeypatch.setattr(settings, "SMTP_SECURITY", "none")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "")
    recipient = f"delivery_{uuid4().hex}@example.com"
    for number in (1, 2):
        token = token_urlsafe(32)
        message = action_email(recipient, "verify", token)
        message.replace_header("Subject", f"Confirmation delivery check {number}")
        send_email(message)
        received = captured_email(recipient, f"Confirmation delivery check {number}")
        assert f"#token={token}" in received["Text"]
