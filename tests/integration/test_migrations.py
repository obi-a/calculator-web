"""Exercise a fresh installation and a populated legacy schema without touching application data."""

from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.check_legacy_schema import check_legacy_schema
from app.config import settings
from tests.conftest import assert_test_database, test_engine


def test_migration_preserves_existing_accounts_and_calculations(setup_test_database):
    assert_test_database(settings.DATABASE_URL)
    schema = f"migration_{uuid4().hex}"
    identifier, calculation = uuid4(), uuid4()
    with test_engine.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.commit()
        try:
            connection.execute(text(f'SET search_path TO "{schema}"'))
            connection.commit()
            config = Config("alembic.ini")
            config.attributes["connection"] = connection
            command.upgrade(config, "0001_baseline")
            # Reproduce the original, unversioned schema before adopting it.
            connection.execute(text("DROP TABLE alembic_version"))
            connection.commit()
            check_legacy_schema(connection, schema)
            connection.execute(
                text("ALTER TABLE calculations ADD COLUMN unexpected text")
            )
            with pytest.raises(RuntimeError, match="columns differ"):
                check_legacy_schema(connection, schema)
            connection.execute(text("ALTER TABLE calculations DROP COLUMN unexpected"))
            connection.execute(
                text("""
                INSERT INTO users (id, username, email, password_hash, is_active, is_verified, created_at, updated_at)
                VALUES (:id, 'legacy', 'legacy@example.com', 'original-password-hash', true, false, now(), now())
            """),
                {"id": identifier},
            )
            connection.execute(
                text("""
                INSERT INTO calculations (id, user_id, a, b, type) VALUES (:id, :owner, 10, 2, 'add')
            """),
                {"id": calculation, "owner": identifier},
            )
            connection.commit()
            command.stamp(config, "0001_baseline")
            command.upgrade(config, "head")
            user = connection.execute(
                text(
                    "SELECT id, password_hash, token_version, pending_email, is_verified FROM users"
                )
            ).one()
            assert (
                user.id == identifier and user.password_hash == "original-password-hash"
            )
            assert (
                user.token_version == 0
                and user.pending_email is None
                and not user.is_verified
            )
            assert (
                connection.execute(
                    text("SELECT user_id FROM calculations")
                ).scalar_one()
                == identifier
            )
            assert "account_tokens" in inspect(connection).get_table_names(
                schema=schema
            )
            # Roll back the additive migration without dropping original records.
            connection.commit()
            command.downgrade(config, "0001_baseline")
            assert (
                connection.execute(
                    text("SELECT count(*) FROM calculations")
                ).scalar_one()
                == 1
            )
            connection.commit()
            command.upgrade(config, "head")
            connection.commit()
        finally:
            connection.rollback()
            connection.execute(text("SET search_path TO public"))
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            connection.commit()
