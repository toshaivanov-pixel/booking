"""Focused tests for model-based schema creation and availability checks."""

from __future__ import annotations

import unittest
from datetime import datetime
from typing import Any
from unittest.mock import patch

import backend
from models import Booking
from postgres_driver import PostgresSQLDriver


class RecordingDriver(PostgresSQLDriver):
    """Driver double that records SQL without connecting to PostgreSQL."""

    def __init__(self, result: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.result = result
        self.queries: list[tuple[str, tuple[Any, ...] | None]] = []

    def _check_table_exists(self, table_name: str) -> bool:
        return False

    def execute(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
        *,
        fetch_one: bool = False,
        fetch_all: bool = False,
    ) -> dict[str, Any] | None:
        self.queries.append((query, params))
        return self.result if fetch_one else None


class BookingLogicTests(unittest.TestCase):
    def test_create_user_and_table_pass_only_model_fields_to_driver(self) -> None:
        class InsertRecordingDriver:
            def __init__(self) -> None:
                self.inserts: list[tuple[str, dict[str, Any]]] = []

            def __enter__(self) -> "InsertRecordingDriver":
                return self

            def __exit__(self, *args: Any) -> None:
                return None

            def insert(self, table_name: str, data: dict[str, Any]) -> dict[str, Any]:
                self.inserts.append((table_name, data))
                return data

        user_driver = InsertRecordingDriver()
        with patch("backend.PostgresSQLDriver", return_value=user_driver):
            backend.create_user("Ivan", "Petrov", "ivan@example.com")
        self.assertEqual(set(user_driver.inserts[0][1]), backend.USER_FIELDS)

        table_driver = InsertRecordingDriver()
        with patch("backend.PostgresSQLDriver", return_value=table_driver):
            backend.create_table(1, 2)
        self.assertEqual(set(table_driver.inserts[0][1]), backend.TABLE_FIELDS)

    def test_create_table_from_model_builds_foreign_keys_and_time_check(self) -> None:
        db = RecordingDriver()

        created = db.create_table_from_model(Booking)

        self.assertTrue(created)
        query = db.queries[0][0]
        self.assertIn("CREATE TABLE bookings", query)
        self.assertIn("user_id INTEGER NOT NULL", query)
        self.assertIn("FOREIGN KEY (user_id) REFERENCES users (id)", query)
        self.assertIn("CHECK (start_time < end_time)", query)

    def test_availability_is_true_when_no_overlapping_booking_is_returned(self) -> None:
        db = RecordingDriver(result=None)

        available = backend.check_table_availability(
            1, "2027-01-10 19:00", "2027-01-10 21:00", db=db
        )

        self.assertTrue(available)
        query, params = db.queries[0]
        self.assertIn("start_time < %s", query)
        self.assertIn("end_time > %s", query)
        self.assertEqual(params[0], 1)

    def test_availability_is_false_when_an_overlap_is_returned(self) -> None:
        db = RecordingDriver(result={"exists": 1})

        available = backend.check_table_availability(
            1,
            datetime(2027, 1, 10, 18, 0),
            datetime(2027, 1, 10, 19, 0),
            db=db,
        )

        self.assertFalse(available)

    def test_reversed_booking_interval_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "end time"):
            backend.check_table_availability(1, "2027-01-10 21:00", "2027-01-10 19:00", db=RecordingDriver())

    def test_create_booking_passes_only_booking_fields_to_validation(self) -> None:
        captured: dict[str, Any] = {}

        def capture(data: dict[str, Any]) -> dict[str, Any]:
            captured.update(data)
            raise RuntimeError("Stop after input validation")

        with patch("backend._validate_booking_data", side_effect=capture):
            with self.assertRaisesRegex(RuntimeError, "Stop after input validation"):
                backend.create_booking(1, 2, "2027-01-10 17:00", "2027-01-10 19:00", 2)

        self.assertEqual(captured.keys(), backend.BOOKING_FIELDS)


if __name__ == "__main__":
    unittest.main()
