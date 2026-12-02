import sqlite3
from datetime import date, datetime

import pytest

from features.db import db


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "get_connection", lambda: sqlite3.connect(tmp_path / "adapter.db"))
    db.execute_modifying_query("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)", ())


def test_sqlite_tuple_shapes_and_returning_commit(database):
    first = db.fetch_one("INSERT INTO sample VALUES (1, ?) RETURNING id, value", (date(2026, 12, 1),))
    second = db.fetch_one(
        "INSERT INTO sample VALUES (2, ?) RETURNING id, value",
        (datetime(2026, 12, 1, 13, 30),),
    )
    assert first == (1, "2026-12-01")
    assert second == (2, "2026-12-01 13:30:00")
    assert db.fetch_all("SELECT * FROM sample ORDER BY id", ()) == [first, second]
    assert db.fetch_one("SELECT * FROM sample WHERE id = ?", (99,)) is None


def test_sqlite_batch_rolls_back(database):
    insert = "INSERT INTO sample VALUES (?, ?)"
    with pytest.raises(sqlite3.IntegrityError):
        db.execute_batch([(insert, (1, "first")), (insert, (1, "duplicate"))])
    assert db.fetch_all("SELECT * FROM sample", ()) == []
