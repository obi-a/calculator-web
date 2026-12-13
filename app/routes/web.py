"""HTML routes use browser cookies; private data stays behind authenticated APIs."""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.assets import STATIC_DIRECTORY
from app.auth.dependencies import COOKIE_NAME, resolve_user
from app.database import get_db
from app.models.user import User

router = APIRouter(tags=["web"])
templates = Jinja2Templates(
    directory=str(Path(__file__).resolve().parents[2] / "templates")
)


class SignInRequired(Exception):
    def __init__(self, expired: bool):
        self.expired = expired


def optional_web_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    if not request.cookies.get(COOKIE_NAME):
        return None
    try:
        return resolve_user(db, None, request.cookies[COOKIE_NAME])
    except HTTPException:
        return None


def required_web_user(request: Request, db: Session = Depends(get_db)) -> User:
    try:
        return resolve_user(db, None, request.cookies.get(COOKIE_NAME))
    except HTTPException as exc:
        raise SignInRequired(bool(request.cookies.get(COOKIE_NAME))) from exc


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@router.get("/sw.js", include_in_schema=False)
def retire_legacy_service_worker():
    # A 404 leaves an already installed worker active in existing browser tabs.
    return FileResponse(
        STATIC_DIRECTORY / "js/retire-service-worker.js",
        media_type="text/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


@router.get("/register", response_class=HTMLResponse, name="register_page")
@router.get("/login", response_class=HTMLResponse, name="login_page")
def authentication_page(
    request: Request, user: User | None = Depends(optional_web_user)
):
    if user:
        return RedirectResponse("/dashboard", status_code=303)
    name = "register.html" if request.url.path == "/register" else "login.html"
    return templates.TemplateResponse(request=request, name=name)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, user: User = Depends(required_web_user)):
    return templates.TemplateResponse(request=request, name="dashboard.html")


@router.get("/profile", response_class=HTMLResponse)
def profile(request: Request, user: User = Depends(required_web_user)):
    return templates.TemplateResponse(request=request, name="profile.html")


@router.get("/dashboard/view/{calc_id}", response_class=HTMLResponse)
def view_calculation(
    request: Request, calc_id: UUID, user: User = Depends(required_web_user)
):
    return templates.TemplateResponse(
        request=request, name="view_calculation.html", context={"calc_id": str(calc_id)}
    )


@router.get("/dashboard/edit/{calc_id}", response_class=HTMLResponse)
def edit_calculation(
    request: Request, calc_id: UUID, user: User = Depends(required_web_user)
):
    return templates.TemplateResponse(
        request=request, name="edit_calculation.html", context={"calc_id": str(calc_id)}
    )


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password(request: Request):
    return templates.TemplateResponse(request=request, name="forgot_password.html")


@router.get("/reset-password", response_class=HTMLResponse)
@router.get("/verify-email", response_class=HTMLResponse)
@router.get("/confirm-email-change", response_class=HTMLResponse)
def email_action(request: Request):
    action = request.url.path.removeprefix("/")
    return templates.TemplateResponse(
        request=request, name="email_action.html", context={"action": action}
    )
