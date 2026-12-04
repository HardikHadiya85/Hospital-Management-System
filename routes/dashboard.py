"""Role-aware hospital dashboard routes."""

from flask import Blueprint, g, render_template

from services.dashboard_service import get_dashboard_summary
from utils.decorators import login_required, role_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    summary = get_dashboard_summary(g.current_user)
    return render_template(
        "dashboard/index.html",
        role=g.current_user.role,
        kpis=summary["kpis"],
        departments=summary["departments"],
    )


@dashboard_bp.route("/admin/rbac-check")
@role_required("admin")
def admin_rbac_check():
    """Protected route verifying strict admin-only authorization."""
    summary = get_dashboard_summary(g.current_user)
    return render_template(
        "dashboard/index.html",
        role=g.current_user.role,
        kpis=summary["kpis"],
        departments=summary["departments"],
    )
