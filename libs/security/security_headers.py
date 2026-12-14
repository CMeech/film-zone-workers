from libs.logging.logging import logger
from flask_cors import CORS
from flask_wtf import CSRFProtect
import secrets
from flask import Flask, Response, g, session

# I don't think we need to whitelist the domain since the HTML
# is served from the same domain
# Thus it is not a Cross-Origin scenario.
# If we had a separate front-end, we would white-list it here
ALLOWED_ORIGINS = {}

CONTENT_TYPE_OPTIONS = 'nosniff'
REFERRER_POLICY = 'strict-origin-when-cross-origin'

def apply_security_headers(app: Flask) -> None:
    # Set the nonce before CSRF validation, which can return a 400.
    @app.before_request
    def generate_nonce() -> None:
        # g is a special context object that is unique for each request
        g.csp_nonce = secrets.token_urlsafe(16)  # Unique nonce per request

    CSRFProtect(app)
    CORS(app, origins=ALLOWED_ORIGINS, methods=['GET', 'POST', 'PATCH', 'DELETE'], supports_credentials=False)

    @app.after_request
    def set_security_headers(response: Response) -> Response:
        # 1. Content Security Policy (CSP)
        nonce = getattr(g, 'csp_nonce', '')
        
        response.headers['Content-Security-Policy'] = (
            f"default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}' https://cdn.jsdelivr.net; "
            f"style-src 'self' 'unsafe-inline'; " # Tailwind is not compatible with CSP nonce due to @property
            f"frame-src https://www.youtube.com https://view.officeapps.live.com; "
            f"font-src 'self' https://cdn.jsdelivr.net data:;"
            f"img-src 'self' data:;"
        )

        # 2. Clickjacking protection
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'

        # 3. XSS protection (deprecated in modern browsers but still useful)
        response.headers['X-XSS-Protection'] = '1; mode=block'

        # 4. MIME-type sniffing protection
        response.headers['X-Content-Type-Options'] = CONTENT_TYPE_OPTIONS

        # 5. Strict Transport Security (HSTS)
        # Enable only if serving entirely over HTTPS
        # Possible make a new flag for ENABLE_SSL
        if app.config['SESSION_COOKIE_SECURE']:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

        # 6. Referrer policy
        response.headers['Referrer-Policy'] = REFERRER_POLICY

        # 7. Permissions policy (formerly Feature Policy)
        response.headers['Permissions-Policy'] = (
            "geolocation=(), microphone=(), camera=(), fullscreen=(self)"
        )

        # Flask writes its session cookie after after_request hooks. Account for
        # session changes (including deletion) and permanent-session refreshes.
        if (
            response.mimetype == "text/html"
            or g.get("user_profile") is not None
            or "Set-Cookie" in response.headers
            or session.accessed
            or session.modified
            or (session and app.session_interface.should_set_cookie(app, session))
        ):
            response.headers["Cache-Control"] = "private, no-store"

        return response
    
    logger.debug("Security headers applied.")
