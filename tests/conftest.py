"""Shared fixtures always target a dedicated test database, never application data."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

os.environ.setdefault(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/fastapi_test_db"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-only-signing-secret-at-least-32-bytes")
os.environ.setdefault("APP_ORIGIN", "http://testserver")
os.environ.setdefault("AUTH_RATE_LIMIT", "100000/minute")
os.environ.setdefault("EMAIL_MINUTE_LIMIT", "100000/minute")
os.environ.setdefault("EMAIL_HOUR_LIMIT", "100000/hour")

import pytest
import requests
from alembic import command
from alembic.config import Config
from faker import Faker
from playwright.sync_api import sync_playwright
from sqlalchemy.engine import make_url

from app.auth.security import hash_password
from app.config import settings
from app.database import Base, get_engine, get_sessionmaker
from app.models.user import User

fake = Faker()
Faker.seed(12345)
test_engine = get_engine(settings.DATABASE_URL)
TestingSessionLocal = get_sessionmaker(test_engine)


def assert_test_database(url: str) -> None:
    if make_url(url).database != "fastapi_test_db":
        raise RuntimeError(
            "Tests may only reset the dedicated fastapi_test_db database"
        )


def create_fake_user():
    return {
        "first_name": fake.first_name(),
        "last_name": fake.last_name(),
        "email": fake.unique.email(),
        "username": fake.unique.user_name(),
        "password": fake.password(length=24),
    }


def create_user_model(data):
    attributes = data.copy()
    password = attributes.pop("password")
    return User(**attributes, password_hash=hash_password(password))


@contextmanager
def managed_db_session():
    with TestingSessionLocal() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


@pytest.fixture(scope="session")
def setup_test_database():
    assert_test_database(settings.DATABASE_URL)
    command.upgrade(Config("alembic.ini"), "head")
    yield
    test_engine.dispose()


@pytest.fixture
def db_session(request, setup_test_database):
    with TestingSessionLocal() as session:
        # Every test starts clean, including after an interrupted previous run.
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
        try:
            yield session
        finally:
            session.rollback()
            if not request.config.getoption("--preserve-db"):
                for table in reversed(Base.metadata.sorted_tables):
                    session.execute(table.delete())
                session.commit()


@pytest.fixture
def fake_user_data():
    return create_fake_user()


@pytest.fixture
def test_user(db_session):
    user = create_user_model(create_fake_user())
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def seed_users(db_session, request):
    users = [
        create_user_model(create_fake_user())
        for _ in range(getattr(request, "param", 5))
    ]
    db_session.add_all(users)
    db_session.commit()
    return users


@pytest.fixture
def api_client(db_session, monkeypatch):
    from fastapi.testclient import TestClient

    from app.database import get_db
    from app.routes import accounts
    from main import app

    messages = []
    monkeypatch.setattr(accounts, "send_email", messages.append)
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        with TestClient(app) as client:
            client.outbox = messages
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def authenticated(api_client):
    from tests.helpers import register_and_login

    return register_and_login(api_client)


def wait_for_server(url, process, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            if requests.get(url, timeout=1).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(0.1)
    return False


@pytest.fixture(scope="session")
def fastapi_server(setup_test_database):
    with socket.socket() as server_socket, tempfile.TemporaryFile(mode="w+") as log:
        server_socket.bind(("127.0.0.1", 0))
        server_socket.listen(128)
        origin = f"http://127.0.0.1:{server_socket.getsockname()[1]}"
        env = {
            **os.environ,
            "APP_ORIGIN": origin,
            "SMTP_HOST": "localhost",
            "SMTP_PORT": "1025",
        }
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--fd",
                str(server_socket.fileno()),
            ],
            pass_fds=(server_socket.fileno(),),
            stdout=log,
            stderr=log,
            env=env,
        )
        try:
            if not wait_for_server(origin, process):
                log.seek(0)
                raise RuntimeError(f"Test server failed to start:\n{log.read()}")
            yield origin
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


@pytest.fixture(scope="session")
def browser_context(request):
    with sync_playwright() as playwright:
        browser_type = getattr(playwright, request.config.getoption("--browser-engine"))
        browser = browser_type.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser_context):
    context = browser_context.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    yield page
    context.close()


def pytest_addoption(parser):
    parser.addoption(
        "--browser-engine",
        choices=("chromium", "firefox", "webkit"),
        default="chromium",
    )
    parser.addoption("--preserve-db", action="store_true", default=False)
    parser.addoption("--run-slow", action="store_true", default=False)


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-slow"):
        for item in items:
            if "slow" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="use --run-slow to run"))
