"""Application assembly. Schema changes are applied explicitly with Alembic."""

from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.assets import ASSET_VERSION, STATIC_DIRECTORY
from app.auth.browser import BrowserSecurityMiddleware, clear_session
from app.auth.dependencies import COOKIE_NAME
from app.config import settings
from app.errors import AccountError
from app.routes import accounts, arithmetic, calculations, web

app = FastAPI(title="Calculator API")
app.add_middleware(BrowserSecurityMiddleware)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=[urlsplit(settings.APP_ORIGIN).hostname]
)
app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIRECTORY),
    name="static",
)
app.mount(
    f"/assets/{ASSET_VERSION}",
    StaticFiles(directory=STATIC_DIRECTORY),
    name="assets",
)
for router in (web.router, accounts.router, calculations.router, arithmetic.router):
    app.include_router(router)


def error_response(request: Request, status_code: int, message: str, headers=None):
    response = JSONResponse(
        {"error": message}, status_code=status_code, headers=headers
    )
    # A delayed anonymous response must not erase a cookie from a newer login.
    if (
        status_code == 401
        and "authorization" not in request.headers
        and COOKIE_NAME in request.cookies
    ):
        clear_session(response)
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return error_response(request, exc.status_code, exc.detail, exc.headers)


@app.exception_handler(AccountError)
async def account_error(request: Request, exc: AccountError):
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return error_response(request, exc.status_code, str(exc), headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    # Never include input values: validation may involve passwords or reset tokens.
    message = "; ".join(f"{error['loc'][-1]}: {error['msg']}" for error in exc.errors())
    return error_response(request, 400, message)


@app.exception_handler(web.SignInRequired)
async def sign_in_required(request: Request, exc: web.SignInRequired):
    target = "/login?session=expired" if exc.expired else "/login"
    response = RedirectResponse(target, status_code=303)
    if exc.expired:
        clear_session(response)
    return response


default_openapi = app.openapi


def custom_openapi():
    schema = default_openapi()
    for path in schema["paths"].values():
        for operation in path.values():
            responses = operation.get("responses", {})
            validation = (
                responses.get("422", {})
                .get("content", {})
                .get("application/json", {})
                .get("schema", {})
            )
            if validation.get("$ref") == "#/components/schemas/HTTPValidationError":
                del responses["422"]
                responses.setdefault(
                    "400",
                    {
                        "description": "Invalid request data",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                            }
                        },
                    },
                )
    return schema


app.openapi = custom_openapi
