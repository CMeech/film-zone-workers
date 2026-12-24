import json

from flask import current_app

from features.db.db import execute_modifying_query, fetch_one
from features.users.user import User
from libs.auth.credentials import hash_credential
from libs.auth.profile import Profile
from libs.logging.logging import logger

SESSION_SECONDS = 2 * 60 * 60
LOOKUP_BY_TOKEN = """
    SELECT user_id, profile FROM AuthSessions
    WHERE token = ? AND expires_at > unixepoch()
"""
REVOKE = "DELETE FROM AuthSessions WHERE token = ?"
CLEANUP = "DELETE FROM AuthSessions WHERE expires_at <= unixepoch()"


def serialize_profile(profile: Profile) -> str:
    return json.dumps({
        "username": profile.user.username,
        "display_name": profile.user.display_name,
        "role": profile.user.role.value,
        "team_ids": profile.team_ids,
        "active_team_name": profile.active_team_name,
        "active_team_logo": profile.active_team_logo,
    })


def create_session(profile: Profile, credential: str) -> bool:
    if not current_app.config["D1_SESSIONS"]:
        from libs.cache.cache import add_to_cache

        add_to_cache(profile.token, profile, SESSION_SECONDS)
        return True

    # Recheck the login snapshot in the insert so a concurrent account change
    # cannot revoke existing sessions and then leave a stale new one behind.
    inserted = fetch_one("""
        INSERT INTO AuthSessions (token, user_id, profile, expires_at)
        SELECT ?, id, ?, unixepoch() + ? FROM Users
        WHERE id = ? AND password_hash = ? AND role = ?
          AND (SELECT json_group_array(team_id) FROM (
              SELECT team_id FROM UserTeams WHERE user_id = ? ORDER BY team_id DESC
          )) = ?
        RETURNING user_id
    """, (
        profile.token, serialize_profile(profile), SESSION_SECONDS,
        profile.user.id, hash_credential(credential), profile.user.role.value,
        profile.user.id, json.dumps(profile.team_ids, separators=(",", ":")),
    ))
    if not inserted:
        return False
    try:
        execute_modifying_query(CLEANUP, ())
    except Exception:
        logger.error("Expired session cleanup failed")
    return True


def load_session(token: str) -> Profile | None:
    if not current_app.config["D1_SESSIONS"]:
        from libs.cache.cache import get_value

        return get_value(token)

    # The existing D1 binding uses primary reads without a replica session.
    row = fetch_one(LOOKUP_BY_TOKEN, (token,))
    if row is None:
        return None
    user_id, data = row
    fields = json.loads(data)
    user = User(user_id, fields["username"], fields["display_name"], fields["role"])
    return Profile(user, fields["team_ids"], token,
                   fields["active_team_name"], fields["active_team_logo"])


def update_user_session_profile(profile: Profile) -> None:
    if not current_app.config["D1_SESSIONS"]:
        from libs.cache.cache import add_to_cache

        add_to_cache(profile.token, profile, SESSION_SECONDS)
        return

    # Never recreate a revoked session or extend its original deadline.
    execute_modifying_query("""
        UPDATE AuthSessions SET profile = ?
        WHERE token = ? AND expires_at > unixepoch()
    """, (serialize_profile(profile), profile.token))


def revoke_session(token: str) -> None:
    if not current_app.config["D1_SESSIONS"]:
        from libs.cache.cache import remove_from_cache

        remove_from_cache(token)
        return
    execute_modifying_query(REVOKE, (token,))
