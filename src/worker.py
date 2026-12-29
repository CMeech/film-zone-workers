from http import HTTPStatus
from ipaddress import ip_address
from os import environ
from typing import ClassVar
from urllib.parse import unquote, urlsplit

from flask import Flask
from js import Object
from workers import Request, Response, WorkerEntrypoint, wsgi

from config.config import getConfig
from features.db.db import require_d1_binding
from libs.init.init_app import create_app
from libs.security.security_headers import CONTENT_TYPE_OPTIONS, REFERRER_POLICY

SIGN_IN_PATHS = {"/auth/login/access", "/auth/login/user"}
GENERAL_RETRY_SECONDS = 10
CONFIG_BINDINGS = (
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "ADMIN_DISPLAY_NAME",
    "FILMZONE_ENV",
    "FLASK_SECRET_KEY",
    "HMAC_SECRET_KEY",
    "SESSION_COOKIE_SECURE",
    "SESSION_COOKIE_SAMESITE",
    "SESSION_COOKIE_DOMAIN",
    "SESSION_COOKIE_NAME",
)


class Default(WorkerEntrypoint):
    _app: ClassVar[Flask | None] = None

    def _create_flask_app(self) -> Flask:
        worker_environ = environ.copy()
        for setting in CONFIG_BINDINGS:
            value = getattr(self.env, setting, None)
            if value is not None:
                worker_environ[setting] = value
        return create_app(config=getConfig(worker_environ))

    async def fetch(self, request: Request) -> Response:
        # Cloudflare imports the module for its deploy snapshot before request bindings are available.
        require_d1_binding(self.env)
        path = urlsplit(request.url).path
        # WSGI decodes the path before Werkzeug normalizes its leading slash.
        # This covers paths where decoding produces multiple leading slashes
        flask_path = "/" + unquote(path).lstrip("/")
        is_sign_in = request.method == "POST" and flask_path in SIGN_IN_PATHS
        status = await self.rate_limit_rejection(
            request.headers.get("CF-Connecting-IP"), is_sign_in=is_sign_in,
        )
        if status is not None:
            headers = {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": CONTENT_TYPE_OPTIONS,
                "Referrer-Policy": REFERRER_POLICY,
            }
            if not is_sign_in and status == HTTPStatus.TOO_MANY_REQUESTS:
                headers["Retry-After"] = str(GENERAL_RETRY_SECONDS)
            return Response(status.phrase, status=int(status), headers=headers)
        if path.startswith("/static/"):
            return await self.env.ASSETS.fetch(request)
        # Initialize once per isolate, synchronously before yielding to WSGI.
        entrypoint = type(self)
        if entrypoint._app is None:
            entrypoint._app = self._create_flask_app()
        return await wsgi.fetch(entrypoint._app, request, self.env)

    async def rate_limit_rejection(
        self, client_ip: str | None, *, is_sign_in: bool,
    ) -> HTTPStatus | None:
        if not isinstance(client_ip, str) or "%" in client_ip:
            return HTTPStatus.SERVICE_UNAVAILABLE
        try:
            key = str(ip_address(client_ip))
            limiter = self.env.SIGN_IN_RATE_LIMITER if is_sign_in else self.env.GENERAL_RATE_LIMITER
            decision = await limiter.limit(Object.new(key=key))
            if decision.success is True:
                return None
            if decision.success is False:
                return HTTPStatus.TOO_MANY_REQUESTS
        except Exception:
            # Binding errors can contain request data.
            return HTTPStatus.SERVICE_UNAVAILABLE
        return HTTPStatus.SERVICE_UNAVAILABLE
