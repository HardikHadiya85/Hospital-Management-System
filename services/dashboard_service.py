"""Role-specific dashboard KPI and summary queries."""

from sqlalchemy import text

from extensions import db
from models import Department, Doctor, Patient, User


def _scalar_count(sql: str, params: dict | None = None) -> int:
    try:
        result = db.session.execute(text(sql), params or {}).scalar()
        return int(result or 0)
    except Exception:
        return 0


def get_dashboard_summary(user: User) -> dict:
    """Return KPI cards and module checklist tailored to the active user role."""
    role = (user.role or "").lower()

    if role == "admin":
        kpis = [
            {
                "label": "Registered Patients",
                "value": Patient.query.count(),
                "hint": "Active patient records in MySQL",
            },
            {
                "label": "Active Doctors",
                "value": Doctor.query.filter_by(status="available").count(),
                "hint": f"Across {Department.query.filter_by(is_active=True).count()} departments",
            },
            {
                "label": "Today's Appointments",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM appointments WHERE appointment_date = CURDATE()"
                ),
                "hint": "Scheduled & active visits today",
            },
            {
                "label": "Low-Stock Medicines",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM medicines WHERE is_active = 1 AND stock_quantity <= reorder_level"
                ),
                "hint": "Items at or below reorder level",
            },
        ]
    elif role == "doctor":
        doc = user.doctor_profile
        doc_id = doc.id if doc else 0
        kpis = [
            {
                "label": "My Appointments Today",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM appointments WHERE doctor_id = :doc_id AND appointment_date = CURDATE()",
                    {"doc_id": doc_id},
                ),
                "hint": "Scheduled & checked-in patients",
            },
            {
                "label": "Pending Queue",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM appointments WHERE doctor_id = :doc_id AND status IN ('scheduled', 'checked_in')",
                    {"doc_id": doc_id},
                ),
                "hint": "Awaiting consultation",
            },
            {
                "label": "Completed Consultations",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM consultations WHERE doctor_id = :doc_id",
                    {"doc_id": doc_id},
                ),
                "hint": "Total recorded visits",
            },
            {
                "label": "Availability Status",
                "value": (doc.status.replace("_", " ").title() if doc else "Unassigned"),
                "hint": doc.specialization if doc else "Profile pending",
            },
        ]
    elif role == "receptionist":
        kpis = [
            {
                "label": "Total Patients",
                "value": Patient.query.count(),
                "hint": "Registered MRN profiles",
            },
            {
                "label": "Today's Bookings",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM appointments WHERE appointment_date = CURDATE()"
                ),
                "hint": "All doctors combined",
            },
            {
                "label": "Available Doctors",
                "value": Doctor.query.filter_by(status="available").count(),
                "hint": "Ready for scheduling",
            },
            {
                "label": "Unpaid / Partial Invoices",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM invoices WHERE status IN ('unpaid', 'partial')"
                ),
                "hint": "Pending desk collections",
            },
        ]
    else:  # patient
        pat = user.patient_profile
        pat_id = pat.id if pat else 0
        kpis = [
            {
                "label": "Medical Record #",
                "value": pat.mrn if pat else "Pending",
                "hint": f"Blood group: {pat.blood_group}" if pat else "Profile setup needed",
            },
            {
                "label": "Upcoming Visits",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM appointments WHERE patient_id = :pid AND appointment_date >= CURDATE() AND status IN ('scheduled', 'checked_in')",
                    {"pid": pat_id},
                ),
                "hint": "Confirmed appointments",
            },
            {
                "label": "Past Consultations",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM consultations WHERE patient_id = :pid",
                    {"pid": pat_id},
                ),
                "hint": "Recorded visit summaries",
            },
            {
                "label": "Open Invoices",
                "value": _scalar_count(
                    "SELECT COUNT(*) FROM invoices WHERE patient_id = :pid AND status IN ('unpaid', 'partial')",
                    {"pid": pat_id},
                ),
                "hint": "Pending payment",
            },
        ]

    departments = Department.query.filter_by(is_active=True).order_by(Department.name).all()
    return {"kpis": kpis, "departments": departments}
