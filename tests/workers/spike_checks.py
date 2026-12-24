import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from urllib.parse import urlencode

import pytest
from flask import Flask

from config.env_config import DEVELOPMENT_SECRET_KEY

PRIVATE_CACHE_CONTROL = "private, no-store"


def request(method: str, path: str, *, cookie: str = "", csrf: str | None = None,
            form: dict[str, str] | None = None, port: int = 8787):
    headers = {"Cookie": cookie}
    if csrf is not None:
        headers["X-CSRFToken"] = csrf
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    connection = HTTPConnection("localhost", port, timeout=20)
    try:
        connection.request(method, path, body=urlencode(form) if form else None, headers=headers)
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode()
    finally:
        connection.close()


def fixture_session_serializer():
    app = Flask(__name__)
    app.secret_key = DEVELOPMENT_SECRET_KEY
    return app.session_interface.get_signing_serializer(app)


def fixture_cookie(role, team, active_team):
    signed = fixture_session_serializer().dumps({"auth_token": f"local-fixture-{role}-{team}"})
    return f"session={signed}; activeTeamId={active_team}"


def test_anonymous_redirects_to_real_login_template():
    status, headers, _ = request("GET", "/_spike/team")
    assert status == 302
    assert headers["Location"] == "/auth/login/access"
    assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
    assert "Set-Cookie" not in headers
    status, headers, body = request("GET", headers["Location"])
    assert status == 200
    assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
    assert 'name="csrf_token"' in body


@pytest.mark.parametrize(
    "role, active_team, message",
    [
        ("player", 1, "You are not authorized to access this page."),
        ("coach", 2, "You are not authorized to access this team."),
    ],
)
def test_authorization_denial(role, active_team, message):
    _, _, body = request("GET", "/_spike/team", cookie=fixture_cookie(role, 1, active_team))
    assert message in body
    assert "Spike Team" not in body


def test_concurrent_ssr_uses_request_local_context_and_team_scoped_bindings():
    def fetch(team):
        status, headers, body = request(
            "GET", "/_spike/team", cookie=fixture_cookie("coach", team, team)
        )
        assert status == 200, body
        assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
        assert f"local-fixture-coach-{team}" in body
        assert f"local-fixture-coach-{3 - team}" not in body
        assert ("Spike Team One" if team == 1 else "Spike Team Two") in body
        assert '<p id="spike-rows-read">1</p>' in body
        assert f'<p id="spike-resource">{"Found" if team == 1 else "Missing"}</p>' in body
        nonce = re.search(r"nonce-([^']+)", headers["Content-Security-Policy"]).group(1)
        assert f'nonce="{nonce}"' in body
        csrf = re.search(r'<meta name="csrf-token" content="([^"]+)">', body).group(1)
        cookie_value = headers["Set-Cookie"].split(";", 1)[0].removeprefix("session=")
        issued_session = fixture_session_serializer().loads(cookie_value)
        assert issued_session["auth_token"] == f"local-fixture-coach-{team}"
        return nonce, csrf

    with ThreadPoolExecutor(max_workers=4) as pool:
        nonces, csrf_tokens = zip(*pool.map(fetch, [1, 2, 1, 2]))
    assert len(set(nonces)) == len(nonces)
    assert len(set(csrf_tokens)) == len(csrf_tokens)


def test_same_api_url_preserves_each_callers_team():
    for team in (1, 2, None, 1, 2, None):
        cookie = fixture_cookie("coach", team, team) if team else ""
        status, headers, body = request("GET", "/games/list/json", cookie=cookie)
        assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
        assert "Set-Cookie" not in headers
        if team is None:
            assert status == 302
            assert headers["Location"] == "/auth/login/access"
        else:
            assert status == 200, body
            games = json.loads(body)
            assert all(game["team_id"] == team for game in games)
            if team == 1:
                assert any(game["id"] == -513 for game in games)
            else:
                assert all(game["id"] != -513 for game in games)


def coach_session(team):
    cookie = fixture_cookie("coach", team, team)
    status, headers, body = request("GET", "/_spike/team", cookie=cookie)
    assert status == 200, body
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)">', body).group(1)
    cookie = headers["Set-Cookie"].split(";", 1)[0] + f"; activeTeamId={team}"
    return cookie, csrf


def test_batch_commit_and_rollback_require_csrf():
    cookie, csrf = coach_session(1)
    status, headers, _ = request("POST", "/_spike/batch", cookie=cookie)
    assert status == 400
    assert re.search(r"'nonce-[^']+'", headers["Content-Security-Policy"])
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "SAMEORIGIN"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    status, _, body = request("POST", "/_spike/batch", cookie=cookie, csrf=csrf)
    assert status == 200, body
    result = json.loads(body)
    assert result["batch_success"] == [True, True]
    assert result["batch_writes"] >= 1
    assert result["remaining"] == 0
    deletion = result["file_delete"]
    assert deletion["rows_written"] >= 1 and "INTEGER PRIMARY KEY" in deletion["plan"][0]
    print(f"File deletion: {deletion}")
    writes = result["file_insert_writes"]
    assert writes["indexed"] > writes["scan"] >= 1
    assert writes["indexed_cleanup"] >= 1
    print(f"File insert rows_written: {writes}")


def test_concurrent_repository_inserts_and_team_scoped_reads():
    # Each request’s event, game, announcement, and resource lists include
    # its own new records and exclude the other team’s new records.
    def exercise(team):
        cookie, csrf = coach_session(team)
        status, _, body = request("POST", "/_spike/repositories", cookie=cookie, csrf=csrf)
        assert status == 200, body
        result = json.loads(body)
        game = result["game"]
        assert game["team_id"] == team
        assert game["event_id"] == result["event"]
        assert game["event_date"] == "2026-12-01 00:00:00"
        assert game["game_data"] == {}
        assert game["final_score"] is None
        assert result["author"] == "Spike Coach"
        for row_type, key in [
            ("events", "event"), ("announcements", "announcement"), ("resources", "resource")
        ]:
            assert result[key] in result["lists"][row_type]
        assert game["id"] in result["lists"]["games"]
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(exercise, [1, 2, 1, 2]))

    for key in ("team", "player", "event", "announcement", "resource"):
        assert len({result[key] for result in results}) == 4
    assert len({result["game"]["id"] for result in results}) == 4
    for result in results:
        for other in results:
            if result["game"]["team_id"] != other["game"]["team_id"]:
                assert other["game"]["id"] not in result["lists"]["games"]
                assert other["event"] not in result["lists"]["events"]
                assert other["announcement"] not in result["lists"]["announcements"]
                assert other["resource"] not in result["lists"]["resources"]


def test_assets_and_non_spike_routes():
    status, headers, body = request("GET", "/static/css/tailwind.css")
    assert status == 200
    assert headers["Content-Type"].startswith("text/css")
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    cache_control = headers.get("Cache-Control", "").lower()
    assert "private" not in cache_control and "no-store" not in cache_control
    assert headers["ETag"]
    assert body
    status, headers, body = request("HEAD", "/static/css/tailwind.css")
    assert (status, body) == (200, "")
    assert headers["X-Content-Type-Options"] == "nosniff"
    status, _, body = request("GET", "/actuator/health")
    assert (status, body) == (200, "OK")
    status, headers, _ = request("GET", "/games/list")
    assert status == 404
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_team_query_plans_and_rows_read():
    indexes = {
        "events": "events_team_date",
        "announcement_count": "announcements_team_date_id",
        "announcement_page": "announcements_team_date_id",
        "games": "games_team",
        "files": "files_team_filename",
    }
    for team_id in (1, 3):
        status, _, body = request(
            "GET", "/_spike/query-plans", cookie=fixture_cookie("coach", team_id, team_id)
        )
        assert status == 200, body
        results = json.loads(body)
        print(f"Team {team_id}: {json.dumps(results, sort_keys=True)}")
        for key, index in indexes.items():
            entries = results[key]
            assert any(index in step for step in entries["indexed"]["plan"])
            assert entries["indexed"]["rows_read"] < entries["scan"]["rows_read"]
            if team_id == 3:
                assert entries["indexed"]["rows_read"] <= 1


def test_game_list_hides_event_date_for_legacy_cross_team_link():
    status, _, body = request("GET", "/games/list/json", cookie=fixture_cookie("coach", 1, 1))
    assert status == 200, body
    games = json.loads(body)
    assert all(game["team_id"] == 1 for game in games)
    legacy_game = next(game for game in games if game["id"] == -513)
    assert legacy_game["event_date"] is None


@pytest.mark.parametrize("name,size", [("Gate PDF.pdf", 32 * 1024**2 - 4096), ("Deck.pptx", 4096)])
def test_private_resource_lifecycle(name, size):
    import hashlib

    cookie, csrf = coach_session(1)
    other, other_csrf = coach_session(2)
    payload = bytes(size)
    expected = hashlib.sha256(payload).digest()

    def call(method, path, session=cookie, token=csrf, body=None, **headers):
        connection = HTTPConnection("localhost", 8787, timeout=240)
        try:
            connection.request(method, path, body, {
                "Cookie": session, "X-CSRFToken": token, **headers,
            })
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def upload(filename, **kwargs):
        part = (f'--gate\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'
                '\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        return call("POST", "/resources/create", body=part + kwargs.pop("data", payload) + b"\r\n--gate--\r\n",
                    **{"Content-Type": "multipart/form-data; boundary=gate"}, **kwargs)

    assert upload("invalid.txt", data=b"x")[0] == 400
    assert upload(name, token="", data=b"x")[0] == 400
    assert upload(name)[0] == 200
    listing = call("GET", "/resources/list/partial")[2].decode()
    rid = re.search(re.escape(name) + r'.*?data-resource-id="(\d+)"', listing, re.S)[1]
    view = f"/resources/view/{rid}"
    delete = f"/resources/delete/{rid}"
    assert call("DELETE", delete, session=other, token=other_csrf)[0] == 403
    assert call("DELETE", delete, token="")[0] == 400
    for _ in range(2):
        status, headers, content = call("GET", view)
        assert status == 200 and hashlib.sha256(content).digest() == expected
        assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
        assert name in headers["Content-Disposition"]
        assert headers["Content-Disposition"].startswith("inline" if name.endswith(".pdf") else "attachment")
        status, headers, denied = call("GET", view, session=other)
        assert status == 403 and denied != payload
        assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
        status, headers, denied = call("GET", view, session="", token="")
        assert status == 302 and denied != payload
        assert headers["Location"] == "/auth/login/access"
        assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
    status, headers, content = call("GET", view, Range="bytes=100-199")
    assert (status, headers["Content-Range"], content) == (206, f"bytes 100-199/{size}", payload[100:200])
    assert headers["Cache-Control"] == PRIVATE_CACHE_CONTROL
    if name.endswith(".pptx"):
        assert upload(name, data=b"x", **{"Content-Length": str(32 * 1024**2 + 1)})[0] == 413
        for role, active_team in [("player", 1), ("coach", 2)]:
            initial = fixture_cookie(role, 1, active_team)
            status, response_headers, page = request("GET", "/auth/login/access", cookie=initial)
            assert status == 200
            token = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)[1]
            session = response_headers["Set-Cookie"].split(";", 1)[0] + f"; activeTeamId={active_team}"
            denied = upload("denied.pdf", data=b"x", session=session, token=token)
            assert b"You are not authorized" in denied[2]
        # A valid CSRF/session pair without an authenticated profile.
        status, response_headers, page = request("GET", "/auth/login/access")
        token = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)[1]
        anon = response_headers["Set-Cookie"].split(";", 1)[0]
        assert upload("denied.pdf", data=b"x", session=anon, token=token)[0] == 302
        assert upload(name, data=b"second object")[0] == 200
        listing = call("GET", "/resources/list/partial")[2].decode()
        ids = re.findall(re.escape(name) + r'.*?data-resource-id="(\d+)"', listing, re.S)
        second, = set(ids) - {rid}
        assert call("GET", f"/resources/view/{second}")[2] == b"second object"
        assert call("DELETE", f"/resources/delete/{second}")[0] == 200
        assert call("GET", view)[2] == payload
    assert call("DELETE", delete)[0] == 200
    assert call("GET", view)[0] == 404


def sign_in(role: str) -> str:
    path = "/auth/login/user" if role == "coach" else "/auth/login/access"
    status, headers, page = request("GET", path)
    assert status == 200
    form = {"password": f"local-{role}"}
    if role == "coach":
        form["username"] = "session-coach"
    csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)[1]
    status, headers, _ = request(
        "POST", path, cookie=headers["Set-Cookie"].split(";")[0], csrf=csrf, form=form
    )
    assert status == 302
    cookies = SimpleCookie()
    for header in headers.get_all("Set-Cookie"):
        cookies.load(header)
    assert cookies["activeTeamId"].value == "1"
    return f"session={cookies['session'].value}; activeTeamId=1"


@pytest.mark.parametrize("role", ["coach", "player"])
def test_shared_sessions(role: str):
    # A second Wrangler process can share the local D1 volume on another port.
    peer = int(os.environ.get("SESSION_PEER_PORT", "8787"))
    first = sign_in(role)
    status, _, body = request("GET", "/_spike/team", cookie=first, port=peer)
    assert status == 200
    if role == "coach":
        assert "session-coach" in body and "Spike Team One" in body
    else:
        assert "not authorized to access this page" in body
    assert request("GET", "/games/list/json", cookie=first, port=peer)[0] == 200
    assert request("GET", "/team/select/1", cookie=first, port=peer)[0] == 302
    assert "Access Denied" in request("GET", "/team/select/2", cookie=first, port=peer)[2]
    second = sign_in(role)
    assert request("GET", "/dashboard/", cookie=first, port=peer)[0] == 200
    assert request("GET", "/auth/logout", cookie=first)[0] == 302
    assert request("GET", "/dashboard/", cookie=first, port=peer)[0] == 302
    assert request("GET", "/dashboard/", cookie=second, port=peer)[0] == 200
    assert request("GET", "/auth/logout", cookie=second, port=peer)[0] == 302
    assert request("GET", "/dashboard/", cookie=second)[0] == 302
