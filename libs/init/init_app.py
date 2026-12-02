from pathlib import Path

from flask import Flask

from config.config import getConfig

from libs.cache.cache import init_cache
from features.db.db import init_db
from features.register_views import register_views
from libs.security.security_headers import apply_security_headers
from libs.security.rate_limit import init_limiter, limiter
from libs.template.init_template_filters import init_template_filters


def set_app_properties(app):
    config = getConfig()
    app.config['SECRET_KEY'] = config.FLASK_SECRET_KEY
    app.config['SESSION_COOKIE_SECURE'] = config.SESSION_COOKIE_SECURE
    app.config['SESSION_COOKIE_NAME'] = config.SESSION_COOKIE_NAME
    app.config['SESSION_COOKIE_DOMAIN'] = config.SESSION_COOKIE_DOMAIN
    app.config['SESSION_COOKIE_SAMESITE'] = config.SESSION_COOKIE_SAMESITE
    app.config['PERMANENT_SESSION_LIFETIME'] = config.PERMANENT_SESSION_LIFETIME
    app.config['MAX_BODY_SIZE'] = config.MAX_BODY_SIZE
    app.config['MAX_FORM_MEMORY_SIZE'] = config.MAX_FORM_MEMORY_SIZE
    app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH
    app.config['EXPLAIN_TEMPLATE_LOADING'] = config.EXPLAIN_TEMPLATE_LOADING


def create_app(*, initialize_sqlite=True, initialize_limiter=True):
    root = Path(__file__).resolve().parents[2]
    app = Flask("app", root_path=str(root))
    return setup_app(
        app, initialize_sqlite=initialize_sqlite, initialize_limiter=initialize_limiter
    )


def setup_app(app, *, initialize_sqlite=True, initialize_limiter=True):
    if initialize_sqlite:
        init_db()
    set_app_properties(app)
    init_cache(app)
    # Rate limiter must be setup before views are registered
    if initialize_limiter:
        init_limiter(app, limiter)
    register_views(app)
    init_template_filters(app)
    apply_security_headers(app)
    return app
