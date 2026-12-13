"""Read-only guard before an operator stamps an existing database at the baseline."""

from sqlalchemy import Connection, inspect

import app.models  # noqa: F401 -- populate shared metadata.
from app.database import Base, engine


def check_legacy_schema(connection: Connection, schema: str | None = None) -> None:
    inspector = inspect(connection)
    expected_tables = {"users", "calculations"}
    if set(inspector.get_table_names(schema=schema)) != expected_tables:
        raise RuntimeError(
            "Expected only unversioned users and calculations tables. Inspect the schema before proceeding."
        )
    for name in sorted(expected_tables):
        expected = {
            column.name: column
            for column in Base.metadata.tables[name].columns
            if column.name not in {"token_version", "pending_email"}
        }
        actual = {
            column["name"]: column
            for column in inspector.get_columns(name, schema=schema)
        }
        if expected.keys() != actual.keys():
            raise RuntimeError(f"{name}: columns differ from the baseline")
        for key, column in expected.items():
            found = actual[key]
            if (
                found["type"]._type_affinity != column.type._type_affinity
                or getattr(found["type"], "length", None)
                != getattr(column.type, "length", None)
                or found["nullable"] != column.nullable
            ):
                raise RuntimeError(
                    f"{name}.{key}: type or nullability differs from the baseline"
                )
        if inspector.get_pk_constraint(name, schema=schema)["constrained_columns"] != [
            "id"
        ]:
            raise RuntimeError(f"{name}: primary key differs from the baseline")
    unique = {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("users", schema=schema)
    }
    if not {("email",), ("username",)} <= unique:
        raise RuntimeError("User email and username must have unique constraints")
    foreign_keys = inspector.get_foreign_keys("calculations", schema=schema)
    if not any(
        key["constrained_columns"] == ["user_id"]
        and key["referred_table"] == "users"
        and key["referred_columns"] == ["id"]
        and key["options"].get("ondelete") == "CASCADE"
        for key in foreign_keys
    ):
        raise RuntimeError(
            "Calculation ownership foreign key differs from the baseline"
        )
    if not any(
        index["column_names"] == ["user_id"]
        for index in inspector.get_indexes("calculations", schema=schema)
    ):
        raise RuntimeError("Calculation ownership index is missing")


if __name__ == "__main__":
    with engine.connect() as connection:
        check_legacy_schema(connection)
    print(
        "Schema matches 0001_baseline. No changes were made. Back up the database before stamping."
    )
