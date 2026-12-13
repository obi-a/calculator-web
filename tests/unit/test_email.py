"""SMTP failures are recoverable and never log message contents."""

import smtplib

from app.email import action_email, send_email


def test_action_link_uses_configured_origin_and_fragment():
    message = action_email("alice@example.com", "reset", "sensitive-reset-token")
    assert (
        "http://testserver/reset-password#token=sensitive-reset-token"
        in message.get_content()
    )
    assert message["To"] == "alice@example.com"


def test_smtp_failure_is_logged_without_secrets(monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise smtplib.SMTPException("sensitive-reset-token alice@example.com password")

    monkeypatch.setattr(smtplib, "SMTP", fail)
    send_email(action_email("alice@example.com", "reset", "sensitive-reset-token"))
    assert "delivery failed" in caplog.text
    assert "sensitive-reset-token" not in caplog.text
    assert "alice@example.com" not in caplog.text
