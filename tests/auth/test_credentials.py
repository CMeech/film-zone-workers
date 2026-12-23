import hashlib
import hmac
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from config.config import getConfig
from config.env_config import ConfigError
from features.db import db
from features.users import user_repository
from features.users.role import Role
from libs.auth.credentials import hash_credential, verify_credential
from libs.init.init_app import create_app


@pytest.fixture()
def app():
    return create_app(initialize_sqlite=False)


@pytest.fixture()
def credential_db(tmp_path, monkeypatch, app):
    database_path = tmp_path / "credentials.db"
    migrations = Path(__file__).resolve().parents[2] / "db/migrations"
    with closing(sqlite3.connect(database_path)) as connection, connection:
        for migration in sorted(migrations.glob("*.sql")):
            connection.executescript(migration.read_text().split("-- migrate:down")[0])
        connection.executemany(
            "INSERT INTO Teams (id, year, name) VALUES (?, 2026, ?)",
            [(1, "First"), (2, "Second")],
        )
    monkeypatch.setattr(db, "get_connection", lambda: sqlite3.connect(database_path))
    with app.app_context():
        yield database_path


@pytest.mark.parametrize("key", [None, "", " ", "session-key"])
def test_app_rejects_missing_or_reused_credential_key(key: str | None):
    environ = {"FLASK_SECRET_KEY": "session-key"}
    if key is not None:
        environ["HMAC_SECRET_KEY"] = key
    with pytest.raises(ConfigError, match="HMAC_SECRET_KEY"):
        create_app(initialize_sqlite=False, config=getConfig(environ))


def test_hmac_checks_exact_utf8_credential(credential_db, app):
    expected = hmac.new(app.config["HMAC_SECRET_KEY"], " É ".encode(), "sha256").hexdigest()
    assert hash_credential(" É ") == expected
    assert verify_credential(expected, " É ")
    assert not verify_credential(expected, "é")
    assert not verify_credential(hashlib.sha256(" É ".encode()).hexdigest(), " É ")
    assert not verify_credential("scrypt:32768:8:1$salt$digest", " É ")


def test_named_login_and_password_reset(credential_db):
    password_hash = hash_credential("shared")
    coach = user_repository.create_user("coach", "Coach", password_hash, Role.COACH)
    admin = user_repository.create_user("admin", "Admin", password_hash, Role.ADMIN)
    assert user_repository.verify_coach_login("coach", "shared").id == coach.id
    assert user_repository.verify_coach_login("admin", "shared").id == admin.id
    assert user_repository.verify_coach_login("coach", "incorrect") is None
    assert user_repository.verify_player_login("shared") is None

    user_repository.reset_password(coach.id, hash_credential("updated"))
    assert user_repository.verify_coach_login("coach", "shared") is None
    assert user_repository.verify_coach_login("coach", "updated").id == coach.id


def test_player_accounts_keep_independent_codes_and_team_links(credential_db):
    user_repository.create_access_code(hash_credential("Falcons"), 1)
    user_repository.create_access_code(hash_credential("falcons"), 1)
    player = user_repository.verify_player_login("Falcons")
    other_player = user_repository.verify_player_login("falcons")
    assert player.id != other_player.id
    with closing(sqlite3.connect(credential_db)) as connection, connection:
        connection.execute(
            "INSERT INTO UserTeams (user_id, team_id) VALUES (?, 2)", (player.id,)
        )

    with pytest.raises(sqlite3.IntegrityError):
        user_repository.create_access_code(hash_credential("Falcons"), 2)
    with pytest.raises(sqlite3.IntegrityError):
        user_repository.reset_password(player.id, hash_credential("falcons"))

    assert user_repository.verify_player_login("Falcons").id == player.id
    assert user_repository.get_user_teams(other_player.id) == [(1,)]
    user_repository.reset_password(player.id, hash_credential("new code"))
    assert user_repository.verify_player_login("Falcons") is None
    assert user_repository.verify_player_login("new code").id == player.id
    assert sorted(user_repository.get_user_teams(player.id)) == [(1,), (2,)]


def test_player_creation_rolls_back_on_invalid_team(credential_db):
    with pytest.raises(sqlite3.IntegrityError):
        user_repository.create_access_code(hash_credential("code"), 404)
    assert user_repository.verify_player_login("code") is None
    assert db.fetch_one("SELECT COUNT(*) FROM UserTeams", ()) == (0,)
    user_repository.create_access_code(hash_credential("code"), 1)
    assert user_repository.verify_player_login("code") is not None


def test_admin_initialization_leaves_existing_credential_intact(
    credential_db, client, monkeypatch
):
    monkeypatch.setenv("ADMIN_USERNAME", "startup-admin")
    monkeypatch.setenv("ADMIN_DISPLAY_NAME", "Startup Admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "initial")
    assert client.get("/user/initialize").location == "/dashboard"
    original = user_repository.verify_coach_login("startup-admin", "initial")
    assert original.role == Role.ADMIN

    monkeypatch.setenv("ADMIN_PASSWORD", "replacement")
    assert client.get("/user/initialize").location == "/dashboard"
    assert user_repository.verify_coach_login("startup-admin", "initial").id == original.id
    assert user_repository.verify_coach_login("startup-admin", "replacement") is None


def test_player_login_enforces_csrf_roles_and_active_team(credential_db, client):
    user_repository.create_access_code(hash_credential("CaseSensitive"), 1)
    login_path = "/auth/login/access"
    reset_path = "/user/resetPassword"
    assert client.get(reset_path).location == login_path
    page = client.get(login_path)
    csrf = re.search(rb'name="csrf_token"\s+value="([^"]+)"', page.data)[1].decode()
    assert client.post(login_path, data={"password": "CaseSensitive"}).status_code == 400
    invalid = client.post(login_path, data={"password": "casesensitive", "csrf_token": csrf})
    assert b"Access code is not valid" in invalid.data
    valid = client.post(login_path, data={"password": "CaseSensitive", "csrf_token": csrf})
    assert valid.location == "/dashboard"
    assert b"You are not authorized" in client.get(reset_path).data
    assert client.get("/announcements/list").status_code == 200
    client.set_cookie("activeTeamId", "2")
    assert b"You are not authorized to access this team" in client.get("/announcements/list").data


@pytest.mark.parametrize("code", ["present", "missing"])
def test_player_lookup_uses_partial_index(credential_db, code: str):
    user_repository.create_access_code(hash_credential("present"), 1)
    query = f"EXPLAIN QUERY PLAN {user_repository.PLAYER_LOGIN_QUERY}"
    params = (hash_credential(code),)
    with closing(sqlite3.connect(credential_db)) as connection:
        after = connection.execute(query, params).fetchone()[3]
        connection.execute("DROP INDEX users_player_password_hash_unique")
        before = connection.execute(query + "\n", params).fetchone()[3]

    assert "password_hash=?" not in before
    assert "users_player_password_hash_unique (password_hash=?)" in after
