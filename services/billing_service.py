"""Itemized billing, invoice calculation, and payment settlement service."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import or_

from extensions import db
from models import Appointment, AuditLog, Invoice, InvoiceItem, Patient, Payment, User
from utils.validators import clean_str, parse_date

INVOICE_STATUSES = ("unpaid", "partial", "paid", "void")
INVOICE_ITEM_TYPES = ("consultation", "medicine", "lab", "procedure", "other")
PAYMENT_METHODS = ("cash", "card", "upi", "bank_transfer", "insurance")


class BillingError(Exception):
    """Domain validation error for invoices and payments."""


def _to_decimal(value, label: str) -> Decimal:
    try:
        return Decimal(str(value or "0")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise BillingError(f"{label} must be a valid monetary amount.")


def list_invoices(
    *,
    actor_user: User,
    status_filter: str = "",
    search: str = "",
) -> list[Invoice]:
    query = Invoice.query.join(Patient)

    if actor_user.role == "patient":
        pat = actor_user.patient_profile
        if pat is None:
            return []
        query = query.filter(Invoice.patient_id == pat.id)

    if status_filter in INVOICE_STATUSES:
        query = query.filter(Invoice.status == status_filter)

    term = clean_str(search)
    if term:
        like = f"%{term}%"
        query = query.filter(
            or_(
                Invoice.invoice_number.ilike(like),
                Patient.full_name.ilike(like),
                Patient.mrn.ilike(like),
            )
        )

    return query.order_by(Invoice.created_at.desc(), Invoice.id.desc()).all()


def get_appointment_charge_items(appointment: Appointment) -> list[dict]:
    """Build suggested invoice line items from an appointment and dispensed prescriptions."""
    items = [
        {
            "item_type": "consultation",
            "reference_id": appointment.id,
            "description": f"Consultation — {appointment.doctor.user.full_name} ({appointment.appointment_code})",
            "quantity": 1,
            "unit_price": f"{appointment.doctor.consultation_fee:.2f}",
        }
    ]
    if appointment.consultation:
        for rx in appointment.consultation.prescriptions:
            if rx.status in {"dispensed", "partially_dispensed"}:
                for rx_item in rx.items:
                    qty = rx_item.quantity_dispensed or rx_item.quantity_prescribed
                    if qty > 0:
                        items.append(
                            {
                                "item_type": "medicine",
                                "reference_id": rx_item.medicine_id,
                                "description": f"{rx_item.medicine.name} ({rx_item.dosage})",
                                "quantity": qty,
                                "unit_price": f"{rx_item.medicine.unit_price:.2f}",
                            }
                        )
    return items


def create_invoice(
    *,
    patient_id: int,
    appointment_id: int | None,
    items_data: list[dict],
    discount_amount_str: str,
    tax_amount_str: str,
    due_date_str: str,
    notes: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Invoice:
    if actor_user.role not in {"admin", "receptionist"}:
        raise BillingError("Only admins or receptionists can generate invoices.")

    patient = db.session.get(Patient, patient_id)
    if patient is None:
        raise BillingError("Selected patient was not found.")

    if appointment_id:
        appt = db.session.get(Appointment, appointment_id)
        if appt is None or appt.patient_id != patient.id:
            raise BillingError("Selected appointment does not match this patient.")

    if not items_data:
        raise BillingError("Please add at least one billable item to the invoice.")

    parsed_items: list[dict] = []
    subtotal = Decimal("0.00")
    for row in items_data:
        item_type = clean_str(row.get("item_type")) or "other"
        if item_type not in INVOICE_ITEM_TYPES:
            item_type = "other"
        desc = clean_str(row.get("description"))
        if len(desc) < 2:
            raise BillingError("Each invoice line item requires a description.")

        try:
            qty = int(row.get("quantity") or 0)
            if qty <= 0:
                raise BillingError(f"Quantity must be positive for '{desc}'.")
        except (TypeError, ValueError):
            raise BillingError(f"Invalid quantity for '{desc}'.")

        unit_price = _to_decimal(row.get("unit_price"), f"Unit price for '{desc}'")
        if unit_price < 0:
            raise BillingError(f"Unit price cannot be negative for '{desc}'.")

        line_total = (unit_price * qty).quantize(Decimal("0.01"))
        subtotal += line_total

        ref_id = row.get("reference_id")
        try:
            ref_id_int = int(ref_id) if ref_id else None
        except (TypeError, ValueError):
            ref_id_int = None

        parsed_items.append(
            {
                "item_type": item_type,
                "reference_id": ref_id_int,
                "description": desc,
                "quantity": qty,
                "unit_price": unit_price,
                "line_total": line_total,
            }
        )

    discount = _to_decimal(discount_amount_str, "Discount amount")
    tax = _to_decimal(tax_amount_str, "Tax amount")
    if discount < 0 or tax < 0:
        raise BillingError("Discount and tax amounts cannot be negative.")
    if discount > subtotal:
        raise BillingError("Discount cannot exceed the invoice subtotal.")

    total_amount = (subtotal - discount + tax).quantize(Decimal("0.01"))
    due_date = parse_date(due_date_str) if clean_str(due_date_str) else None

    try:
        invoice = Invoice(
            invoice_number=f"TMP-{uuid4().hex[:12]}",
            patient_id=patient.id,
            appointment_id=appointment_id or None,
            created_by_user_id=actor_user.id,
            subtotal=subtotal,
            discount_amount=discount,
            tax_amount=tax,
            total_amount=total_amount,
            amount_paid=Decimal("0.00"),
            status="paid" if total_amount == Decimal("0.00") else "unpaid",
            due_date=due_date,
            notes=clean_str(notes) or None,
        )
        db.session.add(invoice)
        db.session.flush()

        now = datetime.utcnow()
        invoice.invoice_number = f"INV-{now.strftime('%Y%m')}-{invoice.id:04d}"

        for item in parsed_items:
            db.session.add(InvoiceItem(invoice_id=invoice.id, **item))

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="INVOICE_CREATED",
                entity_type="invoices",
                entity_id=invoice.id,
                details_json={"invoice_number": invoice.invoice_number, "total": float(total_amount)},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return invoice
    except Exception:
        db.session.rollback()
        raise


def record_payment(
    invoice_id: int,
    *,
    amount_str: str,
    payment_method: str,
    notes: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Payment:
    if actor_user.role not in {"admin", "receptionist"}:
        raise BillingError("Only admins or receptionists can record payments.")
    if payment_method not in PAYMENT_METHODS:
        raise BillingError("Please select a valid payment method.")

    amount = _to_decimal(amount_str, "Payment amount")
    if amount <= Decimal("0.00"):
        raise BillingError("Payment amount must be greater than zero.")

    try:
        invoice = Invoice.query.filter_by(id=invoice_id).with_for_update().first()
        if invoice is None:
            raise BillingError("Invoice not found.")
        if invoice.status == "void":
            raise BillingError("Cannot record payment for a voided invoice.")
        if invoice.status == "paid":
            raise BillingError("This invoice is already paid in full.")

        balance_due = (invoice.total_amount - invoice.amount_paid).quantize(Decimal("0.01"))
        if amount > balance_due:
            raise BillingError(f"Payment exceeds remaining balance (${balance_due:.2f}).")

        now = datetime.utcnow()
        payment = Payment(
            payment_reference=f"TMP-{uuid4().hex[:12]}",
            invoice_id=invoice.id,
            received_by_user_id=actor_user.id,
            amount=amount,
            payment_method=payment_method,
            payment_date=now,
            notes=clean_str(notes) or None,
        )
        db.session.add(payment)
        db.session.flush()
        payment.payment_reference = f"PAY-{now.strftime('%Y%m%d')}-{payment.id:04d}"

        invoice.amount_paid = (invoice.amount_paid + amount).quantize(Decimal("0.01"))
        invoice.status = "paid" if invoice.amount_paid >= invoice.total_amount else "partial"

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="PAYMENT_RECORDED",
                entity_type="payments",
                entity_id=payment.id,
                details_json={
                    "invoice_number": invoice.invoice_number,
                    "amount": float(amount),
                    "method": payment_method,
                },
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return payment
    except Exception:
        db.session.rollback()
        raise


def void_invoice(
    invoice_id: int,
    *,
    reason: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Invoice:
    if actor_user.role != "admin":
        raise BillingError("Only administrators can void invoices.")

    invoice = db.session.get(Invoice, invoice_id)
    if invoice is None:
        raise BillingError("Invoice not found.")
    if invoice.status == "void":
        raise BillingError("Invoice is already void.")
    if invoice.amount_paid > Decimal("0.00"):
        raise BillingError("Cannot void an invoice that already has recorded payments.")

    invoice.status = "void"
    note_suffix = f" [VOID: {clean_str(reason) or 'Voided by admin'}]"
    invoice.notes = ((invoice.notes or "") + note_suffix).strip()

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="INVOICE_VOIDED",
            entity_type="invoices",
            entity_id=invoice.id,
            details_json={"invoice_number": invoice.invoice_number},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return invoice
