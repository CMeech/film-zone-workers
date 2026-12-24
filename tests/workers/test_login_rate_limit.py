import asyncio
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def worker_dispatch(monkeypatch):
    # Stub only the Worker-specific APIs so these tests can run in CPython.
    fetch = AsyncMock(return_value=object())
    limit = AsyncMock(return_value=SimpleNamespace(success=True))
    monkeypatch.setitem(sys.modules, "js", SimpleNamespace(Object=SimpleNamespace(new=dict)))
    monkeypatch.setitem(
        sys.modules, "pyodide.ffi", SimpleNamespace(JsException=RuntimeError, run_sync=asyncio.run)
    )
    monkeypatch.setitem(
        sys.modules,
        "workers",
        SimpleNamespace(
            Request=object,
            Response=lambda body, **kwargs: SimpleNamespace(body=body, **kwargs),
            WorkerEntrypoint=object,
            env=SimpleNamespace(),
            wsgi=SimpleNamespace(fetch=fetch),
        ),
    )
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent))
    worker_file = Path(__file__).resolve().parents[2] / "src" / "worker.py"
    module = run_path(str(worker_file))
    entrypoint = module["Default"]()
    entrypoint.env = SimpleNamespace(
        FILMZONE_LOCAL_SPIKE="1",
        SIGN_IN_RATE_LIMITER=SimpleNamespace(limit=limit),
    )
    return entrypoint, limit, fetch


@pytest.mark.parametrize("path", ["/auth/login/access", "/auth/login/user"])
@pytest.mark.parametrize("allowed", [True, False])
def test_sign_in_uses_shared_ip_key_before_flask(worker_dispatch, path, allowed):
    entrypoint, limit, fetch = worker_dispatch
    limit.return_value = SimpleNamespace(success=allowed)
    request = SimpleNamespace(
        method="POST",
        headers={
            "CF-Connecting-IP": "2001:0db8::58",
            "X-Forwarded-For": "192.0.2.20",
            "Cookie": "session=synthetic-session",
        },
    )

    async def dispatch(*_args):
        limit.assert_awaited_once_with({"key": "2001:db8::58"})
        return fetch.return_value

    fetch.side_effect = dispatch
    response = asyncio.run(entrypoint.fetch_flask(request, path))

    limit.assert_awaited_once_with({"key": "2001:db8::58"})
    if allowed:
        assert response is fetch.return_value
        fetch.assert_awaited_once()
    else:
        assert response.status == 429
        assert response.headers["Cache-Control"] == "no-store"
        assert "Retry-After" not in response.headers
        fetch.assert_not_awaited()


@pytest.mark.parametrize("client_ip", [None, "not-an-ip"])
def test_sign_in_fails_closed_without_trusted_ip(worker_dispatch, client_ip):
    entrypoint, limit, fetch = worker_dispatch
    request = SimpleNamespace(
        method="POST", headers={"CF-Connecting-IP": client_ip, "X-Forwarded-For": "192.0.2.20"}
    )
    response = asyncio.run(entrypoint.fetch_flask(request, "/auth/login/user"))

    assert response.status == 503
    limit.assert_not_awaited()
    fetch.assert_not_awaited()


@pytest.mark.parametrize("failure", ["missing binding", "binding error", "invalid decision"])
def test_sign_in_fails_closed_without_decision(worker_dispatch, failure):
    entrypoint, limit, fetch = worker_dispatch
    if failure == "missing binding":
        del entrypoint.env.SIGN_IN_RATE_LIMITER
    elif failure == "binding error":
        limit.side_effect = RuntimeError("binding unavailable")
    else:
        limit.return_value = SimpleNamespace(success=None)

    request = SimpleNamespace(method="POST", headers={"CF-Connecting-IP": "192.0.2.58"})
    response = asyncio.run(entrypoint.fetch_flask(request, "/auth/login/access"))

    assert response.status == 503
    fetch.assert_not_awaited()


@pytest.mark.parametrize("path", ["/auth/login/access", "/auth/login/user"])
def test_local_sign_in_posts_require_rate_limit(worker_dispatch: tuple, path: str):
    entrypoint, limit, fetch = worker_dispatch
    request = SimpleNamespace(
        method="POST", url=f"http://localhost:8787{path}",
        headers={"CF-Connecting-IP": "192.0.2.58"},
    )
    limit.return_value = SimpleNamespace(success=False)
    response = asyncio.run(entrypoint.fetch(request))

    assert response.status == 429
    limit.assert_awaited_once_with({"key": "192.0.2.58"})
    fetch.assert_not_awaited()
