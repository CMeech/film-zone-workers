import asyncio
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from flask import Flask

from config.env_config import EnvConfig
from features.users import user_view
from features.users.role import Role
from libs.auth.credentials import verify_credential
from libs.init import init_app

WORKER_FILE = Path(__file__).resolve().parents[2] / "src" / "worker.py"
SIGN_IN_PATHS = ("/auth/login/access", "/auth/login/user")


@pytest.fixture
def worker_runtime(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    # The module can be loaded without runtime bindings during upload.
    runtime = SimpleNamespace(
        fetch=AsyncMock(return_value=object()),
        limit=AsyncMock(return_value=SimpleNamespace(success=True)),
        general_limit=AsyncMock(return_value=SimpleNamespace(success=True)),
        assets=AsyncMock(return_value=object()),
        create_app=Mock(),
    )
    monkeypatch.setattr(init_app, "create_app", runtime.create_app)
    monkeypatch.setitem(sys.modules, "js", SimpleNamespace(Object=SimpleNamespace(new=dict)))
    monkeypatch.setitem(
        sys.modules,
        "workers",
        SimpleNamespace(
            Request=object,
            Response=lambda body, **kwargs: SimpleNamespace(body=body, **kwargs),
            WorkerEntrypoint=object,
            env=SimpleNamespace(),
            wsgi=SimpleNamespace(fetch=runtime.fetch),
        ),
    )
    return runtime


def test_worker_imports_without_bindings(worker_runtime: SimpleNamespace) -> None:
    assert "Default" in run_path(str(WORKER_FILE))
    worker_runtime.create_app.assert_not_called()


def test_worker_requires_runtime_d1_binding(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace,
) -> None:
    del worker.env.DB
    with pytest.raises(RuntimeError, match="Missing FilmZone D1 database binding: DB"):
        asyncio.run(worker.fetch(worker_request("/actuator/health", "192.0.2.58", method="GET")))
    worker_runtime.create_app.assert_not_called()
    worker_runtime.fetch.assert_not_awaited()


def test_worker_reuses_app_and_checks_d1_without_queries(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace,
) -> None:
    request = worker_request("/actuator/health", "192.0.2.58", method="GET")
    for _ in range(2):
        assert asyncio.run(worker.fetch(request)) is worker_runtime.fetch.return_value
    worker_runtime.create_app.assert_called_once()
    assert worker.env.DB.mock_calls == []


def test_admin_bootstrap_uses_worker_bindings(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in {
        "FILMZONE_ENV": "production",
        "FLASK_SECRET_KEY": "bootstrap-test-session-key",
        "HMAC_SECRET_KEY": "bootstrap-test-credential-key",
        "ADMIN_USERNAME": "bootstrap-admin",
        "ADMIN_PASSWORD": "bootstrap-test-password",
        "ADMIN_DISPLAY_NAME": "Bootstrap Admin",
    }.items():
        monkeypatch.delenv(name, raising=False)
        setattr(worker.env, name, value)

    create_user = Mock()
    monkeypatch.setattr(user_view.user_repository, "admin_exists", lambda: False)
    monkeypatch.setattr(user_view.user_repository, "create_user", create_user)

    def create_test_app(*, config: EnvConfig) -> Flask:
        app = Flask(__name__)
        init_app.set_app_properties(app, config)
        app.register_blueprint(user_view.user_bp, url_prefix="/user")
        return app

    worker_runtime.create_app.side_effect = create_test_app
    request = worker_request("/user/initialize", "192.0.2.58", method="GET")
    asyncio.run(worker.fetch(request))
    app, _, bindings = worker_runtime.fetch.call_args.args
    assert bindings is worker.env
    assert app.config["SESSION_COOKIE_SECURE"] is True
    response = app.test_client().get("/user/initialize")

    assert response.status_code == 302
    assert response.location == "/dashboard"
    create_user.assert_called_once()
    username, display_name, password_hash, role = create_user.call_args.args
    assert (username, display_name, role) == ("bootstrap-admin", "Bootstrap Admin", Role.ADMIN)
    with app.app_context():
        assert verify_credential(password_hash, "bootstrap-test-password")


@pytest.fixture
def worker(worker_runtime: SimpleNamespace) -> SimpleNamespace:
    instance = run_path(str(WORKER_FILE))["Default"]()
    instance.env = SimpleNamespace(
        DB=Mock(),
        SIGN_IN_RATE_LIMITER=SimpleNamespace(limit=worker_runtime.limit),
        GENERAL_RATE_LIMITER=SimpleNamespace(limit=worker_runtime.general_limit),
        ASSETS=SimpleNamespace(fetch=worker_runtime.assets),
    )
    return instance


@pytest.mark.parametrize(
    "path",
    (*SIGN_IN_PATHS, "/auth/login/%75ser", "/auth/login/%61ccess", "/%2Fauth/login/user"),
)
@pytest.mark.parametrize("allowed", [True, False])
def test_sign_in_uses_trusted_ip_before_flask(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace, path: str, allowed: bool,
) -> None:
    worker_runtime.limit.return_value = SimpleNamespace(success=allowed)

    async def dispatch(*args: object) -> object:
        worker_runtime.limit.assert_awaited_once_with({"key": "2001:db8::58"})
        return worker_runtime.fetch.return_value

    worker_runtime.fetch.side_effect = dispatch
    response = asyncio.run(worker.fetch(worker_request(path, "2001:0db8::58")))

    worker_runtime.general_limit.assert_not_awaited()
    worker_runtime.limit.assert_awaited_once_with({"key": "2001:db8::58"})
    if allowed:
        assert response is worker_runtime.fetch.return_value
    else:
        assert response.status == 429
        assert response.headers["Cache-Control"] == "no-store"
        worker_runtime.fetch.assert_not_awaited()


@pytest.mark.parametrize("client_ip", [None, "not-an-ip", "192.0.2.58"])
def test_sign_in_fails_closed_without_trusted_decision(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace, client_ip: str | None,
) -> None:
    worker_runtime.limit.side_effect = RuntimeError("binding unavailable")
    response = asyncio.run(worker.fetch(worker_request(SIGN_IN_PATHS[0], client_ip)))

    assert response.status == 503
    worker_runtime.fetch.assert_not_awaited()
    if client_ip != "192.0.2.58":
        worker_runtime.limit.assert_not_awaited()


@pytest.mark.parametrize("path,method", [
    ("/dashboard?x=1", "GET"), ("/games/save", "POST"), ("/auth/logout", "GET"),
    ("/auth/login/user", "GET"), ("/auth/login/access", "GET"),
    ("/static/js/app.js", "GET"),
])
@pytest.mark.parametrize("allowed", [True, False])
def test_general_limit_before_dispatch(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace, path: str, method: str, allowed: bool,
) -> None:
    worker_runtime.general_limit.return_value = SimpleNamespace(success=allowed)
    request = worker_request(path, "2001:0db8::71", method=method)
    response = asyncio.run(worker.fetch(request))

    worker_runtime.general_limit.assert_awaited_once_with({"key": "2001:db8::71"})
    worker_runtime.limit.assert_not_awaited()
    if allowed:
        target = worker_runtime.assets if path.startswith("/static/") else worker_runtime.fetch
        assert response is target.return_value
    else:
        assert response.status == 429
        assert response.headers["Retry-After"] == "10"
        assert response.headers["Cache-Control"] == "no-store"
        worker_runtime.fetch.assert_not_awaited()
        worker_runtime.assets.assert_not_awaited()


@pytest.mark.parametrize("client_ip", [None, "not-an-ip", "192.0.2.71"])
def test_general_limit_fails_closed(
    worker: SimpleNamespace, worker_runtime: SimpleNamespace, client_ip: str | None,
) -> None:
    worker_runtime.general_limit.side_effect = RuntimeError("binding unavailable")
    response = asyncio.run(worker.fetch(worker_request("/dashboard", client_ip)))
    assert response.status == 503
    worker_runtime.fetch.assert_not_awaited()
    if client_ip != "192.0.2.71":
        worker_runtime.general_limit.assert_not_awaited()


def worker_request(path: str, client_ip: str | None, *, method: str = "POST") -> SimpleNamespace:
    return SimpleNamespace(
        method=method, url=f"http://localhost:8787{path}",
        headers={"CF-Connecting-IP": client_ip, "X-Forwarded-For": "192.0.2.20"},
    )
