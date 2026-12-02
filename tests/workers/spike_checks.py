import json
import re
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

import pytest
from flask import Flask

from config.env_config import DEVELOPMENT_SECRET_KEY


def request(method, path, *, cookie="", csrf=None):
    headers = {"Cookie": cookie}
    if csrf is not None:
        headers["X-CSRFToken"] = csrf
    connection = HTTPConnection("localhost", 8787, timeout=20)
    try:
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode()
    finally:
        connection.close()


def fixture_cookie(role, team, active_team):
    app = Flask(__name__)
    app.secret_key = DEVELOPMENT_SECRET_KEY
    serializer = app.session_interface.get_signing_serializer(app)
    signed = serializer.dumps({"auth_token": f"local-fixture-{role}-{team}"})
    return f"session={signed}; activeTeamId={active_team}"


def test_anonymous_redirects_to_real_login_template():
    status, headers, _ = request("GET", "/_spike/team")
    assert status == 302
    assert headers["Location"] == "/auth/login/access"
    status, _, body = request("GET", headers["Location"])
    assert status == 200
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
        assert f"local-fixture-coach-{team}" in body
        assert f"local-fixture-coach-{3 - team}" not in body
        assert ("Spike Team One" if team == 1 else "Spike Team Two") in body
        assert '<p id="spike-rows-read">1</p>' in body
        assert f'<p id="spike-resource">{"Found" if team == 1 else "Missing"}</p>' in body
        nonce = re.search(r"nonce-([^']+)", headers["Content-Security-Policy"]).group(1)
        assert f'nonce="{nonce}"' in body
        return nonce

    with ThreadPoolExecutor(max_workers=4) as pool:
        nonces = list(pool.map(fetch, [1, 2, 1, 2]))
    assert len(set(nonces)) == len(nonces)


def test_batch_commit_and_rollback_require_csrf():
    cookie = fixture_cookie("coach", 1, 1)
    status, _, _ = request("POST", "/_spike/batch", cookie=cookie)
    assert status == 400

    status, headers, body = request("GET", "/_spike/team", cookie=cookie)
    assert status == 200, body
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)">', body).group(1)
    cookie = headers["Set-Cookie"].split(";", 1)[0] + "; activeTeamId=1"
    status, _, body = request("POST", "/_spike/batch", cookie=cookie, csrf=csrf)
    assert status == 200, body
    result = json.loads(body)
    assert result["batch_success"] == [True, True]
    assert result["batch_writes"] >= 1
    assert result["remaining"] == 0


def test_assets_and_non_spike_routes():
    status, headers, body = request("GET", "/static/css/tailwind.css")
    assert status == 200
    assert headers["Content-Type"].startswith("text/css")
    assert body
    status, _, body = request("HEAD", "/static/css/tailwind.css")
    assert (status, body) == (200, "")
    status, _, body = request("GET", "/actuator/health")
    assert (status, body) == (200, "OK")
    assert request("GET", "/games/list")[0] == 404
