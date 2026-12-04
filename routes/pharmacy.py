"""Pharmacy inventory, stock transactions, and prescription dispensing routes."""

from datetime import date

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from extensions import db
from models import Consultation, Medicine, Prescription, StockTransaction
from services import pharmacy_service
from services.pharmacy_service import PharmacyError, STOCK_TX_TYPES
from utils.decorators import login_required, role_required

pharmacy_bp = Blueprint("pharmacy", __name__, url_prefix="/pharmacy")


def _authorize_prescription_view(rx: Prescription) -> None:
    role = g.current_user.role
    if role in {"admin", "receptionist"}:
        return
    if role == "doctor" and g.current_user.doctor_profile and rx.doctor_id == g.current_user.doctor_profile.id:
        return
    if role == "patient" and g.current_user.patient_profile and rx.patient_id == g.current_user.patient_profile.id:
        return
    abort(403)


@pharmacy_bp.route("/")
@role_required("admin", "doctor", "receptionist")
def inventory_view():
    search = request.args.get("q", "")
    alert_filter = request.args.get("alert", "")
    show_inactive = request.args.get("inactive") == "1" and g.current_user.role == "admin"

    medicines = pharmacy_service.list_medicines(
        search=search,
        alert_filter=alert_filter,
        include_inactive=show_inactive,
    )
    alerts = pharmacy_service.get_inventory_alerts()
    return render_template(
        "pharmacy/inventory.html",
        medicines=medicines,
        alerts=alerts,
        search=search,
        alert_filter=alert_filter,
        today=date.today(),
    )


@pharmacy_bp.route("/medicines/new", methods=["GET", "POST"])
@role_required("admin", "receptionist")
def create_medicine_view():
    form_data = {}
    if request.method == "POST":
        form_data = {
            "sku": request.form.get("sku", ""),
            "name": request.form.get("name", ""),
            "generic_name": request.form.get("generic_name", ""),
            "category": request.form.get("category", ""),
            "manufacturer": request.form.get("manufacturer", ""),
            "dosage_form": request.form.get("dosage_form", ""),
            "unit_price": request.form.get("unit_price", "0.00"),
            "stock_quantity": request.form.get("stock_quantity", "0"),
            "reorder_level": request.form.get("reorder_level", "20"),
            "batch_number": request.form.get("batch_number", ""),
            "expiry_date": request.form.get("expiry_date", ""),
        }
        try:
            med = pharmacy_service.create_medicine(
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Medicine '{med.name}' added to inventory.", "success")
            return redirect(url_for("pharmacy.inventory_view"))
        except PharmacyError as exc:
            flash(str(exc), "error")
            return render_template("pharmacy/medicine_form.html", mode="create", medicine=None, form=form_data), 400

    return render_template("pharmacy/medicine_form.html", mode="create", medicine=None, form=form_data)


@pharmacy_bp.route("/medicines/<int:med_id>/edit", methods=["GET", "POST"])
@role_required("admin", "receptionist")
def edit_medicine_view(med_id: int):
    med = db.session.get(Medicine, med_id)
    if med is None:
        abort(404)

    if request.method == "POST":
        form_data = {
            "sku": request.form.get("sku", ""),
            "name": request.form.get("name", ""),
            "generic_name": request.form.get("generic_name", ""),
            "category": request.form.get("category", ""),
            "manufacturer": request.form.get("manufacturer", ""),
            "dosage_form": request.form.get("dosage_form", ""),
            "unit_price": request.form.get("unit_price", "0.00"),
            "reorder_level": request.form.get("reorder_level", "20"),
            "batch_number": request.form.get("batch_number", ""),
            "expiry_date": request.form.get("expiry_date", ""),
            "is_active": request.form.get("is_active") == "on",
        }
        try:
            pharmacy_service.update_medicine(
                med,
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Medicine '{med.name}' updated.", "success")
            return redirect(url_for("pharmacy.inventory_view"))
        except PharmacyError as exc:
            flash(str(exc), "error")
            return render_template("pharmacy/medicine_form.html", mode="edit", medicine=med, form=form_data), 400

    form_data = {
        "sku": med.sku,
        "name": med.name,
        "generic_name": med.generic_name or "",
        "category": med.category or "",
        "manufacturer": med.manufacturer or "",
        "dosage_form": med.dosage_form or "",
        "unit_price": f"{med.unit_price:.2f}",
        "stock_quantity": str(med.stock_quantity),
        "reorder_level": str(med.reorder_level),
        "batch_number": med.batch_number,
        "expiry_date": med.expiry_date.isoformat(),
        "is_active": med.is_active,
    }
    return render_template("pharmacy/medicine_form.html", mode="edit", medicine=med, form=form_data)


@pharmacy_bp.route("/medicines/<int:med_id>/adjust", methods=["POST"])
@role_required("admin", "receptionist")
def adjust_stock_view(med_id: int):
    tx_type = request.form.get("transaction_type", "purchase")
    qty = request.form.get("quantity", 0, type=int)
    notes = request.form.get("notes", "")
    try:
        med = pharmacy_service.adjust_stock(
            med_id,
            transaction_type=tx_type,
            quantity=qty,
            notes=notes,
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash(f"Stock updated for {med.name}: new quantity is {med.stock_quantity}.", "success")
    except PharmacyError as exc:
        flash(str(exc), "error")
    return redirect(url_for("pharmacy.inventory_view"))


@pharmacy_bp.route("/transactions")
@role_required("admin", "receptionist")
def transactions_view():
    txs = StockTransaction.query.order_by(StockTransaction.created_at.desc()).limit(100).all()
    return render_template("pharmacy/transactions.html", transactions=txs)


@pharmacy_bp.route("/prescriptions")
@login_required
def prescriptions_view():
    status_filter = request.args.get("status", "")
    prescriptions = pharmacy_service.list_prescriptions(
        actor_user=g.current_user,
        status_filter=status_filter,
    )
    return render_template(
        "pharmacy/prescriptions.html",
        prescriptions=prescriptions,
        status_filter=status_filter,
    )


@pharmacy_bp.route("/prescriptions/new/<int:consultation_id>", methods=["GET", "POST"])
@role_required("admin", "doctor")
def create_prescription_view(consultation_id: int):
    consultation = db.session.get(Consultation, consultation_id)
    if consultation is None:
        abort(404)
    if g.current_user.role == "doctor":
        doc = g.current_user.doctor_profile
        if doc is None or consultation.doctor_id != doc.id:
            abort(403)

    medicines = pharmacy_service.list_medicines()

    if request.method == "POST":
        med_ids = request.form.getlist("medicine_id")
        dosages = request.form.getlist("dosage")
        frequencies = request.form.getlist("frequency")
        durations = request.form.getlist("duration_days")
        quantities = request.form.getlist("quantity_prescribed")
        instructions_list = request.form.getlist("instructions")

        items_data = []
        for idx, med_id in enumerate(med_ids):
            if not med_id:
                continue
            items_data.append(
                {
                    "medicine_id": med_id,
                    "dosage": dosages[idx] if idx < len(dosages) else "",
                    "frequency": frequencies[idx] if idx < len(frequencies) else "",
                    "duration_days": durations[idx] if idx < len(durations) else "",
                    "quantity_prescribed": quantities[idx] if idx < len(quantities) else "",
                    "instructions": instructions_list[idx] if idx < len(instructions_list) else "",
                }
            )

        try:
            rx = pharmacy_service.create_prescription(
                consultation,
                items_data=items_data,
                notes=request.form.get("notes", ""),
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Prescription #{rx.id} created and sent to pharmacy.", "success")
            return redirect(url_for("pharmacy.prescription_detail_view", rx_id=rx.id))
        except PharmacyError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "pharmacy/prescription_form.html",
                    consultation=consultation,
                    medicines=medicines,
                ),
                400,
            )

    return render_template(
        "pharmacy/prescription_form.html",
        consultation=consultation,
        medicines=medicines,
    )


@pharmacy_bp.route("/prescriptions/<int:rx_id>")
@login_required
def prescription_detail_view(rx_id: int):
    rx = db.session.get(Prescription, rx_id)
    if rx is None:
        abort(404)
    _authorize_prescription_view(rx)
    return render_template(
        "pharmacy/prescription_detail.html",
        rx=rx,
        tx_types=STOCK_TX_TYPES,
        today=date.today(),
    )


@pharmacy_bp.route("/prescriptions/<int:rx_id>/dispense", methods=["POST"])
@role_required("admin", "receptionist")
def dispense_prescription_view(rx_id: int):
    try:
        rx = pharmacy_service.dispense_prescription(
            rx_id,
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash(f"Prescription #{rx.id} dispensed and inventory updated.", "success")
    except PharmacyError as exc:
        flash(str(exc), "error")
    return redirect(url_for("pharmacy.prescription_detail_view", rx_id=rx_id))


@pharmacy_bp.route("/prescriptions/<int:rx_id>/cancel", methods=["POST"])
@role_required("admin", "doctor", "receptionist")
def cancel_prescription_view(rx_id: int):
    rx = db.session.get(Prescription, rx_id)
    if rx is None:
        abort(404)
    try:
        pharmacy_service.cancel_prescription(
            rx,
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash(f"Prescription #{rx.id} cancelled.", "info")
    except PharmacyError as exc:
        flash(str(exc), "error")
    return redirect(url_for("pharmacy.prescription_detail_view", rx_id=rx.id))


@pharmacy_bp.route("/api/medicines")
@role_required("admin", "doctor", "receptionist")
def api_medicines():
    q = request.args.get("q", "")
    meds = pharmacy_service.list_medicines(search=q)
    return jsonify(
        {
            "ok": True,
            "medicines": [
                {
                    "id": m.id,
                    "sku": m.sku,
                    "name": m.name,
                    "dosage_form": m.dosage_form,
                    "unit_price": float(m.unit_price),
                    "stock_quantity": m.stock_quantity,
                    "expiry_date": m.expiry_date.isoformat(),
                }
                for m in meds[:20]
            ],
        }
    ), 200
