from os import environ
from datetime import datetime
from http import HTTPStatus
from ipaddress import ip_address
import re
from urllib.parse import urlsplit
from uuid import uuid4

from flask import render_template, request
from js import Object
from pyodide.ffi import JsException, run_sync
from workers import Request, Response, WorkerEntrypoint, env, wsgi

from config.config import getConfig
from features.announcements.announcements_repository import (
    create_announcement, get_announcements_by_team_id_paginated,
)
from features.db.db import execute_batch, fetch_one
from features.events.events_repository import create_event, get_events_in_range
from features.games.game_repository import create_game, get_all_games_without_data
from features.players.player_repository import create_player
from features.resources.resource_repository import create_resource, get_resources_by_team_id
from features.teams.team_repository import create_team
from features.users.role import Role
from features.users.user import User
from libs.auth.pre_authorize import pre_authorize
from libs.auth.profile import Profile
from libs.auth.require_auth import require_auth
from libs.auth.team_required import team_required
from libs.cache.cache import cache
from libs.context.user_context import get_active_team_id, get_user_profile
from libs.init.init_app import create_app
from libs.security.security_headers import CONTENT_TYPE_OPTIONS, REFERRER_POLICY
from query_audit import measure_file_delete, measure_file_insert_writes, measure_team_queries

# this is a test file for seeing if the rest of our
# middleware code is compatible with Cloudflare workers.
# It will be removed soon.

SESSION_COOKIE_BINDINGS = (
    "SESSION_COOKIE_SECURE",
    "SESSION_COOKIE_SAMESITE",
    "SESSION_COOKIE_DOMAIN",
    "SESSION_COOKIE_NAME",
)

SIGN_IN_PATHS = {"/auth/login/access", "/auth/login/user"}

# Wrangler exposes these values as bindings. Pass a copy of the settings to
# Flask at startup without altering the process environment or other bindings.
worker_environ = environ.copy()
for setting in (*SESSION_COOKIE_BINDINGS, "HMAC_SECRET_KEY"):
    value = getattr(env, setting, None)
    if value is not None:
        worker_environ[setting] = value

app = create_app(
    initialize_sqlite=False,
    initialize_limiter=False,
    config=getConfig(worker_environ),
)

with app.app_context():
    for team_id, role in [(1, "coach"), (2, "coach"), (3, "coach"), (1, "player")]:
        token = f"local-fixture-{role}-{team_id}"
        user = User(team_id, token, "Local Fixture", role)
        cache.set(token, Profile(user, [team_id], token, None, None), timeout=0)


def bindings():
    return request.environ["workers.env"]


@app.get("/_spike/team")
@require_auth
@pre_authorize([Role.COACH])
@team_required
def team_page():
    team_id = get_active_team_id()
    result = run_sync(
        bindings().DB.prepare("SELECT name FROM spike_team WHERE id = ?")
        .bind(team_id)
        .all()
    )
    resource = run_sync(bindings().RESOURCES.head(f"team-{team_id}/sample.txt"))
    return render_template(
        "workers/spike.html",
        team_name=result.results[0].name,
        rows_read=result.meta.rows_read,
        resource_found=bool(resource),
        username=get_user_profile().user.username,
    )


@app.post("/_spike/batch")
@require_auth
@pre_authorize([Role.COACH])
@team_required
def batch_probe():
    db = bindings().DB
    token = uuid4().hex
    insert_query = "INSERT INTO spike_batch VALUES (?)"
    insert = db.prepare(insert_query).bind(token)
    delete = db.prepare("DELETE FROM spike_batch WHERE token = ?").bind(token)
    result = run_sync(db.batch([insert, delete]))
    try:
        execute_batch([(insert_query, (token,)), (insert_query, (token,))])
    except JsException as error:
        if "UNIQUE constraint failed" not in str(error):
            raise
        remaining, = fetch_one("SELECT COUNT(*) FROM spike_batch WHERE token = ?", (token,))
        return {
            "batch_success": [statement.success for statement in result],
            "batch_writes": result[0].meta.rows_written,
            "file_delete": measure_file_delete(db, run_sync, get_active_team_id(), token),
            "file_insert_writes": measure_file_insert_writes(
                db, run_sync, get_active_team_id(), token
            ),
            "remaining": remaining,
        }
    return {"error": "Expected a unique constraint failure"}, 500


@app.post("/_spike/repositories")
@require_auth
@pre_authorize([Role.COACH])
@team_required
def repository_probe():
    team_id = get_active_team_id()
    start = datetime(2026, 12, 1)
    end = datetime(2026, 12, 2)
    team = create_team(2026, "Duplicate", None)
    player = create_player("Duplicate", None, None, None)
    event = create_event("Duplicate", None, start, "Gym", None, team_id, "Other")
    game = create_game("{}", "Duplicate", None, event.id, team_id, True, None)
    announcement = create_announcement("spike-coach", "Duplicate", team_id, "Duplicate")
    resource = create_resource("Duplicate.pdf", "duplicate.pdf", team_id)
    page = get_announcements_by_team_id_paginated(team_id, 1, 100)
    return {
        "team": team.id,
        "player": player.id,
        "event": event.id,
        "game": game.to_dict(),
        "announcement": announcement.id,
        "resource": resource.id,
        "author": announcement.author_display_name,
        "lists": {
            "events": [row.id for row in get_events_in_range(start, end, team_id)],
            "games": [row.id for row in get_all_games_without_data(team_id)],
            "announcements": [row["id"] for row in page["announcements"]],
            "resources": [row.id for row in get_resources_by_team_id(team_id)],
        },
    }


@app.get("/_spike/query-plans")
@require_auth
@pre_authorize([Role.COACH])
@team_required
def query_plan_probe():
    return measure_team_queries(bindings().DB, run_sync, get_active_team_id())


def worker_not_found() -> Response:
    return Response(
        "Not Found",
        status=404,
        headers={
            "X-Content-Type-Options": CONTENT_TYPE_OPTIONS,
            "Referrer-Policy": REFERRER_POLICY,
        },
    )


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        url = urlsplit(request.url)
        if (
            getattr(self.env, "FILMZONE_LOCAL_SPIKE", None) != "1"
            or url.hostname not in {"localhost", "127.0.0.1"}
        ):
            return worker_not_found()
        if url.path.startswith("/static/"):
            return await self.env.ASSETS.fetch(request)
        if (request.method, url.path) not in {
            ("GET", "/_spike/team"),
            ("GET", "/_spike/query-plans"),
            ("GET", "/dashboard/"),
            ("GET", "/announcements/team"),
            ("GET", "/events/calendar/range"),
            ("GET", "/games/list/json"),
            ("GET", "/resources/list"),
            ("GET", "/resources/list/partial"),
            ("POST", "/resources/create"),
            ("POST", "/_spike/batch"),
            ("POST", "/_spike/repositories"),
            ("GET", "/actuator/health"),
            ("GET", "/auth/login/access"),
        } and not (
            (request.method in {"GET", "HEAD"} and re.fullmatch(r"/resources/view/[0-9]+", url.path))
            or (request.method == "DELETE" and re.fullmatch(r"/resources/delete/[0-9]+", url.path))
        ):
            return worker_not_found()
        return await self.fetch_flask(request, url.path)

    async def fetch_flask(self, request: Request, path: str) -> Response:
        if request.method == "POST" and path in SIGN_IN_PATHS:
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
