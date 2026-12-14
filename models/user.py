"""User model used to generate the ``users`` database table."""


class User:
    """A restaurant customer or application administrator."""

    __tablename__ = "users"
    __primary_key__ = "id"
    __identity_columns__ = {"id"}
    __not_null_columns__ = {"first_name", "last_name", "email", "role", "status"}
    __unique_columns__ = {"email"}

    id: int
    first_name: str
    last_name: str
    email: str
    phone: str
    role: str
    status: str
