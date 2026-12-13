"""Cookie handling and same-origin protection for browser mutations."""

import logging
from urllib.parse import urlsplit

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.auth.dependencies import COOKIE_NAME
from app.auth.security import create_access_token
from app.config import settings
from app.models.user import User

logger = logging.getLogger(__name__)


def set_session(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_access_token(user.id, user.token_version),
        max_age=1800,
        httponly=True,
        secure=settings.SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


def clear_session(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


class BrowserSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            browser_endpoint = request.url.path in {"/register", "/login", "/logout"}
            cookie_authenticated = (
                COOKIE_NAME in request.cookies
                and "authorization" not in request.headers
            )
            if browser_endpoint or cookie_authenticated:
                origin = request.headers.get("origin")
                if origin is None and request.headers.get("referer"):
                    parsed = urlsplit(request.headers["referer"])
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                if (
                    origin != settings.APP_ORIGIN
                    or request.headers.get("x-csrf-protection") != "1"
                ):
                    logger.warning(
                        "Browser verification rejected: path=%s origin=%r "
                        "expected_origin=%r csrf_header_valid=%s",
                        request.url.path,
                        origin,
                        settings.APP_ORIGIN,
                        request.headers.get("x-csrf-protection") == "1",
                    )
                    return JSONResponse(
                        {
                            "error": "This request could not be verified. Reload and try again."
                        },
                        status_code=403,
                    )
        response = await call_next(request)
        if not request.url.path.startswith(("/static/", "/assets/")):
            response.headers["Cache-Control"] = "no-store"
        else:
            # Revalidate assets, including scripts requested by older tabs.
            response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path not in {"/docs", "/redoc", "/docs/oauth2-redirect"}:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'"
            )
        return response
