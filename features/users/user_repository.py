from features.db.db import execute_modifying_query, fetch_all, fetch_one
from features.users.player import Player
from features.users.role import Role
from features.users.user import User
from libs.auth.credentials import hash_credential, verify_credential

def get_all_users() -> list[User]:
    query = """
        SELECT u.id, u.username, u.display_name, u.role FROM users u
    """
    result = fetch_all(query, ())
    users = [User(*user) for user in result]
    return users

def get_all_players() -> list[User]:
    query = """
        SELECT u.id, u.username, u.role FROM users u
        WHERE u.role = ?
    """
    params = (Role.PLAYER.value,)
    result = fetch_all(query, ())
    users = [User(*user) for user in result]
    return users

def verify_coach_login(username: str, password: str) -> User | None:
    result = fetch_one(
        """
        SELECT u.id, u.username, u.display_name, u.role, u.password_hash
        FROM users u
        WHERE u.username = ?
        LIMIT 1
        """,
        (username,),
    )
    return _verify_user(result, password) if result else None


def _verify_user(row, secret: str) -> User | None:
    matches, needs_upgrade = verify_credential(row[4], secret)
    if not matches:
        return None
    if needs_upgrade:
        execute_modifying_query(
            "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
            (hash_credential(secret), row[0], row[4]),
        )
    return User(*row[:4])

def create_access_code(access_code_hash: str, role: Role) -> Player:
    query = """
        INSERT INTO users (password_hash, role)
        VALUES (?, ?)
        RETURNING id
    """
    params = (access_code_hash, role.value)
    result = fetch_one(query, params)
    return Player(*result)

def verify_player_login(access_code: str) -> User | None:
    results = fetch_all(
        """
        SELECT u.id, u.username, u.display_name, u.role, u.password_hash
        FROM users u
        WHERE u.username IS NULL
        ORDER BY u.id
        """,
        (),
    )
    for result in results:
        user = _verify_user(result, access_code)
        if user is not None:
            return user
    return None

def create_user(username: str, display_name: str, password_hash: str, role: Role) -> User:
    query = """
        INSERT INTO users (username, display_name, password_hash, role)
        VALUES (?, ?, ?, ?)
        RETURNING id, username, display_name, role
    """
    params = (username, display_name, password_hash, role.value)
    result = fetch_one(query, params)
    return User(*result)

def admin_exists() -> bool:
    query = """
        SELECT u.id, u.username, u.display_name, u.role FROM users u
        WHERE u.role = ?
        LIMIT 1"""
    params = (Role.ADMIN.value,)
    result = fetch_one(query, params)
    return result is not None

def get_user_teams(user_id: int) -> list[int]:
    query = """
        SELECT t.id
        FROM Teams t
             JOIN UserTeams ut on t.id = ut.team_id
        WHERE ut.user_id = ?
    """
    params = (user_id,)
    result = fetch_all(query, params)
    return result if result is not None else []

def reset_password(user_id: int, access_code_hash: str):
    query = """
            UPDATE Users
            SET password_hash = ?
            WHERE id = ?
    """
    params = (access_code_hash, user_id)
    execute_modifying_query(query, params)
