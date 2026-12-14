"""Restaurant table model used to generate the ``tables`` database table."""


class Table:
    """A physical table that can be reserved by a customer."""

    __tablename__ = "tables"
    __primary_key__ = "id"
    __identity_columns__ = {"id"}
    __not_null_columns__ = {"number", "capacity", "location", "status"}
    __unique_columns__ = {"number"}
    __check_constraints__ = ("capacity > 0", "number > 0")

    id: int
    number: int
    capacity: int
    location: str
    status: str
