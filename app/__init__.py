"""The application factory (Repo-Structure: one function builds the app).

Every feature registers its own blueprint here; nothing else changes when a
feature is added. The cron script and the tests call this same factory.
"""

from apiflask import APIFlask
from flask_jwt_extended import JWTManager

from app import config
from app.auth.routes import auth_bp
from app.errors import register_error_handlers
from app.health import health_bp

jwt = JWTManager()


def create_app() -> APIFlask:
    app = APIFlask(
        __name__,
        title="PaySplit API",
        version="1.0.0",
        docs_path="/docs",
        spec_path="/openapi.json",
    )
    app.config.update(
        DATABASE_URL=config.DATABASE_URL,
        JWT_SECRET_KEY=config.JWT_SECRET_KEY,
        SIMULATION_ENABLED=config.SIMULATION_ENABLED,
        PAYMENTS_FAIL_RATE=config.PAYMENTS_FAIL_RATE,
    )

    # Fail loud, fail early: a missing JWT secret must never silently become
    # an unsigned token in production (Design Decisions E6).
    if not app.config["JWT_SECRET_KEY"]:
        raise RuntimeError("JWT_SECRET_KEY is not set (see .env.example).")

    jwt.init_app(app)
    register_error_handlers(app)

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)

    return app
