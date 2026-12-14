"""Command-line interface for the restaurant booking system."""

from __future__ import annotations

from typing import Any, Callable

import backend


def _ask(prompt: str, *, required: bool = True, default: str | None = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    while True:
        value = input(f"{prompt}{suffix}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        if not required:
            return ""
        print("This field is required.")


def _ask_int(prompt: str, *, required: bool = True, default: int | None = None) -> int | None:
    while True:
        raw = _ask(prompt, required=required, default=str(default) if default is not None else None)
        if not raw and not required:
            return None
        try:
            return int(raw)
        except ValueError:
            print("Enter an integer.")


def _print_records(records: list[dict[str, Any]]) -> None:
    if not records:
        print("No records found.")
        return
    columns = list(records[0])
    widths = {
        column: max(len(column), *(len(str(record.get(column, ""))) for record in records))
        for column in columns
    }
    print(" | ".join(column.ljust(widths[column]) for column in columns))
    print("-+-".join("-" * widths[column] for column in columns))
    for record in records:
        print(" | ".join(str(record.get(column, "")).ljust(widths[column]) for column in columns))


def _show_one(record: dict[str, Any] | None) -> None:
    _print_records([record] if record else [])


def _run(action: Callable[[], Any]) -> None:
    try:
        result = action()
        if isinstance(result, list):
            _print_records(result)
        elif isinstance(result, dict):
            _show_one(result)
        elif result is not None:
            print(result)
    except Exception as error:
        print(f"Error: {error}")


def _user_data(optional: bool = False) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for field, label, default in (
        ("first_name", "First name", None),
        ("last_name", "Last name", None),
        ("email", "Email", None),
        ("phone", "Phone", ""),
        ("role", "Role", "user"),
        ("status", "Status", "active"),
    ):
        value = _ask(label, required=not optional, default=default if not optional else None)
        if value or not optional:
            values[field] = value
    return values


def users_menu() -> None:
    while True:
        print("\nUsers: 1 Add | 2 List | 3 Find | 4 Update | 5 Delete | 0 Back")
        choice = input("Choice: ").strip()
        if choice == "1":
            _run(lambda: backend.create_user(**_user_data()))
        elif choice == "2":
            _run(backend.get_all_users)
        elif choice == "3":
            _run(lambda: backend.get_user_by_id(_ask_int("User ID") or 0))
        elif choice == "4":
            user_id = _ask_int("User ID") or 0
            _run(lambda: backend.update_user(user_id, **_user_data(optional=True)))
        elif choice == "5":
            _run(lambda: backend.delete_user(_ask_int("User ID") or 0))
        elif choice == "0":
            return
        else:
            print("Unknown command.")


def _table_data(optional: bool = False) -> dict[str, Any]:
    values: dict[str, Any] = {}
    number = _ask_int("Table number", required=not optional)
    capacity = _ask_int("Capacity", required=not optional)
    location = _ask("Location", required=not optional, default="hall" if not optional else None)
    status = _ask("Status", required=not optional, default="available" if not optional else None)
    for name, value in (("number", number), ("capacity", capacity), ("location", location), ("status", status)):
        if value is not None and (value != "" or not optional):
            values[name] = value
    return values


def tables_menu() -> None:
    while True:
        print("\nTables: 1 Add | 2 List | 3 Find | 4 Update | 5 Delete | 0 Back")
        choice = input("Choice: ").strip()
        if choice == "1":
            _run(lambda: backend.create_table(**_table_data()))
        elif choice == "2":
            _run(backend.get_all_tables)
        elif choice == "3":
            _run(lambda: backend.get_table_by_id(_ask_int("Table ID") or 0))
        elif choice == "4":
            table_id = _ask_int("Table ID") or 0
            _run(lambda: backend.update_table(table_id, **_table_data(optional=True)))
        elif choice == "5":
            _run(lambda: backend.delete_table(_ask_int("Table ID") or 0))
        elif choice == "0":
            return
        else:
            print("Unknown command.")


def _booking_data(optional: bool = False) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for name, label, converter, default in (
        ("user_id", "User ID", int, None),
        ("table_id", "Table ID", int, None),
        ("start_time", "Start (YYYY-MM-DD HH:MM)", str, None),
        ("end_time", "End (YYYY-MM-DD HH:MM)", str, None),
        ("guests_count", "Guests count", int, None),
        ("status", "Status", str, "confirmed"),
    ):
        raw = _ask(label, required=not optional, default=default if not optional else None)
        if raw:
            try:
                values[name] = converter(raw)
            except ValueError:
                print(f"{label} must be a number.")
                return _booking_data(optional=optional)
    return values


def check_availability() -> None:
    table_id = _ask_int("Table ID") or 0
    start = _ask("Start (YYYY-MM-DD HH:MM)")
    end = _ask("End (YYYY-MM-DD HH:MM)")
    available = backend.check_table_availability(table_id, start, end)
    print("Table is available." if available else "Table is already booked for this time.")


def bookings_menu() -> None:
    while True:
        print("\nBookings: 1 Add | 2 List | 3 Find | 4 Update | 5 Delete | 6 Check availability | 0 Back")
        choice = input("Choice: ").strip()
        if choice == "1":
            _run(lambda: backend.create_booking(**_booking_data()))
        elif choice == "2":
            _run(backend.get_all_bookings)
        elif choice == "3":
            _run(lambda: backend.get_booking_by_id(_ask_int("Booking ID") or 0))
        elif choice == "4":
            booking_id = _ask_int("Booking ID") or 0
            _run(lambda: backend.update_booking(booking_id, **_booking_data(optional=True)))
        elif choice == "5":
            _run(lambda: backend.delete_booking(_ask_int("Booking ID") or 0))
        elif choice == "6":
            _run(check_availability)
        elif choice == "0":
            return
        else:
            print("Unknown command.")


def main() -> None:
    print("Restaurant booking CLI")
    while True:
        print("\n1 Users | 2 Tables | 3 Bookings | 4 Create database tables | 5 Add demo data | 0 Exit")
        choice = input("Choice: ").strip()
        if choice == "1":
            users_menu()
        elif choice == "2":
            tables_menu()
        elif choice == "3":
            bookings_menu()
        elif choice == "4":
            _run(backend.create_tables)
        elif choice == "5":
            _run(backend.seed_demo_data)
        elif choice == "0":
            print("Goodbye!")
            return
        else:
            print("Unknown command.")


if __name__ == "__main__":
    main()
