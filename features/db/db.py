from collections.abc import Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING

from flask import request

if TYPE_CHECKING:
    from pyodide.ffi import JsProxy

SqlParameters = Sequence[str | int | float | bool | date | None]


def require_d1_binding(bindings: "JsProxy") -> "JsProxy":
    db = getattr(bindings, "DB", None)
    if db is None:
        raise RuntimeError("Missing FilmZone D1 database binding: DB")
    return db


def _request_db() -> "JsProxy":
    return require_d1_binding(request.environ.get("workers.env"))


def _serialize_parameter(value: str | int | float | bool | date | None) -> str | int | float | None:
    if isinstance(value, datetime):
        return value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return int(value)
    return value


def _prepare(db: "JsProxy", query: str, params: SqlParameters) -> "JsProxy":
    statement = db.prepare(query)
    return statement.bind(*(_serialize_parameter(value) for value in params)) if params else statement


def fetch_one(query: str, params: SqlParameters) -> tuple | None:
    from pyodide.ffi import run_sync

    rows = run_sync(_prepare(_request_db(), query, params).raw())
    return tuple(rows[0]) if rows else None


def fetch_all(query: str, params: SqlParameters) -> list[tuple]:
    from pyodide.ffi import run_sync

    rows = run_sync(_prepare(_request_db(), query, params).raw())
    return [tuple(row) for row in rows]


def execute_modifying_query(query: str, params: SqlParameters) -> None:
    from pyodide.ffi import run_sync

    run_sync(_prepare(_request_db(), query, params).run())


def execute_batch(statements: Sequence[tuple[str, SqlParameters]]) -> None:
    from pyodide.ffi import run_sync

    db = _request_db()
    run_sync(db.batch([_prepare(db, query, params) for query, params in statements]))
