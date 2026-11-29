"""Custom column types.

pgvector is installed in the `app` schema (infra/postgres/init), which is not
on the roles' search_path, so the type and its operators are always written
schema-qualified: `app.vector` and `OPERATOR(app.<=>)`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.types import UserDefinedType


class AppVector(UserDefinedType):
    """`app.vector` without a fixed dimension.

    One column holds vectors from different models (e.g. 768-d image and
    1536-d text embeddings); the row's `dimensions` column plus a CHECK keep
    each row honest, and searches always filter by model first.
    """

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "app.vector"

    def bind_processor(self, dialect):  # list[float] -> '[0.1,0.2]'
        def process(value):
            if value is None:
                return None
            return "[" + ",".join(repr(float(v)) for v in value) + "]"

        return process

    def result_processor(self, dialect, coltype):  # '[0.1,0.2]' -> list[float]
        def process(value):
            if value is None:
                return None
            if isinstance(value, str):
                return [float(v) for v in value.strip("[]").split(",") if v]
            return list(value)

        return process


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in values) + "]"
