"""Bound authentication traffic without exposing account existence."""

import time
from hashlib import sha256
from math import ceil

from fastapi import HTTPException, Request
from limits import parse
from limits.storage import storage_from_string
from limits.strategies import MovingWindowRateLimiter

from app.config import settings

limiter = MovingWindowRateLimiter(storage_from_string(settings.RATE_LIMIT_STORAGE_URL))


def limit_auth_requests(request: Request) -> None:
    address = request.client.host if request.client else "unknown"
    rule = parse(settings.AUTH_RATE_LIMIT)
    if not limiter.hit(rule, "auth", address):
        window = limiter.get_window_stats(rule, "auth", address)
        retry_after = max(1, int(window.reset_time - time.time()) + 1)
        raise HTTPException(
            429,
            "Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def allow_email(address: str) -> bool:
    # The same limits apply to unknown addresses; never use account IDs here.
    key = sha256(address.encode()).hexdigest()
    rules = [parse(settings.EMAIL_MINUTE_LIMIT), parse(settings.EMAIL_HOUR_LIMIT)]
    if not all(limiter.test(rule, "email", key) for rule in rules):
        return False
    return all(limiter.hit(rule, "email", key) for rule in rules)


def email_retry_after(address: str) -> int:
    """Report the longest active cooldown, including the hourly quota."""
    key = sha256(address.encode()).hexdigest()
    remaining = []
    for rule in (parse(settings.EMAIL_MINUTE_LIMIT), parse(settings.EMAIL_HOUR_LIMIT)):
        if not limiter.test(rule, "email", key):
            window = limiter.get_window_stats(rule, "email", key)
            remaining.append(max(1, ceil(window.reset_time - time.time())))
    return max(remaining, default=0)


def require_email_allowed(address: str) -> None:
    """Authenticated users can receive explicit cooldown feedback."""
    if not allow_email(address):
        raise HTTPException(
            429,
            "Please wait before requesting another confirmation email.",
            headers={"Retry-After": str(max(1, email_retry_after(address)))},
        )
