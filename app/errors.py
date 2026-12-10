"""Shared error types and the ONE JSON error response shape (Spec §7):

    {
      "error": {
        "code": "MACHINE_READABLE_CODE",
        "message": "human-readable sentence",
        "details": { ...optional... }
      }
    }

The web and mobile clients code against this shape, so EVERY error the API
returns — ours, Flask's, APIFlask's, webargs', flask-jwt-extended's — goes
through here. Each library needs its own hook (verified 2026-12-09):

* our services raise PaySplitError -> errorhandler(PaySplitError)
* HTTP errors (404/405/422 validation from webargs, ...) -> errorhandler(HTTPException),
  which overrides APIFlask's default {"detail": ...} formatting (registered
  AFTER APIFlask init, so ours wins the same-class slot)
* JWT failures NEVER reach Flask's registry — flask-jwt-extended catches its
  own exceptions and renders via its callbacks, so the customization loaders
  (unauthorized / invalid_token / expired / ...) are the only hook

Stack traces, SQL errors and secret values are never returned to clients.
"""

from werkzeug.exceptions import HTTPException
from flask import jsonify

from flask_jwt_extended import JWTManager


class PaySplitError(Exception):
    """Raised by services; converted to the standard JSON error shape."""

    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def error_response(status: int, code: str, message: str, details=None):
    """Build the standard error response (dict body, HTTP status)."""
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return jsonify(body), status


def from_paysplit_error(exc: PaySplitError):
    return error_response(exc.status, exc.code, exc.message, exc.details)


def _jwt_401(code: str, message: str):
    return error_response(401, code, message)


def register_error_handlers(app, jwt: JWTManager):
    """Rewrap every error the app can produce into the standard shape."""

    @app.errorhandler(PaySplitError)
    def handle_paysplit_error(exc):
        return from_paysplit_error(exc)

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        # webargs validation aborts with 422 and the field errors in exc.data;
        # plain HTTP errors (404, 405, ...) carry only a description.
        data = getattr(exc, "data", None) or {}
        if exc.code == 422:
            return error_response(
                422, "VALIDATION_ERROR", "Request validation failed.", data.get("messages")
            )
        if exc.code == 500:
            # Never leak internals (Design Decisions H4).
            return error_response(500, "INTERNAL_ERROR", "Something went wrong.")
        code = (exc.name or "error").upper().replace(" ", "_")
        return error_response(exc.code or 500, code, exc.description or code)

    @app.errorhandler(Exception)
    def handle_unexpected(_exc):
        # Any non-HTTP exception: log happens via the server; the client gets
        # the standard shape, never a stack trace.
        return error_response(500, "INTERNAL_ERROR", "Something went wrong.")

    # --- flask-jwt-extended callbacks: every 401 through one shape -----------

    @jwt.unauthorized_loader
    def unauthorized(_reason):
        return _jwt_401("UNAUTHORIZED", "Missing or invalid Authorization header.")

    @jwt.invalid_token_loader
    def invalid_token(_reason):
        return _jwt_401("UNAUTHORIZED", "Invalid token.")

    @jwt.expired_token_loader
    def expired_token(_header, _payload):
        return _jwt_401("TOKEN_EXPIRED", "Token has expired.")

    @jwt.revoked_token_loader
    def revoked_token(_header, _payload):
        return _jwt_401("TOKEN_REVOKED", "Token has been revoked.")

    @jwt.needs_fresh_token_loader
    def needs_fresh_token(_header, _payload):
        return _jwt_401("FRESH_TOKEN_REQUIRED", "A fresh token is required.")

    @jwt.user_lookup_error
    def user_lookup_error(_header, _payload):
        return _jwt_401("UNAUTHORIZED", "User no longer exists.")
