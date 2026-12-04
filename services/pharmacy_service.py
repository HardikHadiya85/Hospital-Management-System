"""Pharmacy inventory, alerts, prescription authoring, and atomic dispensing service."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_

from extensions import db
from models import (
    AuditLog,
    Consultation,
    Medicine,
    Prescription,
    PrescriptionItem,
    StockTransaction,
    User,
)
from utils.validators import clean_str, parse_date

STOCK_TX_TYPES = ("purchase", "adjustment", "expired_writeoff", "return")
NEAR_EXPIRY_DAYS = 60


class PharmacyError(Exception):
    """Domain validation error for pharmacy inventory and prescriptions."""


def list_medicines(
    *,
    search: str = "",
    alert_filter: str = "",
    include_inactive: bool = False,
) -> list[Medicine]:
    """Return medicines matching optional search and low-stock/expiry filters."""
    query = Medicine.query
    if not include_inactive:
        query = query.filter(Medicine.is_active.is_(True))

    term = clean_str(search)
    if term:
        like = f"%{term}%"
        query = query.filter(
            or_(
                Medicine.name.ilike(like),
                Medicine.generic_name.ilike(like),
                Medicine.sku.ilike(like),
                Medicine.category.ilike(like),
            )
        )

    today = date.today()
    if alert_filter == "low_stock":
        query = query.filter(Medicine.stock_quantity <= Medicine.reorder_level)
    elif alert_filter == "expiring":
        query = query.filter(Medicine.expiry_date <= today + timedelta(days=NEAR_EXPIRY_DAYS))
    elif alert_filter == "expired":
        query = query.filter(Medicine.expiry_date < today)

    return query.order_by(Medicine.name.asc()).all()


def get_inventory_alerts() -> dict[str, int]:
    """Return live counts of low-stock, expiring soon, and expired active medicines."""
    today = date.today()
    soon = today + timedelta(days=NEAR_EXPIRY_DAYS)
    low_stock = Medicine.query.filter(
        Medicine.is_active.is_(True),
        Medicine.stock_quantity <= Medicine.reorder_level,
    ).count()
    expiring_soon = Medicine.query.filter(
        Medicine.is_active.is_(True),
        Medicine.expiry_date >= today,
        Medicine.expiry_date <= soon,
    ).count()
    expired = Medicine.query.filter(
        Medicine.is_active.is_(True),
        Medicine.expiry_date < today,
    ).count()
    return {"low_stock": low_stock, "expiring_soon": expiring_soon, "expired": expired}


def _validate_medicine_fields(data: dict, *, existing_id: int | None = None) -> dict:
    sku = clean_str(data.get("sku")).upper()
    name = clean_str(data.get("name"))
    batch_number = clean_str(data.get("batch_number"))
    expiry_date = parse_date(data.get("expiry_date"))

    if len(sku) < 3:
        raise PharmacyError("SKU code must be at least 3 characters.")
    dup = Medicine.query.filter(Medicine.sku == sku)
    if existing_id is not None:
        dup = dup.filter(Medicine.id != existing_id)
    if dup.first() is not None:
        raise PharmacyError(f"SKU '{sku}' is already assigned to another medicine.")

    if len(name) < 2:
        raise PharmacyError("Medicine name is required.")
    if len(batch_number) < 2:
        raise PharmacyError("Batch number is required.")
    if expiry_date is None:
        raise PharmacyError("Please provide a valid expiry date (YYYY-MM-DD).")

    try:
        unit_price = Decimal(str(data.get("unit_price") or "0")).quantize(Decimal("0.01"))
        if unit_price < 0:
            raise PharmacyError("Unit price cannot be negative.")
    except (InvalidOperation, ValueError):
        raise PharmacyError("Unit price must be a valid monetary amount.")

    try:
        reorder_level = int(data.get("reorder_level") or 20)
        if reorder_level < 0:
            raise PharmacyError("Reorder level cannot be negative.")
    except (TypeError, ValueError):
        raise PharmacyError("Reorder level must be a whole number.")

    return {
        "sku": sku,
        "name": name,
        "generic_name": clean_str(data.get("generic_name")) or None,
        "category": clean_str(data.get("category")) or None,
        "manufacturer": clean_str(data.get("manufacturer")) or None,
        "dosage_form": clean_str(data.get("dosage_form")) or None,
        "unit_price": unit_price,
        "reorder_level": reorder_level,
        "batch_number": batch_number,
        "expiry_date": expiry_date,
    }


def create_medicine(data: dict, *, actor_user: User, ip_address: str | None = None) -> Medicine:
    fields = _validate_medicine_fields(data)
    try:
        initial_stock = int(data.get("stock_quantity") or 0)
        if initial_stock < 0:
            raise PharmacyError("Initial stock quantity cannot be negative.")
    except (TypeError, ValueError):
        raise PharmacyError("Initial stock quantity must be a whole number.")

    try:
        med = Medicine(**fields, stock_quantity=initial_stock, is_active=True)
        db.session.add(med)
        db.session.flush()

        if initial_stock > 0:
            db.session.add(
                StockTransaction(
                    medicine_id=med.id,
                    transaction_type="purchase",
                    quantity_change=initial_stock,
                    reference_type="medicines",
                    reference_id=med.id,
                    performed_by_user_id=actor_user.id,
                    notes="Initial inventory stock",
                )
            )
        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="MEDICINE_CREATED",
                entity_type="medicines",
                entity_id=med.id,
                details_json={"sku": med.sku, "stock_quantity": initial_stock},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return med
    except Exception:
        db.session.rollback()
        raise


def update_medicine(
    med: Medicine,
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Medicine:
    fields = _validate_medicine_fields(data, existing_id=med.id)
    for key, val in fields.items():
        setattr(med, key, val)
    med.is_active = bool(data.get("is_active", True))

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="MEDICINE_UPDATED",
            entity_type="medicines",
            entity_id=med.id,
            details_json={"sku": med.sku, "is_active": med.is_active},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return med


def adjust_stock(
    medicine_id: int,
    *,
    transaction_type: str,
    quantity: int,
    notes: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Medicine:
    """Atomically adjust medicine stock and record an immutable StockTransaction."""
    if transaction_type not in STOCK_TX_TYPES:
        raise PharmacyError("Invalid stock transaction type.")
    if quantity <= 0 and transaction_type != "adjustment":
        raise PharmacyError("Quantity must be greater than zero.")
    if quantity == 0:
        raise PharmacyError("Quantity change cannot be zero.")

    try:
        med = Medicine.query.filter_by(id=medicine_id).with_for_update().first()
        if med is None:
            raise PharmacyError("Medicine not found.")

        if transaction_type in {"purchase", "return"}:
            delta = abs(quantity)
        elif transaction_type == "expired_writeoff":
            delta = -abs(quantity)
        else:
            delta = quantity

        new_stock = med.stock_quantity + delta
        if new_stock < 0:
            raise PharmacyError(
                f"Insufficient stock for {med.name}. Available: {med.stock_quantity}, requested reduction: {abs(delta)}."
            )

        med.stock_quantity = new_stock
        db.session.add(
            StockTransaction(
                medicine_id=med.id,
                transaction_type=transaction_type,
                quantity_change=delta,
                reference_type="medicines",
                reference_id=med.id,
                performed_by_user_id=actor_user.id,
                notes=clean_str(notes) or f"Manual {transaction_type}",
            )
        )
        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="STOCK_ADJUSTED",
                entity_type="medicines",
                entity_id=med.id,
                details_json={"type": transaction_type, "delta": delta, "new_stock": new_stock},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return med
    except Exception:
        db.session.rollback()
        raise


def list_prescriptions(*, actor_user: User, status_filter: str = "") -> list[Prescription]:
    query = Prescription.query
    if actor_user.role == "patient":
        pat = actor_user.patient_profile
        if pat is None:
            return []
        query = query.filter(Prescription.patient_id == pat.id)
    elif actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None:
            return []
        query = query.filter(Prescription.doctor_id == doc.id)

    if status_filter in {"pending", "dispensed", "partially_dispensed", "cancelled"}:
        query = query.filter(Prescription.status == status_filter)

    return query.order_by(Prescription.created_at.desc()).all()


def create_prescription(
    consultation: Consultation,
    *,
    items_data: list[dict],
    notes: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Prescription:
    """Create a multi-item prescription linked to a clinical consultation."""
    if actor_user.role not in {"admin", "doctor"}:
        raise PharmacyError("Only doctors or admins can issue prescriptions.")
    if actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None or doc.id != consultation.doctor_id:
            raise PharmacyError("You can only issue prescriptions for your own consultations.")

    if not items_data:
        raise PharmacyError("Please add at least one medicine to the prescription.")

    validated_items: list[dict] = []
    for row in items_data:
        try:
            med_id = int(row.get("medicine_id") or 0)
            duration_days = int(row.get("duration_days") or 0)
            qty = int(row.get("quantity_prescribed") or 0)
        except (TypeError, ValueError):
            raise PharmacyError("Medicine, duration days, and quantity must be valid numbers.")

        med = db.session.get(Medicine, med_id)
        if med is None or not med.is_active:
            raise PharmacyError("One of the selected medicines is unavailable.")
        dosage = clean_str(row.get("dosage"))
        frequency = clean_str(row.get("frequency"))
        if not dosage or not frequency:
            raise PharmacyError(f"Dosage and frequency are required for {med.name}.")
        if duration_days <= 0 or qty <= 0:
            raise PharmacyError(f"Duration and quantity must be positive for {med.name}.")

        validated_items.append(
            {
                "medicine_id": med.id,
                "dosage": dosage,
                "frequency": frequency,
                "duration_days": duration_days,
                "quantity_prescribed": qty,
                "instructions": clean_str(row.get("instructions")) or None,
            }
        )

    try:
        rx = Prescription(
            consultation_id=consultation.id,
            patient_id=consultation.patient_id,
            doctor_id=consultation.doctor_id,
            status="pending",
            notes=clean_str(notes) or None,
        )
        db.session.add(rx)
        db.session.flush()

        for item in validated_items:
            db.session.add(PrescriptionItem(prescription_id=rx.id, **item))

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="PRESCRIPTION_CREATED",
                entity_type="prescriptions",
                entity_id=rx.id,
                details_json={"consultation_id": consultation.id, "items": len(validated_items)},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return rx
    except Exception:
        db.session.rollback()
        raise


def dispense_prescription(
    prescription_id: int,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Prescription:
    """Atomically lock medicines, validate expiry/stock, decrement inventory, and mark dispensed."""
    if actor_user.role not in {"admin", "receptionist"}:
        raise PharmacyError("Only admins or receptionists can dispense prescriptions.")

    try:
        rx = Prescription.query.filter_by(id=prescription_id).with_for_update().first()
        if rx is None:
            raise PharmacyError("Prescription not found.")
        if rx.status != "pending":
            raise PharmacyError(f"Prescription is already '{rx.status}' and cannot be dispensed again.")
        if not rx.items:
            raise PharmacyError("Prescription contains no medicine items.")

        today = date.today()
        med_ids = sorted({item.medicine_id for item in rx.items})
        locked_meds = {
            m.id: m
            for m in Medicine.query.filter(Medicine.id.in_(med_ids)).with_for_update().all()
        }

        for item in rx.items:
            med = locked_meds.get(item.medicine_id)
            if med is None or not med.is_active:
                raise PharmacyError("A prescribed medicine is inactive or missing.")
            if med.expiry_date < today:
                raise PharmacyError(
                    f"Cannot dispense {med.name} (Batch {med.batch_number}): expired on {med.expiry_date}."
                )
            if med.stock_quantity < item.quantity_prescribed:
                raise PharmacyError(
                    f"Insufficient stock for {med.name}: available {med.stock_quantity}, "
                    f"prescribed {item.quantity_prescribed}."
                )

        for item in rx.items:
            med = locked_meds[item.medicine_id]
            med.stock_quantity -= item.quantity_prescribed
            item.quantity_dispensed = item.quantity_prescribed
            db.session.add(
                StockTransaction(
                    medicine_id=med.id,
                    transaction_type="dispense",
                    quantity_change=-item.quantity_prescribed,
                    reference_type="prescriptions",
                    reference_id=rx.id,
                    performed_by_user_id=actor_user.id,
                    notes=f"Dispensed for Prescription #{rx.id}",
                )
            )

        rx.status = "dispensed"
        rx.dispensed_by_user_id = actor_user.id
        rx.dispensed_at = datetime.utcnow()

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="PRESCRIPTION_DISPENSED",
                entity_type="prescriptions",
                entity_id=rx.id,
                details_json={"patient_id": rx.patient_id},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return rx
    except Exception:
        db.session.rollback()
        raise


def cancel_prescription(
    rx: Prescription,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Prescription:
    if rx.status != "pending":
        raise PharmacyError("Only pending prescriptions can be cancelled.")
    if actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None or doc.id != rx.doctor_id:
            raise PharmacyError("Doctors can only cancel their own prescriptions.")
    elif actor_user.role not in {"admin", "receptionist"}:
        raise PharmacyError("Insufficient permissions to cancel prescriptions.")

    rx.status = "cancelled"
    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="PRESCRIPTION_CANCELLED",
            entity_type="prescriptions",
            entity_id=rx.id,
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return rx
