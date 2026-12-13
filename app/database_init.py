"""Explicit schema initialization through migrations; never runs at web startup."""

from pathlib import Path

from alembic import command
from alembic.config import Config


def init_db() -> None:
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    command.upgrade(config, "head")


if __name__ == "__main__":
    init_db()
