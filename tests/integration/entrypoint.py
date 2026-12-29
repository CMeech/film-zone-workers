"""Register integration-only routes on the normal local Worker."""

from flask import Flask

from test_probes import register_probes
from worker import Default as FilmZoneWorker


class Default(FilmZoneWorker):
    def _create_flask_app(self) -> Flask:
        app = super()._create_flask_app()
        register_probes(app)
        return app
