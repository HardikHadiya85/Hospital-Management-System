"""Patient registry, search, profile, and ownership-safe update service."""

from datetime import date
from uuid import uuid4

from flask import current_app
from sqlalchemy import or_

from extensions import db
from models import Appointment, AuditLog, Patient, User
from utils.security import hash_password, validate_password_strength
from utils.validators import clean_str, is_valid_email, is_valid_phone, parse_date

BLOOD_GROUPS = ("Unknown", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
GENDERS = ("male", "female", "other")


class PatientError(Exception):
    """Domain validation error for patient operations."""


def list_patients(search: str = "", page: int = 1, per_page: int = 15):
    """Return paginated patients matching optional name, MRN, or phone query."""
    query = Patient.query
    term = clean_str(search)
    if term:
        like_term = f"%{term}%"
        query = query.filter(
            or_(
                Patient.full_name.ilike(like_term),
                Patient.mrn.ilike(like_term),
                Patient.phone.ilike(like_term),
            )
        )
    return query.order_by(Patient.created_at.desc(), Patient.id.desc()).paginate(
        page=max(1, page),
        per_page=per_page,
        error_out=False,
    )


def create_patient(
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Patient:
    """Register a new patient (optionally creating a portal login account)."""
    full_name = clean_str(data.get("full_name"))
    phone = clean_str(data.get("phone"))
    email = clean_str(data.get("email")).lower() or None
    dob = parse_date(data.get("date_of_birth"))
    gender = clean_str(data.get("gender")).lower()
    blood_group = clean_str(data.get("blood_group")) or "Unknown"
    address = clean_str(data.get("address")) or None
    emergency_name = clean_str(data.get("emergency_contact_name")) or None
    emergency_phone = clean_str(data.get("emergency_contact_phone")) or None
    allergies = clean_str(data.get("allergies")) or None
    medical_notes = clean_str(data.get("medical_notes")) or None

    create_portal = bool(data.get("create_portal_account"))
    portal_password = data.get("portal_password") or ""

    if len(full_name) < 2:
        raise PatientError("Patient full name is required.")
    if not is_valid_phone(phone):
        raise PatientError("Please provide a valid phone number.")
    if email and not is_valid_email(email):
        raise PatientError("Please provide a valid email address.")
    if dob is None or dob >= date.today():
        raise PatientError("Please provide a valid date of birth in the past.")
    if gender not in GENDERS:
        raise PatientError("Please select a valid gender.")
    if blood_group not in BLOOD_GROUPS:
        blood_group = "Unknown"
    if emergency_phone and not is_valid_phone(emergency_phone):
        raise PatientError("Please provide a valid emergency contact phone number.")

    if create_portal:
        if not email:
            raise PatientError("Email address is required when creating a portal account.")
        if User.query.filter_by(email=email).first() is not None:
            raise PatientError("A user account with this email already exists.")
        pw_errors = validate_password_strength(portal_password)
        if pw_errors:
            raise PatientError(" ".join(pw_errors))

    try:
        user_id = None
        if create_portal:
            rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
            user = User(
                email=email,
                password_hash=hash_password(portal_password, rounds=rounds),
                full_name=full_name,
                phone=phone,
                role="patient",
                is_active=True,
            )
            db.session.add(user)
            db.session.flush()
            user_id = user.id

        patient = Patient(
            user_id=user_id,
            mrn=f"TMP-{uuid4().hex[:12]}",
            full_name=full_name,
            phone=phone,
            email=email,
            date_of_birth=dob,
            gender=gender,
            blood_group=blood_group,
            address=address,
            emergency_contact_name=emergency_name,
            emergency_contact_phone=emergency_phone,
            allergies=allergies,
            medical_notes=medical_notes,
        )
        db.session.add(patient)
        db.session.flush()
        patient.mrn = f"HMS-P-{patient.id:05d}"

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="PATIENT_CREATED",
                entity_type="patients",
                entity_id=patient.id,
                details_json={"mrn": patient.mrn, "portal_account": create_portal},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return patient
    except Exception:
        db.session.rollback()
        raise


def update_patient(
    patient: Patient,
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Patient:
    """Update patient details while restricting sensitive clinical edits by role."""
    is_patient_self = actor_user.role == "patient"

    phone = clean_str(data.get("phone"))
    if not is_valid_phone(phone):
        raise PatientError("Please provide a valid phone number.")

    emergency_phone = clean_str(data.get("emergency_contact_phone")) or None
    if emergency_phone and not is_valid_phone(emergency_phone):
        raise PatientError("Please provide a valid emergency contact phone number.")

    patient.phone = phone
    patient.address = clean_str(data.get("address")) or None
    patient.emergency_contact_name = clean_str(data.get("emergency_contact_name")) or None
    patient.emergency_contact_phone = emergency_phone

    if not is_patient_self:
        full_name = clean_str(data.get("full_name"))
        email = clean_str(data.get("email")).lower() or None
        dob = parse_date(data.get("date_of_birth"))
        gender = clean_str(data.get("gender")).lower()
        blood_group = clean_str(data.get("blood_group")) or "Unknown"

        if len(full_name) < 2:
            raise PatientError("Patient full name is required.")
        if email and not is_valid_email(email):
            raise PatientError("Please provide a valid email address.")
        if dob is None or dob >= date.today():
            raise PatientError("Please provide a valid date of birth in the past.")
        if gender not in GENDERS:
            raise PatientError("Please select a valid gender.")
        if blood_group not in BLOOD_GROUPS:
            blood_group = "Unknown"

        patient.full_name = full_name
        patient.email = email
        patient.date_of_birth = dob
        patient.gender = gender
        patient.blood_group = blood_group
        patient.allergies = clean_str(data.get("allergies")) or None
        patient.medical_notes = clean_str(data.get("medical_notes")) or None

    if patient.user:
        patient.user.full_name = patient.full_name
        patient.user.phone = patient.phone

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="PATIENT_UPDATED",
            entity_type="patients",
            entity_id=patient.id,
            details_json={"mrn": patient.mrn, "updated_by_role": actor_user.role},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return patient


def get_patient_appointments(patient_id: int, limit: int = 10) -> list[Appointment]:
    """Return recent appointments (with consultations) for a patient."""
    return (
        Appointment.query.filter_by(patient_id=patient_id)
        .order_by(Appointment.appointment_date.desc(), Appointment.start_time.desc())
        .limit(limit)
        .all()
    )
