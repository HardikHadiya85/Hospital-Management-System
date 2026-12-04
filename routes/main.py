"""Root entry and health-check routes."""

from flask import Blueprint, g, jsonify, redirect, url_for
from sqlalchemy import text

from extensions import db

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("auth.login"))


@main_bp.route("/health")
def health():
    """Application and database connectivity status check."""
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as exc:
        db_status = f"unavailable ({exc.__class__.__name__})"

    return jsonify({"ok": True, "app": "CareCore HMS", "database": db_status}), 200
