"""SQLAlchemy models for appointments and clinical consultations."""

from sqlalchemy.dialects.mysql import BIGINT, ENUM, INTEGER, SMALLINT

from extensions import db


class Appointment(db.Model):
    __tablename__ = "appointments"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    appointment_code = db.Column(db.String(30), unique=True, nullable=False)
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
    booked_by_user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    appointment_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    token_number = db.Column(INTEGER(unsigned=True), nullable=True)
    reason = db.Column(db.String(255), nullable=True)
    status = db.Column(
        ENUM(
            "scheduled",
            "checked_in",
            "in_progress",
            "completed",
            "cancelled",
            "no_show",
            name="appointment_statuses",
        ),
        nullable=False,
        default="scheduled",
    )
    cancellation_reason = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    patient = db.relationship("Patient", backref=db.backref("appointments", lazy="dynamic"))
    doctor = db.relationship("Doctor", backref=db.backref("appointments", lazy="dynamic"))
    booked_by_user = db.relationship("User", foreign_keys=[booked_by_user_id])
    consultation = db.relationship(
        "Consultation",
        back_populates="appointment",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Consultation(db.Model):
    __tablename__ = "consultations"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    appointment_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("appointments.id", ondelete="CASCADE"),
        unique=True,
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
    vitals_bp = db.Column(db.String(20), nullable=True)
    vitals_temp = db.Column(db.Numeric(4, 1), nullable=True)
    vitals_pulse = db.Column(SMALLINT(unsigned=True), nullable=True)
    vitals_weight = db.Column(db.Numeric(5, 2), nullable=True)
    symptoms = db.Column(db.Text, nullable=True)
    diagnosis = db.Column(db.Text, nullable=False)
    treatment_notes = db.Column(db.Text, nullable=True)
    follow_up_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    appointment = db.relationship("Appointment", back_populates="consultation")
    patient = db.relationship("Patient", backref=db.backref("consultations", lazy="dynamic"))
    doctor = db.relationship("Doctor", backref=db.backref("consultations", lazy="dynamic"))
