"""Account fixtures enroll through SMTP confirmation before calculator tests."""

from uuid import uuid4

import pytest

from tests.e2e.helpers import register_verified
from tests.helpers import PASSWORD


@pytest.fixture
def account_data(db_session, fastapi_server):
    suffix = uuid4().hex[:12]
    return {
        "username": f"browser_{suffix}",
        "email": f"browser_{suffix}@example.com",
        "password": PASSWORD,
    }


@pytest.fixture
def registered_account(account_data, fastapi_server):
    return register_verified(fastapi_server, account_data)
