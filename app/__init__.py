from apiflask import APIFlask
from app.health import health_bp


def create_app():
    app = APIFlask(__name__)

    app.register_blueprint(health_bp)

    return app