from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import g, redirect, request, session
from werkzeug.exceptions import ServiceUnavailable

from features.auth.session_repository import load_session
from libs.logging.logging import logger


def require_auth(f: Callable) -> Callable:
    @wraps(f)
    def wrapper(*args: Any, **kwargs: Any):
        token = session.get("auth_token")
        if not token:
            return redirect("/auth/login/access")
        if not request.environ.get("filmzone.session_checked"):
            try:
                g.user_profile = load_session(token)
                request.environ["filmzone.session_checked"] = True
            except Exception:
                logger.error("Session validation failed")
                raise ServiceUnavailable("Temporarily unavailable. Please try again.") from None
        if g.user_profile is None:
            return redirect("/auth/login/access")
        return f(*args, **kwargs)

    return wrapper
