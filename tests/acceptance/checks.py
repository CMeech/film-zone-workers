"""Run HTTP integration checks against the Wrangler Worker and its D1/R2 bindings."""

from http.client import HTTPMessage
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

import pytest

ORIGIN = os.environ["FILMZONE_TEST_ORIGIN"]
COACH = ("browser-coach", "coach-pass")
AWAY_COACH = ("away-coach", "away-coach-pass")
ADMIN = ("browser-admin", "admin-pass")
PLAYER = (None, "player-access")
ROLE_DENIAL = b"You are not authorized to access this page."


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}
        self.opener = build_opener(NoRedirect())
        self.csrf = ""

    def request(
        self, path: str, *, method: str = "GET", form: dict | None = None,
        data: dict | None = None, headers: dict | None = None,
    ) -> tuple[int, HTTPMessage, bytes]:
        request = Request(ORIGIN + path, method=method, headers=headers or {})
        # Chromium accepts Flask's Domain=localhost cookie. urllib's cookie jar
        # treats that domain differently, so replay cookies on this test origin.
        if self.cookies and not request.has_header("Cookie"):
            request.add_header("Cookie", cookie_header(self))
        if self.csrf and method != "GET":
            request.add_header("X-CSRFToken", self.csrf)
        if form is not None:
            request.data = urlencode(form).encode()
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
        if data is not None:
            request.data = json.dumps(data).encode()
            request.add_header("Content-Type", "application/json")
        try:
            response = self.opener.open(request, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            for header in response.headers.get_all("Set-Cookie", []):
                for name, cookie in SimpleCookie(header).items():
                    if cookie.value:
                        self.cookies[name] = cookie.value
                    else:
                        self.cookies.pop(name, None)
            token = re.search(rb'<meta name="csrf-token" content="([^"]+)"', body) or re.search(
                rb'name="csrf_token"\s+value="([^"]+)"', body
            )
            if token:
                self.csrf = token[1].decode()
            return response.code, response.headers, body

    def login(self, account: tuple[str | None, str]) -> tuple[int, HTTPMessage, bytes]:
        username, password = account
        path = "/auth/login/user" if username else "/auth/login/access"
        self.request(path)
        form = {"password": password}
        if username:
            form["username"] = username
        return self.request(path, method="POST", form=form)


def signed_in(account: tuple[str | None, str]) -> Client:
    client = Client()
    status, headers, body = client.login(account)
    assert status == 302, body
    assert headers["Location"] == "/dashboard"
    return client


def payload(client: Client, path: str) -> dict:
    status, _, body = client.request(path)
    assert status == 200, body
    return json.loads(body)


@pytest.fixture(scope="module")
def coach() -> Client:
    return signed_in(COACH)


@pytest.fixture(scope="module")
def admin() -> Client:
    return signed_in(ADMIN)


@pytest.fixture(scope="module")
def player() -> Client:
    client = signed_in(PLAYER)
    assert client.request("/team/select/101")[0] == 302
    return client


@pytest.fixture(scope="module")
def away_coach() -> Client:
    return signed_in(AWAY_COACH)


@pytest.fixture(scope="module")
def anonymous() -> Client:
    client = Client()
    assert client.request("/auth/login/access")[0] == 200
    return client


def test_health_and_d1_adapter(admin: Client) -> None:
    status, _, body = Client().request("/actuator/health")
    assert (status, body) == (200, b"OK")
    status, _, body = admin.request("/_acceptance/adapter", method="POST", data={})
    assert status == 200, body
    first = [1, "2026-12-01"]
    second = [2, "2026-12-01 13:30:00"]
    assert json.loads(body) == {
        "returning": [first, second], "rows": [first, second, [3, "committed"], [4, None]],
        "missing": None, "failed": True,
    }


def test_auth_roles_csrf_and_active_team() -> None:
    client = Client()
    path = "/auth/login/access"
    assert client.request("/user/resetPassword")[0] == 302
    assert client.request(path, method="POST", form={"password": PLAYER[1]})[0] == 400
    assert b"Access code is not valid" in client.login((None, "Player-Access"))[2]
    assert client.login(PLAYER)[0] == 302
    assert ROLE_DENIAL in client.request("/user/resetPassword")[2]
    assert client.request("/announcements/list")[0] == 200
    coach = signed_in(COACH)
    assert b"Invalid team ID format" in coach.request(
        "/announcements/list", headers={"Cookie": cookie_header(coach, "invalid")}
    )[2]
    assert b"You are not authorized to access this team" in coach.request(
        "/announcements/list", headers={"Cookie": cookie_header(coach, "102")}
    )[2]
    _, headers, body = coach.request("/team/select/102")
    assert b"Access Denied" in body
    assert not any(value.startswith("activeTeamId=") for value in headers.get_all("Set-Cookie", []))


def cookie_header(client: Client, team: str | None = None) -> str:
    values = client.cookies.copy()
    if team is not None:
        values["activeTeamId"] = team
    return "; ".join(f"{name}={value}" for name, value in values.items())


def test_logout_revokes_replayed_cookie() -> None:
    client = signed_in(COACH)
    cookies = cookie_header(client)
    status, headers, _ = client.request("/auth/logout")
    assert status == 302 and headers["Location"] == "/"
    assert headers["Cache-Control"] == "private, no-store"
    assert any(
        value.startswith("activeTeamId=;") and "Expires=Thu, 01 Jan 1970" in value
        for value in headers.get_all("Set-Cookie", [])
    )
    assert client.request("/auth/logout")[0] == 302
    assert client.request("/dashboard/", headers={"Cookie": cookies})[0] == 302


def test_game_stats_are_scoped(anonymous: Client, player: Client, away_coach: Client) -> None:
    assert anonymous.request("/games/501")[0] == 302
    status, _, body = away_coach.request("/games/501")
    assert status == 401 and json.loads(body) == {"error": "Unauthorized"}
    assert payload(player, "/games/501")["opponent_name"] == "Tigers"


@pytest.mark.parametrize("action", ["update", "update/game_data", "delete"])
@pytest.mark.parametrize("access", ["anonymous", "player", "away_coach", "valid"])
def test_game_mutations(
    action: str, access: str, coach: Client, request: pytest.FixtureRequest,
) -> None:
    # Reload the real D1 record after each denial. Authorized mutations use their own game.
    opponent = "Adapter " + uuid4().hex
    status, _, body = coach.request("/games/create", method="POST", data={"opponent_name": opponent})
    assert status == 201, body
    game_id = json.loads(body)["id"]
    path = f"/games/{game_id}"
    before = payload(coach, path)
    client = coach if access == "valid" else request.getfixturevalue(access)
    try:
        status, _, body = client.request(f"/games/{action}/{game_id}", method="POST", data={
            "game_data": {"sets": []}, "video_url": "", "final_score": "3-1",
        })
        if access == "valid":
            assert status == 200 and json.loads(body) == {"success": True}
            if action == "delete":
                assert coach.request(path)[0] == 404
            elif action == "update":
                assert payload(coach, path)["final_score"] == "3-1"
            else:
                assert payload(coach, path)["game_data"] == {"sets": []}
        else:
            if access == "anonymous":
                assert status == 302
            elif access == "away_coach":
                assert status == 401 and json.loads(body) == {"error": "Unauthorized"}
            else:
                assert ROLE_DENIAL in body
            assert opponent.encode() not in body
            assert payload(coach, path) == before
    finally:
        if coach.request(path)[0] != 404:
            assert coach.request(f"/games/delete/{game_id}", method="DELETE")[0] == 200


def test_invalid_game_stats_do_not_write(coach: Client) -> None:
    before = payload(coach, "/games/501")
    bad_stats = {"sets": [{"team": {"player_stats": {"3": {"aces": -1}}}}]}
    assert coach.request("/games/update/game_data/501", method="POST", data={"game_data": bad_stats})[0] == 400
    assert payload(coach, "/games/501") == before


def test_resource_access_and_denied_delete(
    anonymous: Client, player: Client, coach: Client, away_coach: Client,
) -> None:
    path = "/resources/view/601"
    expected = (Path(__file__).parents[1] / "browser/fixtures/team-guide.pdf").read_bytes()
    assert anonymous.request(path)[0] == 302
    status, _, body = away_coach.request(path)
    assert status == 403 and expected not in body and b"team-guide.pdf" not in body
    status, headers, body = player.request(path)
    assert status == 200 and body == expected
    assert headers.get_content_type() == "application/pdf"
    assert "attachment" not in headers.get("Content-Disposition", "")
    for client, code, message in (
        (anonymous, 302, None), (player, 200, ROLE_DENIAL), (away_coach, 403, b"Unauthorized"),
    ):
        status, _, body = client.request("/resources/delete/601", method="DELETE")
        assert status == code and expected not in body and b"team-guide.pdf" not in body
        if message:
            assert message in body
        assert coach.request(path)[2] == expected
    assert coach.request("/resources/view/602")[0] == 404  # missing R2 object
    assert coach.request("/resources/view/999")[0] == 404  # missing metadata


def test_presentation_is_served_as_an_attachment(player: Client) -> None:
    status, headers, body = player.request("/resources/view/603")
    assert (status, body) == (200, b"pptx test")
    assert headers.get_content_type() == (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    assert headers["Content-Disposition"].startswith("attachment;")


def test_admin_access_and_denied_password_reset(
    admin: Client, anonymous: Client, player: Client, coach: Client,
) -> None:
    path = "/user/list"
    assert anonymous.request(path)[0] == 302
    for client in (player, coach):
        denied = client.request(path)[2]
        assert ROLE_DENIAL in denied and b"Away Coach" not in denied
    assert b"Away Coach" in admin.request(path)[2]
    assert b"Failed to reset password" in coach.request(
        "/user/resetPassword", method="POST", form={"id": "4", "password": "denied-password"}
    )[2]
    signed_in(AWAY_COACH)
    assert b"User crendentials are not valid" in Client().login(("away-coach", "denied-password"))[2]


@pytest.mark.parametrize("change", ["credential", "role", "link", "unlink", "transfer"])
def test_account_change_and_session_revocation_are_atomic(admin: Client, change: str) -> None:
    status, _, body = admin.request(f"/_acceptance/session/revocation/{change}", method="POST")
    assert status == 200, body
    result = json.loads(body)
    assert result["failed"]
    assert result["after_failure"] == {
        "account": ["original", "coach"], "teams": [[101]], "sessions": result["tokens"],
    }
    assert result["sessions"] == [result["tokens"][-1]]


def test_session_start_rechecks_snapshot_and_keeps_expired_session_expired(admin: Client) -> None:
    status, _, body = admin.request("/_acceptance/session/insert", method="POST")
    assert status == 200, body
    assert json.loads(body) == {
        "stale_teams": False, "stale_credential": False, "created": True, "teams": [101],
        "expired": True, "still_expired": True,
    }


def test_player_registration_uses_exact_codes_and_rolls_back_invalid_team(admin: Client) -> None:
    route = "/user/register/player"
    code = f"Case-{uuid4().hex}"
    form = {"password": code, "teamId": "404"}
    assert b"Failed to register player" in admin.request(route, method="POST", form=form)[2]
    assert b"Access code is not valid" in Client().login((None, code))[2]

    for password, team_id in ((code, "101"), (code.lower(), "102")):
        form = {"password": password, "teamId": team_id}
        assert b"Player access code registered successfully" in admin.request(route, method="POST", form=form)[2]
        client = signed_in((None, password))
        assert f"activeTeamId={team_id}" in cookie_header(client)

    form = {"password": code, "teamId": "102"}
    assert b"Failed to register player" in admin.request(route, method="POST", form=form)[2]
    assert b"Access Denied" in signed_in((None, code)).request("/team/select/102")[2]


def test_named_registration_and_password_reset(
    admin: Client, anonymous: Client, player: Client, coach: Client,
) -> None:
    username = f"registered-{uuid4().hex}"
    credentials = (username, "shared")
    form = {
        "username": username, "password": credentials[1], "displayName": "Registered Coach",
    }
    assert anonymous.request("/user/register", method="POST", form=form)[0] == 302
    for client in (player, coach):
        assert ROLE_DENIAL in client.request("/user/register", method="POST", form=form)[2]
    assert username.encode() not in admin.request("/user/list")[2]
    _, _, body = admin.request("/user/register", method="POST", form=form)
    assert b"registered successfully" in body
    assert b"Access code is not valid" in Client().login((None, credentials[1]))[2]
    assert b"User crendentials are not valid" in Client().login((username, "incorrect"))[2]
    registered = signed_in(credentials)
    assert b"Failed to initialize admin" not in admin.request("/user/initialize")[2]
    signed_in(ADMIN)

    # Coach self-service resolves the user from the current session and revokes that session.
    status, _, body = registered.request("/user/resetPassword", method="POST", form={"password": "updated"})
    assert status == 200 and b"Password reset successfully" in body
    assert registered.request("/dashboard/")[0] == 302
    assert b"User crendentials are not valid" in Client().login(credentials)[2]
    signed_in((username, "updated"))


def test_set_explorer_needs_sign_in_but_no_active_team(anonymous: Client, player: Client) -> None:
    assert anonymous.request("/set-explorer/")[0] == 302
    without_team = "; ".join(
        f"{name}={value}" for name, value in player.cookies.items() if name != "activeTeamId"
    )
    status, _, body = player.request("/set-explorer/", headers={"Cookie": without_team})
    assert status == 200
    assert b'id="set-explorer-scene"' in body
    assert b"js/components/set-explorer/set-explorer.js" in body
