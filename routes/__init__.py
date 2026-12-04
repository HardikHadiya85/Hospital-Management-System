"""Flask route blueprints registration."""

from routes.appointments import appointments_bp
from routes.auth import auth_bp
from routes.dashboard import dashboard_bp
from routes.doctors import doctors_bp
from routes.main import main_bp
from routes.patients import patients_bp


def register_blueprints(app) -> None:
    """Register all application blueprints."""
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(patients_bp)
    app.register_blueprint(doctors_bp)
    app.register_blueprint(appointments_bp)
