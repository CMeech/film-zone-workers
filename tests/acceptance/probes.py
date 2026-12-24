"""Exercise database adapter contracts that have no public route."""

from datetime import date, datetime
from uuid import uuid4

from pyodide.ffi import JsException

from features.db.db import execute_batch, execute_modifying_query, fetch_all, fetch_one
from features.users.role import Role
from libs.auth.pre_authorize import pre_authorize
from libs.auth.require_auth import require_auth
from worker import app


def register_probes() -> None:
    app.post("/_acceptance/adapter")(require_auth(pre_authorize([Role.ADMIN])(adapter)))
    app.post("/_acceptance/session/revocation/<any(credential,role,link,unlink,transfer):change>")(
        require_auth(pre_authorize([Role.ADMIN])(session_revocation))
    )
    app.post("/_acceptance/session/insert")(require_auth(pre_authorize([Role.ADMIN])(session_insert)))


def adapter() -> dict:
    # The isolated test database needs no fixed row IDs or shared mutable fixture.
    table = "adapter_" + uuid4().hex
    execute_modifying_query(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, value TEXT)", ())
    try:
        insert = f"INSERT INTO {table} VALUES (?, ?)"
        first = fetch_one(insert + " RETURNING id, value", (1, date(2026, 12, 1)))
        second = fetch_one(insert + " RETURNING id, value", (2, datetime(2026, 12, 1, 13, 30)))
        execute_batch([(insert, (3, "committed")), (insert, (4, None))])
        try:
            execute_batch([(insert, (5, "must roll back")), (insert, (3, "duplicate"))])
        except JsException as error:
            if "UNIQUE constraint failed" not in str(error):
                raise
            failed = True
        else:
            failed = False
        return {
            "returning": [first, second],
            "rows": fetch_all(f"SELECT id, value FROM {table} ORDER BY id", ()),
            "missing": fetch_one(f"SELECT id FROM {table} WHERE id = ?", (99,)),
            "failed": failed,
        }
    finally:
        execute_modifying_query(f"DROP TABLE {table}", ())


SESSION_CHANGES = {
    "credential": ("UPDATE Users SET password_hash = ? WHERE id = ?", ("changed",)),
    "role": ("UPDATE Users SET role = ? WHERE id = ?", ("admin",)),
    "link": ("INSERT INTO UserTeams (team_id, user_id) VALUES (?, ?)", (102,)),
    "unlink": ("DELETE FROM UserTeams WHERE user_id = ?", ()),
    "transfer": ("UPDATE UserTeams SET team_id = ? WHERE user_id = ?", (102,)),
}


def session_revocation(change: str) -> dict:
    from features.users.user_repository import create_user, get_user_teams

    unique = uuid4().hex
    account = create_user(f"revocation-{unique}", "Revocation Fixture", "original", Role.COACH)
    trigger = "reject_revocation_" + unique
    session_query = "SELECT token FROM AuthSessions WHERE token IN (?, ?, ?) ORDER BY token"
    tokens = (f"{unique}-a", f"{unique}-b", f"{unique}-unrelated")
    try:
        execute_modifying_query("INSERT INTO UserTeams VALUES (?, 101)", (account.id,))
        execute_batch([
            ("INSERT INTO AuthSessions VALUES (?, ?, '{}', unixepoch() + 600)", (token, user_id))
            for token, user_id in zip(tokens, (account.id, account.id, 2))
        ])
        execute_modifying_query(f"""
            CREATE TRIGGER {trigger} BEFORE DELETE ON AuthSessions
            WHEN OLD.user_id = {account.id}
            BEGIN SELECT RAISE(ABORT, 'revocation failed'); END
        """, ())
        statement, params = SESSION_CHANGES[change]
        try:
            execute_modifying_query(statement, (*params, account.id))
        except JsException as error:
            if "revocation failed" not in str(error):
                raise
            failed = True
        else:
            failed = False
        finally:
            execute_modifying_query(f"DROP TRIGGER {trigger}", ())
        after_failure = {
            "account": fetch_one("SELECT password_hash, role FROM Users WHERE id = ?", (account.id,)),
            "teams": get_user_teams(account.id),
            "sessions": [token for token, in fetch_all(session_query, tokens)],
        }
        execute_modifying_query(statement, (*params, account.id))
        return {
            "failed": failed, "after_failure": after_failure,
            "sessions": [token for token, in fetch_all(session_query, tokens)],
            "tokens": tokens,
        }
    finally:
        execute_batch([
            ("DELETE FROM AuthSessions WHERE token IN (?, ?, ?)", tokens),
            ("DELETE FROM UserTeams WHERE user_id = ?", (account.id,)),
            ("DELETE FROM Users WHERE id = ?", (account.id,)),
        ])


def session_insert() -> dict:
    from features.auth.session_repository import create_session, load_session, update_user_session_profile
    from features.users.user_repository import create_user
    from libs.auth.credentials import hash_credential
    from libs.auth.profile import Profile

    credential = "session-probe-password"
    token = uuid4().hex
    user = create_user(f"session-{token}", "Session Fixture", hash_credential(credential), Role.COACH)
    profile = Profile(user, [], token, None, None)
    try:
        execute_modifying_query("INSERT INTO UserTeams VALUES (?, 101)", (user.id,))
        stale_teams = create_session(profile, credential)
        profile.team_ids = [101]
        stale_credential = create_session(profile, "old-password")
        created = create_session(profile, credential)
        loaded = load_session(token)
        execute_modifying_query("UPDATE AuthSessions SET expires_at = unixepoch() WHERE token = ?", (token,))
        expired = load_session(token) is None
        update_user_session_profile(profile)
        return {
            "stale_teams": stale_teams, "stale_credential": stale_credential, "created": created,
            "teams": loaded.team_ids if loaded else None,
            "expired": expired, "still_expired": load_session(token) is None,
        }
    finally:
        execute_batch([
            ("DELETE FROM AuthSessions WHERE token = ?", (token,)),
            ("DELETE FROM UserTeams WHERE user_id = ?", (user.id,)),
            ("DELETE FROM Users WHERE id = ?", (user.id,)),
        ])
