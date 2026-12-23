from features.db.db import execute_batch, execute_modifying_query, fetch_all, fetch_one
from features.users.role import Role
from features.users.user import User
from libs.auth.credentials import hash_credential, verify_credential

# this predicate matches to the partial index.
PLAYER_ACCOUNT_PREDICATE = "username IS NULL AND role = 'player'"
PLAYER_LOGIN_QUERY = f"""
    SELECT id, username, display_name, role
    FROM Users
    WHERE {PLAYER_ACCOUNT_PREDICATE} AND password_hash = ?
"""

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
    return User(*result[:4]) if result and verify_credential(result[4], password) else None

def create_access_code(access_code_hash: str, team_id: int) -> None:
    # A missing team yields NULL and rolls back the batch since UserTeams requires non-null values
    execute_batch([
        ("INSERT INTO Users (password_hash, role) VALUES (?, ?)",
         (access_code_hash, Role.PLAYER.value)),
        (f"""
            INSERT INTO UserTeams (user_id, team_id)
            SELECT id, (SELECT id FROM Teams WHERE id = ?)
            FROM Users
            WHERE {PLAYER_ACCOUNT_PREDICATE} AND password_hash = ?
         """, (team_id, access_code_hash)),
    ])

def verify_player_login(access_code: str) -> User | None:
    result = fetch_one(PLAYER_LOGIN_QUERY, (hash_credential(access_code),))
    return User(*result) if result else None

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

def reset_password(user_id: int, access_code_hash: str) -> None:
    query = """
            UPDATE Users
            SET password_hash = ?
            WHERE id = ?
    """
    params = (access_code_hash, user_id)
    execute_modifying_query(query, params)
