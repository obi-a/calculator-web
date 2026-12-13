"""Compose transactional mail separately from SMTP delivery."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.config import settings

logger = logging.getLogger(__name__)
templates = Environment(
    loader=FileSystemLoader(
        Path(__file__).resolve().parent.parent / "templates" / "emails"
    ),
    undefined=StrictUndefined,
    autoescape=False,  # These templates produce plain text, never HTML.
    keep_trailing_newline=True,
)


def compose_email(
    recipient: str, subject: str, template: str, **context: str
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = str(settings.MAIL_FROM)
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(templates.get_template(template).render(**context))
    return message


def action_email(recipient: str, purpose: str, token: str) -> EmailMessage:
    subject, path, explanation = {
        "verify": (
            "Confirm your email",
            "/verify-email",
            "Confirm your email to unlock saved calculations.",
        ),
        "reset": (
            "Reset your password",
            "/reset-password",
            "Choose a new password for your account.",
        ),
        "email_change": (
            "Confirm your new email",
            "/confirm-email-change",
            "Confirm this as your new account email.",
        ),
    }[purpose]
    return compose_email(
        recipient,
        f"Calculations App: {subject}",
        "action.txt",
        explanation=explanation,
        link=f"{settings.APP_ORIGIN}{path}#token={token}",
        lifetime="30 minutes" if purpose == "reset" else "24 hours",
    )


def notification_email(recipient: str, event: str) -> EmailMessage:
    return compose_email(
        recipient,
        f"Calculations App: {event}",
        "notification.txt",
        event=event,
    )


def send_email(message: EmailMessage) -> None:
    """Best-effort delivery; logs exclude recipients, tokens, and SMTP responses."""
    try:
        smtp_type = (
            smtplib.SMTP_SSL if settings.SMTP_SECURITY == "ssl" else smtplib.SMTP
        )
        options = {"timeout": settings.SMTP_TIMEOUT}
        if settings.SMTP_SECURITY == "ssl":
            options["context"] = ssl.create_default_context()
        with smtp_type(settings.SMTP_HOST, settings.SMTP_PORT, **options) as smtp:
            if settings.SMTP_SECURITY == "starttls":
                smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                smtp.login(
                    settings.SMTP_USERNAME, settings.SMTP_PASSWORD.get_secret_value()
                )
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.error(
            "Transactional email delivery failed; the user can request another link."
        )
