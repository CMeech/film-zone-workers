from unittest.mock import Mock

import pytest
from flask import Flask

from features.auth import session_repository as sessions
from features.users.user import User
from libs.auth.profile import Profile
from libs.auth.require_auth import require_auth
from libs.init.init_app import create_app


@pytest.fixture
def app() -> Flask:
    return create_app(initialize_sqlite=False, initialize_limiter=False, d1_sessions=True)


def authenticated_client(app: Flask):
    client = app.test_client()
    with client.session_transaction() as cookie:
        cookie["auth_token"] = "private-token"
        cookie.permanent = True
    client.set_cookie("activeTeamId", "1")
    return client


def test_lookup_failure_preserves_cookie_and_fails_closed(
    app: Flask, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
):
    client = authenticated_client(app)
    lookup = Mock(side_effect=RuntimeError("private-token"))
    monkeypatch.setattr(sessions, "fetch_one", lookup)
    response = client.get("/dashboard/")
    assert response.status_code == 503
    assert b"Please try again" in response.data
    assert b"Welcome to the Dashboard" not in response.data
    assert "private-token" not in caplog.text
    with client.session_transaction() as cookie:
        assert cookie["auth_token"] == "private-token"


def test_logout_failure_clears_browser_session(
    app: Flask, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
):
    client = authenticated_client(app)
    failure = Mock(side_effect=RuntimeError("private-token"))
    monkeypatch.setattr(sessions, "execute_modifying_query", failure)
    response = client.get("/auth/logout")
    assert response.status_code == 302 and response.location == "/"
    assert client.get_cookie("activeTeamId") is None
    assert client.get_cookie("session") is None
    assert "Session revocation failed" in caplog.text
    assert "private-token" not in caplog.text


def test_cleanup_failure_keeps_session_and_reuses_one_lookup(
    app: Flask, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
):
    profile = Profile(User(1, "coach", "Coach", "coach"), [1], "private-token", None, None)
    lookup = Mock(return_value=(1,))
    monkeypatch.setattr(sessions, "fetch_one", lookup)
    failure = Mock(side_effect=RuntimeError("private-token"))
    monkeypatch.setattr(sessions, "execute_modifying_query", failure)
    with app.app_context():
        assert sessions.create_session(profile, "private-password")
    failure.assert_called_once_with(sessions.CLEANUP, ())
    assert "Expired session cleanup failed" in caplog.text
    assert "private-token" not in caplog.text
    assert "private-password" not in caplog.text

    @app.get("/nested")
    @require_auth
    @require_auth
    def nested():
        return "ok"

    lookup.reset_mock()
    lookup.return_value = (1, sessions.serialize_profile(profile))
    assert authenticated_client(app).get("/nested").data == b"ok"
    lookup.assert_called_once_with(sessions.LOOKUP_BY_TOKEN, ("private-token",))
