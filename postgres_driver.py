"""Small PostgreSQL driver used by the booking application's backend.

The driver reads connection settings from ``.env`` and can create a table from
a model class whose fields are declared through Python type annotations.
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Iterator, Mapping, Type, get_type_hints

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row


_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class PostgresSQLDriver:
    """Context-managed PostgreSQL connection with basic parameterized queries."""

    def __init__(self) -> None:
        load_dotenv()
        self.connection: psycopg.Connection | None = None
        self._transaction_depth = 0

    def __enter__(self) -> "PostgresSQLDriver":
        required_settings = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
        missing = [name for name in required_settings if not os.getenv(name)]
        if missing:
            joined = ", ".join(missing)
            raise RuntimeError(
                f"Missing PostgreSQL settings in .env: {joined}. "
                "Copy .env.example to .env and fill in its values."
            )

        self.connection = psycopg.connect(
            host=os.environ["DB_HOST"],
            port=os.environ["DB_PORT"],
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            row_factory=dict_row,
        )
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        if self.connection is not None:
            if exc_type is not None:
                self.connection.rollback()
            self.connection.close()
            self.connection = None

    @staticmethod
    def _identifier(name: str) -> str:
        """Return a validated SQL identifier.

        Values are always passed separately as SQL parameters. Identifiers cannot
        be parameters in PostgreSQL, therefore they are validated strictly.
        """
        if not _IDENTIFIER_PATTERN.fullmatch(name):
            raise ValueError(f"Invalid SQL identifier: {name!r}")
        return name

    def _require_connection(self) -> psycopg.Connection:
        if self.connection is None:
            raise RuntimeError("Database connection is not open. Use 'with PostgresSQLDriver()'.")
        return self.connection

    @staticmethod
    def _python_type_to_postgres(python_type: Type[Any]) -> str:
        """Map model annotations to PostgreSQL column types."""
        type_mapping = {
            int: "INTEGER",
            str: "VARCHAR(255)",
            bool: "BOOLEAN",
            float: "DOUBLE PRECISION",
            datetime: "TIMESTAMP",
            date: "DATE",
        }
        try:
            return type_mapping[python_type]
        except KeyError as error:
            name = getattr(python_type, "__name__", str(python_type))
            raise TypeError(f"Unsupported model field type: {name}") from error

    def _check_table_exists(self, table_name: str) -> bool:
        table_name = self._identifier(table_name)
        row = self.execute("SELECT to_regclass(%s) AS table_name", (f"public.{table_name}",), fetch_one=True)
        return row is not None and row["table_name"] is not None

    def create_table_from_model(self, model: Type[Any]) -> bool:
        """Create a PostgreSQL table from a model class when it does not exist.

        Models supply field annotations and optional metadata such as primary keys,
        identity columns, foreign keys, and simple CHECK constraints.
        """
        table_name = self._identifier(getattr(model, "__tablename__", model.__name__.lower()))
        if self._check_table_exists(table_name):
            return False

        annotations = get_type_hints(model)
        if not annotations:
            raise ValueError(f"Model {model.__name__} has no annotated fields.")

        primary_key = getattr(model, "__primary_key__", None)
        identity_columns = set(getattr(model, "__identity_columns__", set()))
        not_null_columns = set(getattr(model, "__not_null_columns__", set()))
        unique_columns = set(getattr(model, "__unique_columns__", set()))
        foreign_keys: Mapping[str, tuple[str, str]] = getattr(model, "__foreign_keys__", {})
        checks = tuple(getattr(model, "__check_constraints__", ()))

        unknown_columns = (
            identity_columns | not_null_columns | unique_columns | set(foreign_keys)
        ) - set(annotations)
        if unknown_columns:
            raise ValueError(f"Unknown model metadata columns: {', '.join(sorted(unknown_columns))}")

        definitions: list[str] = []
        for column_name, python_type in annotations.items():
            column_name = self._identifier(column_name)
            parts = [column_name, self._python_type_to_postgres(python_type)]
            if column_name in identity_columns:
                parts.append("GENERATED ALWAYS AS IDENTITY")
            if column_name == primary_key:
                parts.append("PRIMARY KEY")
            if column_name in not_null_columns:
                parts.append("NOT NULL")
            if column_name in unique_columns:
                parts.append("UNIQUE")
            definitions.append(" ".join(parts))

        for column_name, (referenced_table, referenced_column) in foreign_keys.items():
            definitions.append(
                "FOREIGN KEY "
                f"({self._identifier(column_name)}) REFERENCES "
                f"{self._identifier(referenced_table)} ({self._identifier(referenced_column)})"
            )
        for check in checks:
            definitions.append(f"CHECK ({check})")

        query = f"CREATE TABLE {table_name} ({', '.join(definitions)})"
        self.execute(query)
        return True

    def execute(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
        *,
        fetch_one: bool = False,
        fetch_all: bool = False,
    ) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Run a parameterized query and optionally return dictionary rows."""
        connection = self._require_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(query, params)
                if fetch_one:
                    result = cursor.fetchone()
                elif fetch_all:
                    result = cursor.fetchall()
                else:
                    result = None
            if self._transaction_depth == 0:
                connection.commit()
            return result
        except Exception:
            if self._transaction_depth == 0:
                connection.rollback()
            raise

    @contextmanager
    def transaction(self) -> Iterator["PostgresSQLDriver"]:
        """Run several statements as one database transaction."""
        connection = self._require_connection()
        self._transaction_depth += 1
        try:
            yield self
            self._transaction_depth -= 1
            if self._transaction_depth == 0:
                connection.commit()
        except Exception:
            self._transaction_depth -= 1
            if self._transaction_depth == 0:
                connection.rollback()
            raise

    def insert(self, table_name: str, data: Mapping[str, Any]) -> dict[str, Any]:
        """Insert one record and return its stored representation."""
        if not data:
            raise ValueError("Cannot insert an empty record.")
        table_name = self._identifier(table_name)
        columns = [self._identifier(column) for column in data]
        placeholders = ", ".join("%s" for _ in columns)
        query = (
            f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders}) "
            "RETURNING *"
        )
        result = self.execute(query, tuple(data.values()), fetch_one=True)
        assert isinstance(result, dict)
        return result

    def select(
        self,
        table_name: str,
        *,
        where: str = "",
        params: tuple[Any, ...] = (),
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Fetch records in ascending identifier order."""
        if limit < 1 or offset < 0:
            raise ValueError("limit must be positive and offset cannot be negative.")
        table_name = self._identifier(table_name)
        query = f"SELECT * FROM {table_name}"
        if where:
            query += f" WHERE {where}"
        query += " ORDER BY id LIMIT %s OFFSET %s"
        result = self.execute(query, params + (limit, offset), fetch_all=True)
        assert isinstance(result, list)
        return result

    def select_one(self, table_name: str, record_id: int) -> dict[str, Any] | None:
        """Fetch a single record by primary key."""
        table_name = self._identifier(table_name)
        result = self.execute(
            f"SELECT * FROM {table_name} WHERE id = %s", (record_id,), fetch_one=True
        )
        return result if isinstance(result, dict) else None

    def update(self, table_name: str, record_id: int, data: Mapping[str, Any]) -> dict[str, Any] | None:
        """Update a record and return it, or return ``None`` if it does not exist."""
        if not data:
            raise ValueError("No fields were provided for update.")
        table_name = self._identifier(table_name)
        assignments = ", ".join(f"{self._identifier(column)} = %s" for column in data)
        query = f"UPDATE {table_name} SET {assignments} WHERE id = %s RETURNING *"
        result = self.execute(query, tuple(data.values()) + (record_id,), fetch_one=True)
        return result if isinstance(result, dict) else None

    def delete(self, table_name: str, record_id: int) -> dict[str, Any] | None:
        """Delete a record and return it, or return ``None`` if it does not exist."""
        table_name = self._identifier(table_name)
        result = self.execute(
            f"DELETE FROM {table_name} WHERE id = %s RETURNING *", (record_id,), fetch_one=True
        )
        return result if isinstance(result, dict) else None
