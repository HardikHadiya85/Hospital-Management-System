"""Authentication, patient registration, and profile security service."""

from datetime import date, datetime
from uuid import uuid4

from flask import current_app

from extensions import db
from models import AuditLog, Patient, User
from utils.security import hash_password, validate_password_strength, verify_password
from utils.validators import clean_str, is_valid_email, is_valid_phone, parse_date


class AuthError(Exception):
    """Domain error for authentication and registration validation failures."""


def _log_audit(
    *,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> None:
    db.session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=details,
            ip_address=ip_address,
        )
    )


def authenticate_user(email: str, password: str, ip_address: str | None = None) -> User:
    """Validate credentials, update login timestamp, and record audit trail."""
    norm_email = clean_str(email).lower()
    if not norm_email or not password:
        raise AuthError("Email and password are required.")

    user = User.query.filter_by(email=norm_email).first()
    if user is None or not verify_password(password, user.password_hash):
        _log_audit(
            user_id=user.id if user else None,
            action="AUTH_LOGIN_FAILED",
            entity_type="users",
            entity_id=user.id if user else None,
            details={"email": norm_email},
            ip_address=ip_address,
        )
        db.session.commit()
        raise AuthError("Invalid email or password.")

    if not user.is_active:
        raise AuthError("This account is deactivated. Please contact an administrator.")

    user.last_login_at = datetime.utcnow()
    _log_audit(
        user_id=user.id,
        action="AUTH_LOGIN_SUCCESS",
        entity_type="users",
        entity_id=user.id,
        details={"role": user.role},
        ip_address=ip_address,
    )
    db.session.commit()
    return user


def register_patient(
    *,
    full_name: str,
    email: str,
    phone: str,
    password: str,
    confirm_password: str,
    date_of_birth: str,
    gender: str,
    blood_group: str = "Unknown",
    ip_address: str | None = None,
) -> tuple[User, Patient]:
    """Create a patient user account and linked Patient profile atomically."""
    name = clean_str(full_name)
    norm_email = clean_str(email).lower()
    clean_phone = clean_str(phone)
    dob = parse_date(date_of_birth)
    clean_gender = clean_str(gender).lower()
    clean_blood = clean_str(blood_group) or "Unknown"

    if len(name) < 2:
        raise AuthError("Please enter your full name.")
    if not is_valid_email(norm_email):
        raise AuthError("Please enter a valid email address.")
    if not is_valid_phone(clean_phone):
        raise AuthError("Please enter a valid phone number.")
    if dob is None or dob >= date.today():
        raise AuthError("Please enter a valid date of birth in the past.")
    if clean_gender not in {"male", "female", "other"}:
        raise AuthError("Please select a valid gender.")
    if clean_blood not in {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "Unknown"}:
        clean_blood = "Unknown"
    if password != confirm_password:
        raise AuthError("Passwords do not match.")

    pw_errors = validate_password_strength(password)
    if pw_errors:
        raise AuthError(" ".join(pw_errors))

    if User.query.filter_by(email=norm_email).first() is not None:
        raise AuthError("An account with this email address already exists.")

    rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
    pw_hash = hash_password(password, rounds=rounds)

    try:
        user = User(
            email=norm_email,
            password_hash=pw_hash,
            full_name=name,
            phone=clean_phone,
            role="patient",
            is_active=True,
        )
        db.session.add(user)
        db.session.flush()

        patient = Patient(
            user_id=user.id,
            mrn=f"TMP-{uuid4().hex[:12]}",
            full_name=name,
            phone=clean_phone,
            email=norm_email,
            date_of_birth=dob,
            gender=clean_gender,
            blood_group=clean_blood,
        )
        db.session.add(patient)
        db.session.flush()

        patient.mrn = f"HMS-P-{patient.id:05d}"
        _log_audit(
            user_id=user.id,
            action="PATIENT_SELF_REGISTERED",
            entity_type="patients",
            entity_id=patient.id,
            details={"mrn": patient.mrn},
            ip_address=ip_address,
        )
        db.session.commit()
        return user, patient
    except Exception:
        db.session.rollback()
        raise


def change_password(
    *,
    user: User,
    current_password: str,
    new_password: str,
    confirm_password: str,
    ip_address: str | None = None,
) -> None:
    """Verify current password and update password hash."""
    if not verify_password(current_password, user.password_hash):
        raise AuthError("Current password is incorrect.")
    if new_password != confirm_password:
        raise AuthError("New passwords do not match.")

    pw_errors = validate_password_strength(new_password)
    if pw_errors:
        raise AuthError(" ".join(pw_errors))

    rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
    user.password_hash = hash_password(new_password, rounds=rounds)
    _log_audit(
        user_id=user.id,
        action="AUTH_PASSWORD_CHANGED",
        entity_type="users",
        entity_id=user.id,
        ip_address=ip_address,
    )
    db.session.commit()
