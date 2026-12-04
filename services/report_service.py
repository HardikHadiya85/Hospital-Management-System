"""Operational, financial, pharmacy analytics, CSV export, and audit-log service."""

import csv
from datetime import date, datetime, timedelta
from decimal import Decimal
import io

from sqlalchemy import func

from extensions import db
from models import (
    Appointment,
    AuditLog,
    Department,
    Doctor,
    Invoice,
    Medicine,
    Patient,
    Payment,
    PrescriptionItem,
    User,
)


def _date_bounds(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())
    return start_dt, end_dt


def get_analytics_summary(start_date: date, end_date: date, *, actor_user: User) -> dict:
    """Compute role-scoped appointment, financial, and pharmacy analytics."""
    start_dt, end_dt = _date_bounds(start_date, end_date)
    role = actor_user.role

    # 1. Appointment Analytics
    appt_q = Appointment.query.filter(
        Appointment.appointment_date >= start_date,
        Appointment.appointment_date <= end_date,
    )
    if role == "doctor":
        doc_id = actor_user.doctor_profile.id if actor_user.doctor_profile else 0
        appt_q = appt_q.filter(Appointment.doctor_id == doc_id)
    elif role == "patient":
        pat_id = actor_user.patient_profile.id if actor_user.patient_profile else 0
        appt_q = appt_q.filter(Appointment.patient_id == pat_id)

    appointments = appt_q.all()
    by_status: dict[str, int] = {}
    by_department: dict[str, int] = {}
    doctor_counts: dict[str, int] = {}

    for appt in appointments:
        by_status[appt.status] = by_status.get(appt.status, 0) + 1
        dept_name = appt.doctor.department.name if appt.doctor and appt.doctor.department else "Unknown"
        by_department[dept_name] = by_department.get(dept_name, 0) + 1
        doc_name = appt.doctor.user.full_name if appt.doctor and appt.doctor.user else "Unknown"
        doctor_counts[doc_name] = doctor_counts.get(doc_name, 0) + 1

    top_doctors = sorted(doctor_counts.items(), key=lambda x: x[1], reverse=True)[:5]

    # 2. Financial & Pharmacy Analytics (Admin & Receptionist)
    financial = None
    pharmacy = None
    if role in {"admin", "receptionist"}:
        invoices = Invoice.query.filter(
            Invoice.created_at >= start_dt,
            Invoice.created_at <= end_dt,
            Invoice.status != "void",
        ).all()
        payments = Payment.query.filter(
            Payment.payment_date >= start_dt,
            Payment.payment_date <= end_dt,
        ).all()

        total_billed = sum((inv.total_amount for inv in invoices), Decimal("0.00"))
        total_collected = sum((pay.amount for pay in payments), Decimal("0.00"))
        outstanding = sum(
            (max(inv.total_amount - inv.amount_paid, Decimal("0.00")) for inv in invoices),
            Decimal("0.00"),
        )

        by_method: dict[str, float] = {}
        by_day: dict[str, float] = {}
        for pay in payments:
            by_method[pay.payment_method] = by_method.get(pay.payment_method, 0.0) + float(pay.amount)
            day_key = pay.payment_date.strftime("%Y-%m-%d")
            by_day[day_key] = by_day.get(day_key, 0.0) + float(pay.amount)

        financial = {
            "invoice_count": len(invoices),
            "payment_count": len(payments),
            "total_billed": total_billed,
            "total_collected": total_collected,
            "outstanding_balance": outstanding,
            "by_method": sorted(by_method.items(), key=lambda x: x[1], reverse=True),
            "daily_collections": sorted(by_day.items()),
        }

        active_meds = Medicine.query.filter(Medicine.is_active.is_(True)).all()
        today = date.today()
        soon = today + timedelta(days=60)
        valuation = sum(
            (Decimal(m.stock_quantity) * m.unit_price for m in active_meds),
            Decimal("0.00"),
        )
        low_stock_items = [m for m in active_meds if m.stock_quantity <= m.reorder_level]
        expiring_items = [m for m in active_meds if m.expiry_date <= soon]

        top_rx_rows = (
            db.session.query(
                Medicine.name,
                func.sum(PrescriptionItem.quantity_prescribed).label("total_qty"),
            )
            .join(PrescriptionItem, PrescriptionItem.medicine_id == Medicine.id)
            .group_by(Medicine.id, Medicine.name)
            .order_by(func.sum(PrescriptionItem.quantity_prescribed).desc())
            .limit(5)
            .all()
        )
        pharmacy = {
            "active_skus": len(active_meds),
            "inventory_valuation": valuation,
            "low_stock_items": low_stock_items,
            "expiring_items": expiring_items,
            "top_prescribed": [(r[0], int(r[1] or 0)) for r in top_rx_rows],
        }

    return {
        "start_date": start_date,
        "end_date": end_date,
        "appointments": {
            "total": len(appointments),
            "by_status": by_status,
            "by_department": sorted(by_department.items(), key=lambda x: x[1], reverse=True),
            "top_doctors": top_doctors,
        },
        "financial": financial,
        "pharmacy": pharmacy,
    }


def get_dashboard_chart_data(actor_user: User) -> dict:
    """Return chart datasets for the main hospital dashboard."""
    today = date.today()
    start_date = today - timedelta(days=29)
    summary = get_analytics_summary(start_date, today, actor_user=actor_user)

    status_labels = list(summary["appointments"]["by_status"].keys())
    status_values = list(summary["appointments"]["by_status"].values())

    dept_labels = [row[0] for row in summary["appointments"]["by_department"]]
    dept_values = [row[1] for row in summary["appointments"]["by_department"]]

    revenue_labels = []
    revenue_values = []
    if summary["financial"]:
        revenue_labels = [row[0] for row in summary["financial"]["daily_collections"][-7:]]
        revenue_values = [row[1] for row in summary["financial"]["daily_collections"][-7:]]

    return {
        "appointments_by_status": {"labels": status_labels, "values": status_values},
        "appointments_by_department": {"labels": dept_labels, "values": dept_values},
        "daily_revenue": {"labels": revenue_labels, "values": revenue_values},
    }


def export_csv(report_type: str, start_date: date, end_date: date) -> tuple[str, str]:
    """Generate CSV content and download filename for appointments, revenue, or inventory."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    start_dt, end_dt = _date_bounds(start_date, end_date)

    if report_type == "appointments":
        writer.writerow(["Code", "Date", "Start", "End", "Patient MRN", "Patient", "Doctor", "Department", "Status"])
        rows = (
            Appointment.query.filter(
                Appointment.appointment_date >= start_date,
                Appointment.appointment_date <= end_date,
            )
            .order_by(Appointment.appointment_date.desc(), Appointment.start_time.asc())
            .all()
        )
        for appt in rows:
            writer.writerow(
                [
                    appt.appointment_code,
                    appt.appointment_date.isoformat(),
                    appt.start_time.strftime("%H:%M"),
                    appt.end_time.strftime("%H:%M"),
                    appt.patient.mrn,
                    appt.patient.full_name,
                    appt.doctor.user.full_name,
                    appt.doctor.department.name,
                    appt.status,
                ]
            )
        return buf.getvalue(), f"appointments_{start_date}_{end_date}.csv"

    if report_type == "revenue":
        writer.writerow(["Invoice #", "Patient MRN", "Patient", "Subtotal", "Discount", "Tax", "Total", "Paid", "Status", "Created At"])
        rows = (
            Invoice.query.filter(Invoice.created_at >= start_dt, Invoice.created_at <= end_dt)
            .order_by(Invoice.created_at.desc())
            .all()
        )
        for inv in rows:
            writer.writerow(
                [
                    inv.invoice_number,
                    inv.patient.mrn,
                    inv.patient.full_name,
                    f"{inv.subtotal:.2f}",
                    f"{inv.discount_amount:.2f}",
                    f"{inv.tax_amount:.2f}",
                    f"{inv.total_amount:.2f}",
                    f"{inv.amount_paid:.2f}",
                    inv.status,
                    inv.created_at.strftime("%Y-%m-%d %H:%M"),
                ]
            )
        return buf.getvalue(), f"revenue_{start_date}_{end_date}.csv"

    if report_type == "inventory":
        writer.writerow(["SKU", "Name", "Category", "Batch", "Expiry Date", "Stock", "Reorder Level", "Unit Price", "Valuation"])
        meds = Medicine.query.filter(Medicine.is_active.is_(True)).order_by(Medicine.name.asc()).all()
        for med in meds:
            val = Decimal(med.stock_quantity) * med.unit_price
            writer.writerow(
                [
                    med.sku,
                    med.name,
                    med.category or "",
                    med.batch_number,
                    med.expiry_date.isoformat(),
                    med.stock_quantity,
                    med.reorder_level,
                    f"{med.unit_price:.2f}",
                    f"{val:.2f}",
                ]
            )
        return buf.getvalue(), f"pharmacy_inventory_{date.today().isoformat()}.csv"

    raise ValueError("Unsupported report export type.")


def list_audit_logs(limit: int = 100) -> list[tuple[AuditLog, User | None]]:
    return (
        db.session.query(AuditLog, User)
        .outerjoin(User, AuditLog.user_id == User.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
