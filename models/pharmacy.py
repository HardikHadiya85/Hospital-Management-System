"""SQLAlchemy models for pharmacy medicine inventory, prescriptions, and stock audit trail."""

from sqlalchemy.dialects.mysql import BIGINT, ENUM, INTEGER, SMALLINT

from extensions import db


class Medicine(db.Model):
    __tablename__ = "medicines"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    sku = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False, index=True)
    generic_name = db.Column(db.String(150), nullable=True)
    category = db.Column(db.String(80), nullable=True)
    manufacturer = db.Column(db.String(120), nullable=True)
    dosage_form = db.Column(db.String(60), nullable=True)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    stock_quantity = db.Column(db.Integer, nullable=False, default=0)
    reorder_level = db.Column(db.Integer, nullable=False, default=20)
    batch_number = db.Column(db.String(60), nullable=False)
    expiry_date = db.Column(db.Date, nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )


class Prescription(db.Model):
    __tablename__ = "prescriptions"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    consultation_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    patient_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False,
    )
    doctor_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("doctors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status = db.Column(
        ENUM(
            "pending",
            "dispensed",
            "partially_dispensed",
            "cancelled",
            name="prescription_statuses",
        ),
        nullable=False,
        default="pending",
    )
    notes = db.Column(db.Text, nullable=True)
    dispensed_by_user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    dispensed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)

    consultation = db.relationship(
        "Consultation",
        backref=db.backref("prescriptions", lazy="dynamic"),
    )
    patient = db.relationship("Patient")
    doctor = db.relationship("Doctor")
    dispensed_by_user = db.relationship("User", foreign_keys=[dispensed_by_user_id])
    items = db.relationship(
        "PrescriptionItem",
        back_populates="prescription",
        cascade="all, delete-orphan",
    )


class PrescriptionItem(db.Model):
    __tablename__ = "prescription_items"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    prescription_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("prescriptions.id", ondelete="CASCADE"),
        nullable=False,
    )
    medicine_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dosage = db.Column(db.String(80), nullable=False)
    frequency = db.Column(db.String(80), nullable=False)
    duration_days = db.Column(SMALLINT(unsigned=True), nullable=False)
    quantity_prescribed = db.Column(INTEGER(unsigned=True), nullable=False)
    quantity_dispensed = db.Column(INTEGER(unsigned=True), nullable=False, default=0)
    instructions = db.Column(db.String(255), nullable=True)

    prescription = db.relationship("Prescription", back_populates="items")
    medicine = db.relationship("Medicine")


class StockTransaction(db.Model):
    __tablename__ = "stock_transactions"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    medicine_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transaction_type = db.Column(
        ENUM(
            "purchase",
            "dispense",
            "adjustment",
            "expired_writeoff",
            "return",
            name="stock_tx_types",
        ),
        nullable=False,
    )
    quantity_change = db.Column(db.Integer, nullable=False)
    reference_type = db.Column(db.String(40), nullable=True)
    reference_id = db.Column(BIGINT(unsigned=True), nullable=True)
    performed_by_user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)

    medicine = db.relationship("Medicine")
    performed_by_user = db.relationship("User")
