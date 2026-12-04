"""Billing, itemized invoicing, payment processing, and printable receipt routes."""

from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from extensions import db
from models import Appointment, Invoice, Patient
from services import billing_service
from services.billing_service import (
    BillingError,
    INVOICE_ITEM_TYPES,
    INVOICE_STATUSES,
    PAYMENT_METHODS,
)
from utils.decorators import login_required, role_required

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")


def _authorize_invoice_view(invoice: Invoice) -> None:
    if g.current_user.role in {"admin", "receptionist"}:
        return
    if (
        g.current_user.role == "patient"
        and g.current_user.patient_profile
        and invoice.patient_id == g.current_user.patient_profile.id
    ):
        return
    abort(403)


@billing_bp.route("/")
@role_required("admin", "receptionist", "patient")
def list_view():
    status_filter = request.args.get("status", "")
    search = request.args.get("q", "")

    invoices = billing_service.list_invoices(
        actor_user=g.current_user,
        status_filter=status_filter,
        search=search,
    )
    total_billed = sum((inv.total_amount for inv in invoices if inv.status != "void"), Decimal("0.00"))
    total_collected = sum((inv.amount_paid for inv in invoices if inv.status != "void"), Decimal("0.00"))
    total_outstanding = max(total_billed - total_collected, Decimal("0.00"))

    return render_template(
        "billing/list.html",
        invoices=invoices,
        statuses=INVOICE_STATUSES,
        status_filter=status_filter,
        search=search,
        total_billed=total_billed,
        total_collected=total_collected,
        total_outstanding=total_outstanding,
    )


@billing_bp.route("/new", methods=["GET", "POST"])
@role_required("admin", "receptionist")
def create_view():
    patients = Patient.query.order_by(Patient.full_name.asc()).all()
    recent_appointments = (
        Appointment.query.filter(Appointment.status.in_(["scheduled", "checked_in", "in_progress", "completed"]))
        .order_by(Appointment.appointment_date.desc(), Appointment.id.desc())
        .limit(40)
        .all()
    )

    prefill_appt_id = request.args.get("appointment_id", type=int)
    prefill_patient_id = request.args.get("patient_id", type=int)
    initial_items: list[dict] = []

    if prefill_appt_id:
        appt = db.session.get(Appointment, prefill_appt_id)
        if appt:
            prefill_patient_id = appt.patient_id
            initial_items = billing_service.get_appointment_charge_items(appt)

    if request.method == "POST":
        patient_id = request.form.get("patient_id", 0, type=int)
        appointment_id = request.form.get("appointment_id", type=int)
        item_types = request.form.getlist("item_type")
        ref_ids = request.form.getlist("reference_id")
        descriptions = request.form.getlist("description")
        quantities = request.form.getlist("quantity")
        unit_prices = request.form.getlist("unit_price")

        items_data = []
        for idx, desc in enumerate(descriptions):
            if not desc.strip():
                continue
            items_data.append(
                {
                    "item_type": item_types[idx] if idx < len(item_types) else "other",
                    "reference_id": ref_ids[idx] if idx < len(ref_ids) else None,
                    "description": desc,
                    "quantity": quantities[idx] if idx < len(quantities) else "1",
                    "unit_price": unit_prices[idx] if idx < len(unit_prices) else "0.00",
                }
            )

        try:
            invoice = billing_service.create_invoice(
                patient_id=patient_id,
                appointment_id=appointment_id,
                items_data=items_data,
                discount_amount_str=request.form.get("discount_amount", "0.00"),
                tax_amount_str=request.form.get("tax_amount", "0.00"),
                due_date_str=request.form.get("due_date", ""),
                notes=request.form.get("notes", ""),
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Invoice {invoice.invoice_number} created.", "success")
            return redirect(url_for("billing.detail_view", invoice_id=invoice.id))
        except BillingError as exc:
            flash(str(exc), "error")
            initial_items = items_data
            prefill_patient_id = patient_id
            prefill_appt_id = appointment_id

    return render_template(
        "billing/form.html",
        patients=patients,
        appointments=recent_appointments,
        item_types=INVOICE_ITEM_TYPES,
        initial_items=initial_items,
        selected_patient_id=prefill_patient_id,
        selected_appointment_id=prefill_appt_id,
        default_due_date=(date.today() + timedelta(days=7)).isoformat(),
    )


@billing_bp.route("/<int:invoice_id>")
@role_required("admin", "receptionist", "patient")
def detail_view(invoice_id: int):
    invoice = db.session.get(Invoice, invoice_id)
    if invoice is None:
        abort(404)
    _authorize_invoice_view(invoice)
    return render_template(
        "billing/detail.html",
        invoice=invoice,
        payment_methods=PAYMENT_METHODS,
    )


@billing_bp.route("/<int:invoice_id>/pay", methods=["POST"])
@role_required("admin", "receptionist")
def pay_view(invoice_id: int):
    try:
        payment = billing_service.record_payment(
            invoice_id,
            amount_str=request.form.get("amount", "0"),
            payment_method=request.form.get("payment_method", "cash"),
            notes=request.form.get("notes", ""),
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash(f"Payment {payment.payment_reference} (${payment.amount:.2f}) recorded.", "success")
    except BillingError as exc:
        flash(str(exc), "error")
    return redirect(url_for("billing.detail_view", invoice_id=invoice_id))


@billing_bp.route("/<int:invoice_id>/void", methods=["POST"])
@role_required("admin")
def void_view(invoice_id: int):
    try:
        invoice = billing_service.void_invoice(
            invoice_id,
            reason=request.form.get("reason", ""),
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash(f"Invoice {invoice.invoice_number} voided.", "info")
    except BillingError as exc:
        flash(str(exc), "error")
    return redirect(url_for("billing.detail_view", invoice_id=invoice_id))


@billing_bp.route("/<int:invoice_id>/receipt")
@role_required("admin", "receptionist", "patient")
def receipt_view(invoice_id: int):
    invoice = db.session.get(Invoice, invoice_id)
    if invoice is None:
        abort(404)
    _authorize_invoice_view(invoice)
    return render_template("billing/receipt.html", invoice=invoice)


@billing_bp.route("/api/appointment-charges/<int:appt_id>")
@role_required("admin", "receptionist")
def api_appointment_charges(appt_id: int):
    appt = db.session.get(Appointment, appt_id)
    if appt is None:
        return jsonify({"ok": False, "error": "Appointment not found."}), 404
    return jsonify(
        {
            "ok": True,
            "patient_id": appt.patient_id,
            "items": billing_service.get_appointment_charge_items(appt),
        }
    ), 200
