"""Test-only entry point built on the local Worker's actual Flask dispatch."""

from urllib.parse import urlsplit

from workers import Request, Response

from worker import Default as LocalWorker, worker_not_found
from acceptance_probes import register_probes

register_probes()


class Default(LocalWorker):
    async def fetch(self, request: Request) -> Response:
        url = urlsplit(request.url)
        if (
            getattr(self.env, "FILMZONE_ACCEPTANCE", None) != "1"
            or url.hostname not in {"localhost", "127.0.0.1"}
        ):
            return worker_not_found()
        if url.path.startswith("/static/") or url.path in {"/_spike/team", "/actuator/health"}:
            return await super().fetch(request)
        return await self.fetch_flask(request, url.path)
