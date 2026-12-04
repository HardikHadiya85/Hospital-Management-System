"""SQLAlchemy models for itemized invoices and multi-method payments."""

from sqlalchemy.dialects.mysql import BIGINT, ENUM, INTEGER

from extensions import db


class Invoice(db.Model):
    __tablename__ = "invoices"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    invoice_number = db.Column(db.String(30), unique=True, nullable=False)
    patient_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False,
    )
    appointment_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subtotal = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    discount_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    amount_paid = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    status = db.Column(
        ENUM("unpaid", "partial", "paid", "void", name="invoice_statuses"),
        nullable=False,
        default="unpaid",
    )
    due_date = db.Column(db.Date, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    patient = db.relationship("Patient", backref=db.backref("invoices", lazy="dynamic"))
    appointment = db.relationship("Appointment", backref=db.backref("invoices", lazy="dynamic"))
    created_by_user = db.relationship("User", foreign_keys=[created_by_user_id])
    items = db.relationship(
        "InvoiceItem",
        back_populates="invoice",
        cascade="all, delete-orphan",
    )
    payments = db.relationship(
        "Payment",
        back_populates="invoice",
        order_by="Payment.payment_date.desc()",
    )

    @property
    def balance_due(self):
        return max(self.total_amount - self.amount_paid, 0)


class InvoiceItem(db.Model):
    __tablename__ = "invoice_items"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    invoice_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_type = db.Column(
        ENUM("consultation", "medicine", "lab", "procedure", "other", name="invoice_item_types"),
        nullable=False,
    )
    reference_id = db.Column(BIGINT(unsigned=True), nullable=True)
    description = db.Column(db.String(255), nullable=False)
    quantity = db.Column(INTEGER(unsigned=True), nullable=False, default=1)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    line_total = db.Column(db.Numeric(10, 2), nullable=False)

    invoice = db.relationship("Invoice", back_populates="items")


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    payment_reference = db.Column(db.String(40), unique=True, nullable=False)
    invoice_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    received_by_user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_method = db.Column(
        ENUM(
            "cash",
            "card",
            "upi",
            "bank_transfer",
            "insurance",
            name="payment_methods",
        ),
        nullable=False,
    )
    payment_date = db.Column(db.DateTime, nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)

    invoice = db.relationship("Invoice", back_populates="payments")
    received_by_user = db.relationship("User")
