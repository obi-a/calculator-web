"""Use the same settings and metadata as the application."""

from alembic import context

import app.models  # noqa: F401 -- register all model tables before inspecting metadata.
from app.config import settings
from app.database import Base, get_engine

target_metadata = Base.metadata


def run_migrations():
    options = {"target_metadata": target_metadata, "compare_type": True}
    if context.is_offline_mode():
        context.configure(url=settings.DATABASE_URL, literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
    elif context.config.attributes.get("connection") is not None:
        context.configure(connection=context.config.attributes["connection"], **options)
        with context.begin_transaction():
            context.run_migrations()
    else:
        engine = get_engine(settings.DATABASE_URL)
        try:
            with engine.connect() as connection:
                context.configure(connection=connection, **options)
                with context.begin_transaction():
                    context.run_migrations()
        finally:
            engine.dispose()


run_migrations()
