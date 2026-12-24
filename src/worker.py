from http import HTTPStatus
from ipaddress import ip_address
from os import environ
from urllib.parse import unquote, urlsplit

from js import Object
from workers import Request, Response, WorkerEntrypoint, env, wsgi

from config.config import getConfig
from features.db.db import require_d1_binding
from libs.init.init_app import create_app
from libs.security.security_headers import CONTENT_TYPE_OPTIONS, REFERRER_POLICY

SIGN_IN_PATHS = {"/auth/login/access", "/auth/login/user"}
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

# Validate the binding during Worker initialization without preparing a query.
require_d1_binding(env)

# Pass a copy of the settings to Flask without mutating the process environment.
worker_environ = environ.copy()
for setting in CONFIG_BINDINGS:
    value = getattr(env, setting, None)
    if value is not None:
        worker_environ[setting] = value

app = create_app(config=getConfig(worker_environ))


class Default(WorkerEntrypoint):
    async def fetch(self, request: Request) -> Response:
        path = urlsplit(request.url).path
        if path.startswith("/static/"):
            return await self.env.ASSETS.fetch(request)

        # WSGI decodes the path before Werkzeug normalizes its leading slash.
        # This covers paths where decoding produces multiple leading slashes
        flask_path = "/" + unquote(path).lstrip("/")
        if request.method == "POST" and flask_path in SIGN_IN_PATHS:
            status = await self.sign_in_rejection(request.headers.get("CF-Connecting-IP"))
            if status is not None:
                return Response(
                    status.phrase,
                    status=int(status),
                    headers={
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": CONTENT_TYPE_OPTIONS,
                        "Referrer-Policy": REFERRER_POLICY,
                    },
                )
        return await wsgi.fetch(app, request, self.env)

    async def sign_in_rejection(self, client_ip: str | None) -> HTTPStatus | None:
        if not isinstance(client_ip, str) or "%" in client_ip:
            return HTTPStatus.SERVICE_UNAVAILABLE
        try:
            key = str(ip_address(client_ip))
            decision = await self.env.SIGN_IN_RATE_LIMITER.limit(Object.new(key=key))
            if decision.success is True:
                return None
            if decision.success is False:
                return HTTPStatus.TOO_MANY_REQUESTS
        except Exception:
            # Binding errors can contain request data.
            return HTTPStatus.SERVICE_UNAVAILABLE
        return HTTPStatus.SERVICE_UNAVAILABLE
