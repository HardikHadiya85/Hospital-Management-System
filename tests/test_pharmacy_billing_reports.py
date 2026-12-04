"""Tests for Pharmacy inventory/dispensing, Billing/Payments, Reports, and RBAC."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from extensions import db
from services import billing_service, pharmacy_service, report_service
from services.billing_service import BillingError
from services.pharmacy_service import PharmacyError


def test_dispense_prescription_decrements_stock_atomically(app, monkeypatch):
    med = SimpleNamespace(
        id=1,
        name="Paracetamol 500mg",
        batch_number="B-01",
        expiry_date=date.today() + timedelta(days=90),
        stock_quantity=50,
        is_active=True,
    )
    rx_item = SimpleNamespace(medicine_id=1, quantity_prescribed=10, quantity_dispensed=0)
    rx = SimpleNamespace(
        id=10,
        patient_id=100,
        status="pending",
        items=[rx_item],
        dispensed_by_user_id=None,
        dispensed_at=None,
    )

    class FakeRxQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return rx

    class FakeMedQuery:
        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [med]

    added = []
    actor = SimpleNamespace(id=3, role="receptionist")

    with app.app_context():
        monkeypatch.setattr(pharmacy_service.Prescription, "query", FakeRxQuery())
        monkeypatch.setattr(pharmacy_service.Medicine, "query", FakeMedQuery())
        monkeypatch.setattr(db.session, "add", added.append)
        monkeypatch.setattr(db.session, "commit", lambda: None)
        monkeypatch.setattr(db.session, "rollback", lambda: None)

        result = pharmacy_service.dispense_prescription(10, actor_user=actor)

    assert result.status == "dispensed"
    assert med.stock_quantity == 40
    assert rx_item.quantity_dispensed == 10
    assert any(obj.__class__.__name__ == "StockTransaction" and obj.quantity_change == -10 for obj in added)


def test_dispense_rejects_insufficient_stock_and_expired_medicine(app, monkeypatch):
    med_low = SimpleNamespace(
        id=1,
        name="Amoxicillin 500mg",
        batch_number="B-02",
        expiry_date=date.today() + timedelta(days=30),
        stock_quantity=4,
        is_active=True,
    )
    rx = SimpleNamespace(
        id=11,
        patient_id=100,
        status="pending",
        items=[SimpleNamespace(medicine_id=1, quantity_prescribed=10, quantity_dispensed=0)],
    )

    class FakeRxQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return rx

    class FakeMedQuery:
        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [med_low]

    actor = SimpleNamespace(id=3, role="receptionist")

    with app.app_context():
        monkeypatch.setattr(pharmacy_service.Prescription, "query", FakeRxQuery())
        monkeypatch.setattr(pharmacy_service.Medicine, "query", FakeMedQuery())
        monkeypatch.setattr(db.session, "rollback", lambda: None)

        with pytest.raises(PharmacyError, match="Insufficient stock"):
            pharmacy_service.dispense_prescription(11, actor_user=actor)

        med_low.stock_quantity = 50
        med_low.expiry_date = date.today() - timedelta(days=1)
        with pytest.raises(PharmacyError, match="expired"):
            pharmacy_service.dispense_prescription(11, actor_user=actor)


def test_billing_payment_partial_full_and_overpayment_guard(app, monkeypatch):
    invoice = SimpleNamespace(
        id=7,
        invoice_number="INV-202612-0007",
        total_amount=Decimal("200.00"),
        amount_paid=Decimal("0.00"),
        status="unpaid",
    )

    class FakeInvoiceQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return invoice

    actor = SimpleNamespace(id=3, role="receptionist")

    def fake_flush():
        return None

    with app.app_context():
        monkeypatch.setattr(billing_service.Invoice, "query", FakeInvoiceQuery())
        monkeypatch.setattr(db.session, "add", lambda obj: setattr(obj, "id", 1) if hasattr(obj, "payment_reference") else None)
        monkeypatch.setattr(db.session, "flush", fake_flush)
        monkeypatch.setattr(db.session, "commit", lambda: None)
        monkeypatch.setattr(db.session, "rollback", lambda: None)

        with pytest.raises(BillingError, match="exceeds remaining balance"):
            billing_service.record_payment(7, amount_str="250.00", payment_method="cash", notes="", actor_user=actor)

        billing_service.record_payment(7, amount_str="75.00", payment_method="card", notes="Part 1", actor_user=actor)
        assert invoice.amount_paid == Decimal("75.00")
        assert invoice.status == "partial"

        billing_service.record_payment(7, amount_str="125.00", payment_method="upi", notes="Final", actor_user=actor)
        assert invoice.amount_paid == Decimal("200.00")
        assert invoice.status == "paid"


def test_pharmacy_billing_reports_rbac(client, monkeypatch):
    users = {
        2: SimpleNamespace(
            id=2,
            email="doc@hms.local",
            full_name="Dr. Vance",
            phone="555",
            role="doctor",
            is_active=True,
            last_login_at=None,
            doctor_profile=SimpleNamespace(id=10),
            patient_profile=None,
        ),
        4: SimpleNamespace(
            id=4,
            email="pat@hms.local",
            full_name="Liam",
            phone="555",
            role="patient",
            is_active=True,
            last_login_at=None,
            doctor_profile=None,
            patient_profile=SimpleNamespace(id=100),
        ),
    }
    invoices = {
        1: SimpleNamespace(
            id=1,
            invoice_number="INV-202612-0001",
            patient_id=100,
            subtotal=Decimal("150.00"),
            discount_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("150.00"),
            amount_paid=Decimal("150.00"),
            balance_due=Decimal("0.00"),
            status="paid",
            due_date=None,
            created_at=datetime.utcnow(),
            patient=SimpleNamespace(full_name="Liam", mrn="HMS-P-00001", phone="555"),
            appointment=None,
            items=[],
            payments=[],
        ),
        2: SimpleNamespace(
            id=2,
            invoice_number="INV-202612-0002",
            patient_id=999,
            subtotal=Decimal("100.00"),
            discount_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("100.00"),
            amount_paid=Decimal("0.00"),
            balance_due=Decimal("100.00"),
            status="unpaid",
            due_date=None,
            created_at=datetime.utcnow(),
            patient=SimpleNamespace(full_name="Other", mrn="HMS-P-00999", phone="555"),
            appointment=None,
            items=[],
            payments=[],
        ),
    }

    def fake_get(model, pk):
        if model.__name__ == "User":
            return users.get(pk)
        if model.__name__ == "Invoice":
            return invoices.get(pk)
        return None

    monkeypatch.setattr(db.session, "get", fake_get)

    # Patient blocked from pharmacy inventory, invoice creation, reports, audit logs, and other patient's invoice
    with client.session_transaction() as sess:
        sess["user_id"] = 4
    assert client.get("/pharmacy/").status_code == 403
    assert client.get("/billing/new").status_code == 403
    assert client.get("/reports/").status_code == 403
    assert client.get("/reports/audit-logs").status_code == 403
    assert client.get("/billing/2").status_code == 403
    assert client.get("/billing/1").status_code == 200
    assert client.get("/billing/1/receipt").status_code == 200

    # Doctor blocked from admin audit logs and revenue CSV export
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get("/reports/audit-logs").status_code == 403
    assert client.get("/reports/export/revenue").status_code == 403


def test_inventory_csv_export(app, monkeypatch):
    meds = [
        SimpleNamespace(
            sku="MED-001",
            name="Paracetamol",
            category="Analgesic",
            batch_number="B-1",
            expiry_date=date(2028, 6, 30),
            stock_quantity=100,
            reorder_level=20,
            unit_price=Decimal("1.50"),
        )
    ]

    class FakeMedQuery:
        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def all(self):
            return meds

    with app.app_context():
        monkeypatch.setattr(report_service.Medicine, "query", FakeMedQuery())
        csv_text, filename = report_service.export_csv("inventory", date.today(), date.today())

    assert "MED-001,Paracetamol,Analgesic,B-1,2028-06-30,100,20,1.50,150.00" in csv_text
    assert filename.startswith("pharmacy_inventory_")
