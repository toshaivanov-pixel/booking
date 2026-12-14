"""Booking model used to generate the ``bookings`` database table."""

from datetime import datetime


class Booking:
    """A reservation that connects one user, one restaurant table, and a time slot."""

    __tablename__ = "bookings"
    __primary_key__ = "id"
    __identity_columns__ = {"id"}
    __not_null_columns__ = {
        "user_id",
        "table_id",
        "start_time",
        "end_time",
        "guests_count",
        "status",
    }
    __foreign_keys__ = {
        "user_id": ("users", "id"),
        "table_id": ("tables", "id"),
    }
    __check_constraints__ = ("guests_count > 0", "start_time < end_time")

    id: int
    user_id: int
    table_id: int
    start_time: datetime
    end_time: datetime
    guests_count: int
    status: str
