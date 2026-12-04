"""Reports, analytics charts API, CSV exports, and admin audit-log routes."""

from datetime import date, timedelta

from flask import Blueprint, Response, abort, g, jsonify, render_template, request

from services import report_service
from utils.decorators import login_required, role_required
from utils.validators import parse_date

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _resolve_date_range() -> tuple[date, date]:
    today = date.today()
    default_start = today - timedelta(days=29)
    start = parse_date(request.args.get("start_date")) or default_start
    end = parse_date(request.args.get("end_date")) or today
    if end < start:
        start, end = end, start
    return start, end


@reports_bp.route("/")
@role_required("admin", "doctor", "receptionist")
def index_view():
    start_date, end_date = _resolve_date_range()
    summary = report_service.get_analytics_summary(
        start_date,
        end_date,
        actor_user=g.current_user,
    )
    return render_template("reports/index.html", summary=summary)


@reports_bp.route("/audit-logs")
@role_required("admin")
def audit_logs_view():
    logs = report_service.list_audit_logs(limit=120)
    return render_template("reports/audit_logs.html", logs=logs)


@reports_bp.route("/export/<report_type>")
@role_required("admin", "receptionist")
def export_view(report_type: str):
    start_date, end_date = _resolve_date_range()
    try:
        csv_body, filename = report_service.export_csv(report_type, start_date, end_date)
    except ValueError:
        abort(404)
    return Response(
        csv_body,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@reports_bp.route("/api/charts")
@login_required
def api_charts():
    charts = report_service.get_dashboard_chart_data(g.current_user)
    return jsonify({"ok": True, "charts": charts}), 200
