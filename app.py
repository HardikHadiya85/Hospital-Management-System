"""Hospital Management System (HMS) Flask application entry point."""

import os
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request, session
from sqlalchemy import text
from werkzeug.middleware.proxy_fix import ProxyFix

from config import get_config
from extensions import csrf, db
from models import User
from routes import register_blueprints
from services.seed_service import seed_initial_data


def create_app(env_name: str | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    flask_app = Flask(__name__)
    cfg = get_config(env_name)
    flask_app.config.from_object(cfg)

    if (
        not flask_app.config.get("DEBUG")
        and not flask_app.config.get("TESTING")
        and flask_app.config.get("SECRET_KEY") == "dev-only-change-before-production"
    ):
        raise RuntimeError("SECRET_KEY environment variable must be set in production.")

    if flask_app.config.get("TRUST_PROXY"):
        flask_app.wsgi_app = ProxyFix(flask_app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(flask_app)
    csrf.init_app(flask_app)

    _register_hooks(flask_app)
    register_blueprints(flask_app)
    _register_error_handlers(flask_app)
    _register_cli(flask_app)

    return flask_app


def _register_hooks(flask_app: Flask) -> None:
    @flask_app.before_request
    def load_current_user() -> None:
        user_id = session.get("user_id")
        if not user_id:
            g.current_user = None
            return
        user = db.session.get(User, int(user_id))
        if user is None or not user.is_active:
            session.clear()
            g.current_user = None
            return
        g.current_user = user

    @flask_app.context_processor
    def inject_template_globals():
        return {"current_user": getattr(g, "current_user", None)}


def _register_error_handlers(flask_app: Flask) -> None:
    def _wants_json() -> bool:
        return request.path.startswith("/api/")

    @flask_app.errorhandler(403)
    def forbidden(_err):
        if _wants_json():
            return jsonify({"ok": False, "error": "Insufficient permissions."}), 403
        return render_template("errors/403.html"), 403

    @flask_app.errorhandler(404)
    def not_found(_err):
        if _wants_json():
            return jsonify({"ok": False, "error": "Resource not found."}), 404
        return render_template("errors/404.html"), 404

    @flask_app.errorhandler(500)
    def internal_error(_err):
        db.session.rollback()
        if _wants_json():
            return jsonify({"ok": False, "error": "Internal server error."}), 500
        return render_template("errors/500.html"), 500


def _execute_sql_script(script_path: Path) -> int:
    raw_lines = [
        line
        for line in script_path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    ]
    statements = [stmt.strip() for stmt in "\n".join(raw_lines).split(";") if stmt.strip()]
    for stmt in statements:
        db.session.execute(text(stmt))
    db.session.commit()
    return len(statements)


def _register_cli(flask_app: Flask) -> None:
    @flask_app.cli.command("seed")
    def seed_command():
        """Seed default departments and demo role accounts."""
        result = seed_initial_data()
        print(f"Seed complete: {result}")

    @flask_app.cli.command("init-db")
    def init_db_command():
        """Apply schema.sql, seed.sql, and demo accounts on the configured database."""
        db_dir = Path(__file__).resolve().parent / "database"
        schema_count = _execute_sql_script(db_dir / "schema.sql")
        seed_count = _execute_sql_script(db_dir / "seed.sql")
        result = seed_initial_data()
        print(
            f"Database initialized ({schema_count} schema statements, "
            f"{seed_count} seed statements). Seed: {result}"
        )


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_RUN_PORT", "5000"))
    app.run(host=host, port=port, debug=app.config.get("DEBUG", False))
