"""Declarative base for ORM models, bound to the dedicated `app` schema."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

APP_SCHEMA = "app"


class Base(DeclarativeBase):
    """Base class for all ORM models.

    All tables are created in the `app` schema rather than `public`, matching
    the database roles and grants configured in `infra/postgres`.
    """

    metadata = MetaData(schema=APP_SCHEMA)
