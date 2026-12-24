from pathlib import Path

from flask import Flask

from config.config import getConfig
from config.env_config import ConfigError, EnvConfig

from features.register_views import register_views
from libs.security.security_headers import apply_security_headers
from libs.template.init_template_filters import init_template_filters


def set_app_properties(app: Flask, config: EnvConfig) -> None:
    if not config.HMAC_SECRET_KEY or not config.HMAC_SECRET_KEY.strip():
        raise ConfigError("HMAC_SECRET_KEY is required")
    if config.HMAC_SECRET_KEY == config.FLASK_SECRET_KEY:
        raise ConfigError("HMAC_SECRET_KEY must differ from FLASK_SECRET_KEY")
    app.config['ADMIN_USERNAME'] = config.ADMIN_USERNAME
    app.config['ADMIN_PASSWORD'] = config.ADMIN_PASSWORD
    app.config['ADMIN_DISPLAY_NAME'] = config.ADMIN_DISPLAY_NAME
    app.config['HMAC_SECRET_KEY'] = config.HMAC_SECRET_KEY.encode("utf-8")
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


def create_app(*, config: EnvConfig | None = None) -> Flask:
    root = Path(__file__).resolve().parents[2]
    app = Flask("app", root_path=str(root))
    set_app_properties(app, config if config is not None else getConfig())
    register_views(app)
    init_template_filters(app)
    apply_security_headers(app)
    return app
