"""One metadata registry and a synchronous session per request."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.config import settings

Base = declarative_base()


def get_engine(database_url: str = settings.DATABASE_URL) -> Engine:
    return create_engine(
        database_url, pool_pre_ping=True, hide_parameters=True, echo=False
    )


def get_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


engine = get_engine()
SessionLocal = get_sessionmaker(engine)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
