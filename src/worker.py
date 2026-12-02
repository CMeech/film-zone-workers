from urllib.parse import urlsplit
from uuid import uuid4

from flask import render_template, request
from pyodide.ffi import JsException, run_sync
from workers import Response, WorkerEntrypoint, wsgi

from features.users.role import Role
from features.users.user import User
from libs.auth.pre_authorize import pre_authorize
from libs.auth.profile import Profile
from libs.auth.require_auth import require_auth
from libs.auth.team_required import team_required
from libs.cache.cache import cache
from libs.context.user_context import get_active_team_id, get_user_profile
from libs.init.init_app import create_app

# this is a test file for seeing if the rest of our
# middleware code is compatible with Cloudflare workers.
# It will be removed soon.

app = create_app(initialize_sqlite=False, initialize_limiter=False)

with app.app_context():
    for team_id, role in [(1, "coach"), (2, "coach"), (1, "player")]:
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
    insert = db.prepare("INSERT INTO spike_batch VALUES (?)").bind(token)
    delete = db.prepare("DELETE FROM spike_batch WHERE token = ?").bind(token)
    result = run_sync(db.batch([insert, delete]))
    try:
        run_sync(db.batch([insert, insert]))
    except JsException as error:
        if "UNIQUE constraint failed" not in str(error):
            raise
        remaining = run_sync(
            db.prepare("SELECT COUNT(*) AS count FROM spike_batch WHERE token = ?")
            .bind(token)
            .first()
        )
        return {
            "batch_success": [statement.success for statement in result],
            "batch_writes": result[0].meta.rows_written,
            "remaining": remaining.count,
        }
    return {"error": "Expected a unique constraint failure"}, 500


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        url = urlsplit(request.url)
        if (
            getattr(self.env, "FILMZONE_LOCAL_SPIKE", None) != "1"
            or url.hostname not in {"localhost", "127.0.0.1"}
        ):
            return Response("Not Found", status=404)
        if url.path.startswith("/static/"):
            return await self.env.ASSETS.fetch(request)
        if (request.method, url.path) not in {
            ("GET", "/_spike/team"),
            ("POST", "/_spike/batch"),
            ("GET", "/actuator/health"),
            ("GET", "/auth/login/access"),
        }:
            return Response("Not Found", status=404)
        return await wsgi.fetch(app, request, self.env)
