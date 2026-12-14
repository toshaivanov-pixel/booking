"""Business logic and complete CRUD operations for the booking system."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

from models import Booking, Table, User
from postgres_driver import PostgresSQLDriver


USER_FIELDS = {"first_name", "last_name", "email", "phone", "role", "status"}
TABLE_FIELDS = {"number", "capacity", "location", "status"}
BOOKING_FIELDS = {"user_id", "table_id", "start_time", "end_time", "guests_count", "status"}


def create_tables() -> dict[str, bool]:
    """Create all database tables from the three model classes."""
    with PostgresSQLDriver() as db:
        return {
            "users": db.create_table_from_model(User),
            "tables": db.create_table_from_model(Table),
            "bookings": db.create_table_from_model(Booking),
        }


def _only_allowed(data: Mapping[str, Any], allowed_fields: set[str]) -> dict[str, Any]:
    """Reject unknown fields instead of silently ignoring caller mistakes."""
    unknown_fields = set(data) - allowed_fields
    if unknown_fields:
        raise ValueError(f"Unknown fields: {', '.join(sorted(unknown_fields))}")
    return dict(data)


def _as_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError as error:
            raise ValueError("Date and time must use YYYY-MM-DD HH:MM format.") from error
    raise TypeError("Date and time must be datetime or a YYYY-MM-DD HH:MM string.")


def _validate_booking_times(start_time: datetime, end_time: datetime) -> None:
    if start_time >= end_time:
        raise ValueError("Booking end time must be later than its start time.")


def _lock_booking_tables(db: PostgresSQLDriver, table_ids: Iterable[int]) -> None:
    """Serialize booking changes for each affected restaurant table.

    PostgreSQL advisory transaction locks prevent two simultaneous backend calls
    from both approving the same otherwise-free time slot.
    """
    for table_id in sorted(set(table_ids)):
        db.execute("SELECT pg_advisory_xact_lock(%s)", (table_id,), fetch_one=True)


# Users CRUD
def create_user(
    first_name: str,
    last_name: str,
    email: str,
    phone: str = "",
    role: str = "user",
    status: str = "active",
) -> dict[str, Any]:
    with PostgresSQLDriver() as db:
        return db.insert(
            "users",
            {
                "first_name": first_name,
                "last_name": last_name,
                "email": email,
                "phone": phone,
                "role": role,
                "status": status,
            },
        )


def get_all_users(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    with PostgresSQLDriver() as db:
        return db.select("users", limit=limit, offset=offset)


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.select_one("users", user_id)


def update_user(user_id: int, **fields: Any) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.update("users", user_id, _only_allowed(fields, USER_FIELDS))


def delete_user(user_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.delete("users", user_id)


# Restaurant tables CRUD
def create_table(
    number: int, capacity: int, location: str = "hall", status: str = "available"
) -> dict[str, Any]:
    with PostgresSQLDriver() as db:
        return db.insert(
            "tables",
            {
                "number": number,
                "capacity": capacity,
                "location": location,
                "status": status,
            },
        )


def get_all_tables(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    with PostgresSQLDriver() as db:
        return db.select("tables", limit=limit, offset=offset)


def get_table_by_id(table_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.select_one("tables", table_id)


def update_table(table_id: int, **fields: Any) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.update("tables", table_id, _only_allowed(fields, TABLE_FIELDS))


def delete_table(table_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.delete("tables", table_id)


# Bookings CRUD and availability
def check_table_availability(
    table_id: int,
    start_time: datetime | str,
    end_time: datetime | str,
    *,
    exclude_booking_id: int | None = None,
    db: PostgresSQLDriver | None = None,
) -> bool:
    """Return whether a table has no overlapping active booking.

    Two reservations overlap only when ``existing.start < requested.end`` and
    ``existing.end > requested.start``. Therefore adjacent slots, such as
    17:00–19:00 and 19:00–21:00, are valid.
    """
    start = _as_datetime(start_time)
    end = _as_datetime(end_time)
    _validate_booking_times(start, end)

    query = """
        SELECT 1
        FROM bookings
        WHERE table_id = %s
          AND status <> 'cancelled'
          AND start_time < %s
          AND end_time > %s
    """
    params: tuple[Any, ...] = (table_id, end, start)
    if exclude_booking_id is not None:
        query += " AND id <> %s"
        params += (exclude_booking_id,)
    query += " LIMIT 1"

    if db is not None:
        return db.execute(query, params, fetch_one=True) is None
    with PostgresSQLDriver() as active_db:
        return active_db.execute(query, params, fetch_one=True) is None


def _validate_booking_data(data: Mapping[str, Any]) -> dict[str, Any]:
    booking = _only_allowed(data, BOOKING_FIELDS)
    required = {"user_id", "table_id", "start_time", "end_time", "guests_count"}
    missing = required - set(booking)
    if missing:
        raise ValueError(f"Missing booking fields: {', '.join(sorted(missing))}")
    booking["start_time"] = _as_datetime(booking["start_time"])
    booking["end_time"] = _as_datetime(booking["end_time"])
    _validate_booking_times(booking["start_time"], booking["end_time"])
    if int(booking["guests_count"]) < 1:
        raise ValueError("Guests count must be positive.")
    booking["guests_count"] = int(booking["guests_count"])
    booking["status"] = booking.get("status", "confirmed")
    return booking


def _ensure_table_capacity(db: PostgresSQLDriver, table_id: int, guests_count: int) -> None:
    restaurant_table = db.select_one("tables", table_id)
    if restaurant_table is None:
        raise ValueError(f"Restaurant table with id={table_id} does not exist.")
    if restaurant_table["capacity"] < guests_count:
        raise ValueError(
            f"Table {restaurant_table['number']} has capacity {restaurant_table['capacity']}, "
            f"but {guests_count} guests were requested."
        )


def create_booking(
    user_id: int,
    table_id: int,
    start_time: datetime | str,
    end_time: datetime | str,
    guests_count: int,
    status: str = "confirmed",
) -> dict[str, Any]:
    booking = _validate_booking_data(
        {
            "user_id": user_id,
            "table_id": table_id,
            "start_time": start_time,
            "end_time": end_time,
            "guests_count": guests_count,
            "status": status,
        }
    )
    with PostgresSQLDriver() as db, db.transaction():
        _lock_booking_tables(db, (booking["table_id"],))
        _ensure_table_capacity(db, booking["table_id"], booking["guests_count"])
        if booking["status"] != "cancelled" and not check_table_availability(
            booking["table_id"], booking["start_time"], booking["end_time"], db=db
        ):
            raise ValueError("This table is already booked for the selected time interval.")
        return db.insert("bookings", booking)


def get_all_bookings(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    with PostgresSQLDriver() as db:
        return db.select("bookings", limit=limit, offset=offset)


def get_booking_by_id(booking_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.select_one("bookings", booking_id)


def update_booking(booking_id: int, **fields: Any) -> dict[str, Any] | None:
    updates = _only_allowed(fields, BOOKING_FIELDS)
    if not updates:
        raise ValueError("No fields were provided for update.")

    with PostgresSQLDriver() as db, db.transaction():
        current = db.select_one("bookings", booking_id)
        if current is None:
            return None
        merged = {field: current[field] for field in BOOKING_FIELDS}
        merged.update(updates)
        normalized = _validate_booking_data(merged)
        _lock_booking_tables(db, (current["table_id"], normalized["table_id"]))
        _ensure_table_capacity(db, normalized["table_id"], normalized["guests_count"])
        if normalized["status"] != "cancelled" and not check_table_availability(
            normalized["table_id"],
            normalized["start_time"],
            normalized["end_time"],
            exclude_booking_id=booking_id,
            db=db,
        ):
            raise ValueError("This table is already booked for the selected time interval.")
        return db.update("bookings", booking_id, normalized)


def delete_booking(booking_id: int) -> dict[str, Any] | None:
    with PostgresSQLDriver() as db:
        return db.delete("bookings", booking_id)


def seed_demo_data() -> dict[str, int]:
    """Add at least three users, three tables, and two non-overlapping bookings.

    Existing records with the same email or table number are reused, making this
    command safe to run several times.
    """
    user_specs = (
        ("Ivan", "Petrov", "ivan.petrov@example.com", "+79990000001"),
        ("Anna", "Sokolova", "anna.sokolova@example.com", "+79990000002"),
        ("Maria", "Volkova", "maria.volkova@example.com", "+79990000003"),
    )
    table_specs = ((1, 2, "hall"), (2, 4, "terrace"), (3, 6, "vip"))
    users = {user["email"]: user for user in get_all_users(limit=1000)}
    restaurant_tables = {table["number"]: table for table in get_all_tables(limit=1000)}

    for first_name, last_name, email, phone in user_specs:
        if email not in users:
            users[email] = create_user(first_name, last_name, email, phone)
    for number, capacity, location in table_specs:
        if number not in restaurant_tables:
            restaurant_tables[number] = create_table(number, capacity, location)

    bookings_to_add = (
        (users["ivan.petrov@example.com"]["id"], restaurant_tables[1]["id"], "2027-01-10 17:00", "2027-01-10 19:00", 2),
        (users["anna.sokolova@example.com"]["id"], restaurant_tables[2]["id"], "2027-01-10 18:00", "2027-01-10 20:00", 4),
    )
    created_bookings = 0
    for booking in bookings_to_add:
        if check_table_availability(booking[1], booking[2], booking[3]):
            create_booking(*booking)
            created_bookings += 1
    return {"users": len(users), "tables": len(restaurant_tables), "new_bookings": created_bookings}


if __name__ == "__main__":
    results = create_tables()
    print("Table creation result:", results)
