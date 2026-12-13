"""One metadata registry and parameter-hidden engines."""

from unittest.mock import patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.database import Base, get_engine
from app.models.account_token import AccountToken
from app.models.calculation import Calculation
from app.models.user import User
from tests.conftest import assert_test_database


def test_models_share_metadata():
    assert all(
        model.metadata is Base.metadata for model in [User, Calculation, AccountToken]
    )


def test_engine_hides_parameters():
    engine = get_engine()
    assert engine.echo is False
    assert engine.hide_parameters is True
    engine.dispose()


def test_engine_errors_propagate():
    with patch(
        "app.database.create_engine", side_effect=SQLAlchemyError("engine error")
    ):
        with pytest.raises(SQLAlchemyError):
            get_engine()


@pytest.mark.parametrize(
    "url", ["postgresql://localhost/fastapi_db", "postgresql://localhost/production"]
)
def test_destructive_fixtures_refuse_application_database(url):
    with pytest.raises(RuntimeError):
        assert_test_database(url)
