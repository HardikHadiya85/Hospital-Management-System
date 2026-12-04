"""SQLAlchemy models for departments, doctors, schedules, and patients."""

from sqlalchemy.dialects.mysql import BIGINT, ENUM, INTEGER, SMALLINT, TINYINT

from extensions import db


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(INTEGER(unsigned=True), primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)

    doctors = db.relationship("Doctor", back_populates="department", lazy="dynamic")


class Doctor(db.Model):
    __tablename__ = "doctors"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    department_id = db.Column(
        INTEGER(unsigned=True),
        db.ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    license_number = db.Column(db.String(60), unique=True, nullable=False)
    specialization = db.Column(db.String(120), nullable=False)
    qualification = db.Column(db.String(150), nullable=True)
    experience_years = db.Column(TINYINT(unsigned=True), nullable=False, default=0)
    consultation_fee = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    status = db.Column(
        ENUM("available", "on_leave", "inactive", name="doctor_status"),
        nullable=False,
        default="available",
    )
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    user = db.relationship("User", back_populates="doctor_profile")
    department = db.relationship("Department", back_populates="doctors")
    schedules = db.relationship(
        "DoctorSchedule",
        back_populates="doctor",
        cascade="all, delete-orphan",
    )


class DoctorSchedule(db.Model):
    __tablename__ = "doctor_schedules"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    doctor_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("doctors.id", ondelete="CASCADE"),
        nullable=False,
    )
    day_of_week = db.Column(TINYINT(unsigned=True), nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    slot_duration_mins = db.Column(SMALLINT(unsigned=True), nullable=False, default=20)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    doctor = db.relationship("Doctor", back_populates="schedules")


class Patient(db.Model):
    __tablename__ = "patients"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    mrn = db.Column(db.String(30), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(150), nullable=False, index=True)
    phone = db.Column(db.String(25), nullable=False, index=True)
    email = db.Column(db.String(190), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(
        ENUM("male", "female", "other", name="patient_gender"),
        nullable=False,
    )
    blood_group = db.Column(
        ENUM("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "Unknown", name="blood_groups"),
        nullable=False,
        default="Unknown",
    )
    address = db.Column(db.Text, nullable=True)
    emergency_contact_name = db.Column(db.String(150), nullable=True)
    emergency_contact_phone = db.Column(db.String(25), nullable=True)
    allergies = db.Column(db.Text, nullable=True)
    medical_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    user = db.relationship("User", back_populates="patient_profile")
