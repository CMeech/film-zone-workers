from typing import List

from features.teams.team import Team
from features.users.role import Role
from features.users.user import User
from libs.auth.profile import Profile
from features.auth.session_repository import create_session
from libs.context.user_context import get_user_profile
from libs.auth.tokens import generate_access_token
from features.users.user_repository import verify_coach_login, verify_player_login
from libs.logging.logging import logger
from features.teams.team_repository import get_teams_by_user_id

ACCESS_TOKEN = "access_token"

def authenticate_player_login(access_code: str) -> Profile | None:
    user = verify_player_login(access_code)
    if user is None:
        return None
    user.username = ACCESS_TOKEN
    return start_session(user, access_code)

def authenticate_coach_login(username: str, password: str) -> Profile | None:
    user = verify_coach_login(username, password)
    if user is None:
        return None
    return start_session(user, password)


def is_authorized(roles: list[Role]) -> bool:
    user_profile = get_user_profile()
    if user_profile is not None:
        logger.debug(f"Checking authorization for user {user_profile.user.username}. Roles {[role.name for role in roles]}")
    else:
        logger.debug("User is not authenticated")
    return user_profile is not None and user_profile.user.role in roles

def get_teams_for_user(user_id: int) -> List[Team]:
    teams = get_teams_by_user_id(user_id)
    if teams is not None and len(teams) > 0:
        return teams
    else:
        return []

def get_team_ids_for_user(teams: List[Team]) -> List[int]:
    return [ team.id for team in teams ]


def start_session(user: User, credential: str) -> Profile | None:
    teams = get_teams_for_user(user.id)
    profile = Profile(
        user, get_team_ids_for_user(teams), generate_access_token(),
        teams[0].name if teams else None,
        teams[0].logo_path if teams else None,
    )
    return profile if create_session(profile, credential) else None
