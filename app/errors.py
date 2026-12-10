"""Shared error types and the ONE JSON error response shape (Spec §7):

    {
      "error": {
        "code": "MACHINE_READABLE_CODE",
        "message": "human-readable sentence",
        "details": { ...optional... }
      }
    }

The web and mobile clients code against this shape, so every error the API
returns goes through helpers in this module. Stack traces, SQL errors and
secret values are never returned to clients (Design Decisions H4/H5).
"""

from flask import jsonify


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


def register_error_handlers(app):
    """Rewrap every error the app can produce into the standard shape."""

    @app.errorhandler(PaySplitError)
    def handle_paysplit_error(exc):
        return from_paysplit_error(exc)

    @app.errorhandler(404)
    def handle_not_found(_exc):
        return error_response(404, "NOT_FOUND", "Resource not found.")

    @app.errorhandler(405)
    def handle_method_not_allowed(_exc):
        return error_response(405, "METHOD_NOT_ALLOWED", "Method not allowed.")

    @app.errorhandler(500)
    def handle_server_error(_exc):
        # Never leak internals (Design Decisions H4).
        return error_response(500, "INTERNAL_ERROR", "Something went wrong.")
