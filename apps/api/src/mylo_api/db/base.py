"""Declarative base for ORM models, bound to the dedicated `app` schema."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

APP_SCHEMA = "app"

# Standard SQLAlchemy naming convention so every auto-generated constraint/
# index gets an explicit, deterministic name (required: "use explicit
# constraint and index names"), instead of hand-naming each one. Multi-column
# constraints that need a more specific name (composite FKs, partial unique
# indexes) still pass an explicit `name=` that overrides this.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all ORM models.

    All tables are created in the `app` schema rather than `public`, matching
    the database roles and grants configured in `infra/postgres`.
    """

    metadata = MetaData(schema=APP_SCHEMA, naming_convention=NAMING_CONVENTION)
