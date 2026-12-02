import sqlite3
from contextlib import closing
from datetime import date, datetime

from flask import has_request_context, request

from config.config import getConfig
from libs.logging.logging import logger


def init_db():
    try:
        with closing(get_connection()):
            logger.info("Database initialized successfully using file %s", getConfig().DB_FILE)
    except Exception as error:
        logger.fatal("Failed to initialize database: %s", error)


def get_connection() -> sqlite3.Connection:
    # Open a connection per operation. A SQLite connection belongs to the thread
    # that opened it, and SQLite serializes writes across connections.
    # Keep multi-statement transactions on one connection and commit or roll back together.
    return sqlite3.connect(getConfig().DB_FILE)


def _worker_db():
    if has_request_context() and "workers.env" in request.environ:
        db = request.environ["workers.env"].DB
        if db is None:
            raise RuntimeError("Missing FilmZone D1 database binding")
        return db
    return None


def _parameters(params):
    return tuple(
        value.isoformat(" ") if isinstance(value, datetime)
        else value.isoformat() if isinstance(value, date)
        else int(value) if isinstance(value, bool)
        else value
        for value in params
    )


def _prepare(db, query, params):
    statement = db.prepare(query)
    return statement.bind(*params) if params else statement


def _fetch(query, params, *, one):
    params = _parameters(params)
    db = _worker_db()
    if db is not None:
        from pyodide.ffi import run_sync

        rows = run_sync(_prepare(db, query, params).raw())
        if one:
            return tuple(rows[0]) if rows else None
        return [tuple(row) for row in rows]

    with closing(get_connection()) as connection, connection:
        cursor = connection.execute(query, params)
        return cursor.fetchone() if one else cursor.fetchall()


def fetch_one(query, params):
    return _fetch(query, params, one=True)


def fetch_all(query, params):
    return _fetch(query, params, one=False)


def execute_modifying_query(query, params) -> None:
    params = _parameters(params)
    db = _worker_db()
    if db is not None:
        from pyodide.ffi import run_sync

        run_sync(_prepare(db, query, params).run())
        return

    with closing(get_connection()) as connection, connection:
        connection.execute(query, params)


def execute_batch(statements) -> None:
    statements = [(query, _parameters(params)) for query, params in statements]
    db = _worker_db()
    if db is not None:
        from pyodide.ffi import run_sync

        run_sync(db.batch([_prepare(db, query, params) for query, params in statements]))
        return

    with closing(get_connection()) as connection, connection:
        connection.execute("BEGIN")
        for query, params in statements:
            connection.execute(query, params)
