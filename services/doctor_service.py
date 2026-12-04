"""Department, doctor profile, and weekly availability schedule service."""

from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from flask import current_app
from sqlalchemy import or_

from extensions import db
from models import AuditLog, Department, Doctor, DoctorSchedule, User
from utils.security import hash_password, validate_password_strength
from utils.validators import clean_str, is_valid_email, is_valid_phone

DAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
DOCTOR_STATUSES = ("available", "on_leave", "inactive")
VALID_SLOT_DURATIONS = (10, 15, 20, 30, 45, 60)


class DoctorError(Exception):
    """Domain validation error for doctors, departments, and schedules."""


def _parse_time(value: str | None) -> time | None:
    raw = clean_str(value)
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def list_departments(include_inactive: bool = False) -> list[Department]:
    query = Department.query
    if not include_inactive:
        query = query.filter_by(is_active=True)
    return query.order_by(Department.name.asc()).all()


def create_department(
    name: str,
    description: str,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Department:
    clean_name = clean_str(name)
    if len(clean_name) < 2:
        raise DoctorError("Department name must be at least 2 characters.")
    if Department.query.filter(Department.name.ilike(clean_name)).first() is not None:
        raise DoctorError("A department with this name already exists.")

    dept = Department(
        name=clean_name,
        description=clean_str(description) or None,
        is_active=True,
    )
    db.session.add(dept)
    db.session.flush()
    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="DEPARTMENT_CREATED",
            entity_type="departments",
            entity_id=dept.id,
            details_json={"name": dept.name},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return dept


def toggle_department(
    department: Department,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Department:
    department.is_active = not department.is_active
    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="DEPARTMENT_TOGGLED",
            entity_type="departments",
            entity_id=department.id,
            details_json={"is_active": department.is_active},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return department


def list_doctors(
    *,
    department_id: int | None = None,
    status: str | None = None,
    search: str = "",
) -> list[Doctor]:
    query = Doctor.query.join(User).join(Department)
    if department_id:
        query = query.filter(Doctor.department_id == department_id)
    if status and status in DOCTOR_STATUSES:
        query = query.filter(Doctor.status == status)
    term = clean_str(search)
    if term:
        like_term = f"%{term}%"
        query = query.filter(
            or_(
                User.full_name.ilike(like_term),
                Doctor.specialization.ilike(like_term),
                Doctor.license_number.ilike(like_term),
                Department.name.ilike(like_term),
            )
        )
    return query.order_by(User.full_name.asc()).all()


def create_doctor(
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Doctor:
    full_name = clean_str(data.get("full_name"))
    email = clean_str(data.get("email")).lower()
    phone = clean_str(data.get("phone"))
    password = data.get("password") or ""
    department_id = data.get("department_id")
    license_number = clean_str(data.get("license_number"))
    specialization = clean_str(data.get("specialization"))
    qualification = clean_str(data.get("qualification")) or None
    status = clean_str(data.get("status")) or "available"

    if len(full_name) < 2:
        raise DoctorError("Doctor full name is required.")
    if not is_valid_email(email):
        raise DoctorError("Please provide a valid email address.")
    if not is_valid_phone(phone):
        raise DoctorError("Please provide a valid phone number.")
    if User.query.filter_by(email=email).first() is not None:
        raise DoctorError("An account with this email already exists.")

    pw_errors = validate_password_strength(password)
    if pw_errors:
        raise DoctorError(" ".join(pw_errors))

    try:
        dept_id_int = int(department_id)
    except (TypeError, ValueError):
        raise DoctorError("Please select a valid department.")
    if db.session.get(Department, dept_id_int) is None:
        raise DoctorError("Selected department does not exist.")

    if len(license_number) < 3:
        raise DoctorError("Medical license number is required.")
    if Doctor.query.filter_by(license_number=license_number).first() is not None:
        raise DoctorError("A doctor with this medical license number already exists.")
    if len(specialization) < 2:
        raise DoctorError("Specialization is required.")
    if status not in DOCTOR_STATUSES:
        status = "available"

    try:
        exp_years = max(0, int(data.get("experience_years") or 0))
    except (TypeError, ValueError):
        raise DoctorError("Experience years must be a whole number.")

    try:
        fee = Decimal(str(data.get("consultation_fee") or "0")).quantize(Decimal("0.01"))
        if fee < 0:
            raise DoctorError("Consultation fee cannot be negative.")
    except (InvalidOperation, ValueError):
        raise DoctorError("Consultation fee must be a valid monetary amount.")

    rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
    try:
        user = User(
            email=email,
            password_hash=hash_password(password, rounds=rounds),
            full_name=full_name,
            phone=phone,
            role="doctor",
            is_active=(status != "inactive"),
        )
        db.session.add(user)
        db.session.flush()

        doctor = Doctor(
            user_id=user.id,
            department_id=dept_id_int,
            license_number=license_number,
            specialization=specialization,
            qualification=qualification,
            experience_years=exp_years,
            consultation_fee=fee,
            status=status,
        )
        db.session.add(doctor)
        db.session.flush()

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="DOCTOR_CREATED",
                entity_type="doctors",
                entity_id=doctor.id,
                details_json={"license_number": license_number, "department_id": dept_id_int},
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return doctor
    except Exception:
        db.session.rollback()
        raise


def update_doctor(
    doctor: Doctor,
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Doctor:
    is_admin = actor_user.role == "admin"

    phone = clean_str(data.get("phone"))
    if not is_valid_phone(phone):
        raise DoctorError("Please provide a valid phone number.")
    doctor.user.phone = phone

    status = clean_str(data.get("status")) or doctor.status
    if status not in DOCTOR_STATUSES:
        raise DoctorError("Invalid doctor status.")
    doctor.status = status
    doctor.qualification = clean_str(data.get("qualification")) or None

    try:
        doctor.experience_years = max(0, int(data.get("experience_years") or 0))
    except (TypeError, ValueError):
        raise DoctorError("Experience years must be a whole number.")

    if is_admin:
        full_name = clean_str(data.get("full_name"))
        specialization = clean_str(data.get("specialization"))
        license_number = clean_str(data.get("license_number"))

        if len(full_name) < 2:
            raise DoctorError("Doctor full name is required.")
        if len(specialization) < 2:
            raise DoctorError("Specialization is required.")
        if len(license_number) < 3:
            raise DoctorError("Medical license number is required.")

        existing_lic = Doctor.query.filter(
            Doctor.license_number == license_number,
            Doctor.id != doctor.id,
        ).first()
        if existing_lic is not None:
            raise DoctorError("Another doctor already uses this license number.")

        try:
            dept_id_int = int(data.get("department_id"))
        except (TypeError, ValueError):
            raise DoctorError("Please select a valid department.")
        if db.session.get(Department, dept_id_int) is None:
            raise DoctorError("Selected department does not exist.")

        try:
            fee = Decimal(str(data.get("consultation_fee") or "0")).quantize(Decimal("0.01"))
            if fee < 0:
                raise DoctorError("Consultation fee cannot be negative.")
        except (InvalidOperation, ValueError):
            raise DoctorError("Consultation fee must be a valid monetary amount.")

        doctor.user.full_name = full_name
        doctor.user.is_active = status != "inactive"
        doctor.department_id = dept_id_int
        doctor.license_number = license_number
        doctor.specialization = specialization
        doctor.consultation_fee = fee

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="DOCTOR_UPDATED",
            entity_type="doctors",
            entity_id=doctor.id,
            details_json={"status": doctor.status, "updated_by_role": actor_user.role},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return doctor


def add_schedule_slot(
    doctor: Doctor,
    *,
    day_of_week: int,
    start_time_str: str,
    end_time_str: str,
    slot_duration_mins: int,
    actor_user: User,
    ip_address: str | None = None,
) -> DoctorSchedule:
    if day_of_week not in range(0, 7):
        raise DoctorError("Please select a valid day of the week.")
    start_t = _parse_time(start_time_str)
    end_t = _parse_time(end_time_str)
    if start_t is None or end_t is None:
        raise DoctorError("Start and end times must be in HH:MM format.")
    if end_t <= start_t:
        raise DoctorError("End time must be later than start time.")
    if slot_duration_mins not in VALID_SLOT_DURATIONS:
        raise DoctorError("Slot duration must be 10, 15, 20, 30, 45, or 60 minutes.")

    existing_slots = DoctorSchedule.query.filter_by(
        doctor_id=doctor.id,
        day_of_week=day_of_week,
        is_active=True,
    ).all()
    for slot in existing_slots:
        if start_t < slot.end_time and end_t > slot.start_time:
            raise DoctorError(
                f"Schedule overlaps an existing {DAY_NAMES[day_of_week]} window "
                f"({slot.start_time.strftime('%H:%M')} - {slot.end_time.strftime('%H:%M')})."
            )

    schedule = DoctorSchedule(
        doctor_id=doctor.id,
        day_of_week=day_of_week,
        start_time=start_t,
        end_time=end_t,
        slot_duration_mins=slot_duration_mins,
        is_active=True,
    )
    db.session.add(schedule)
    db.session.flush()

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="DOCTOR_SCHEDULE_ADDED",
            entity_type="doctor_schedules",
            entity_id=schedule.id,
            details_json={"doctor_id": doctor.id, "day": DAY_NAMES[day_of_week]},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return schedule


def delete_schedule_slot(
    doctor: Doctor,
    schedule_id: int,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> None:
    slot = DoctorSchedule.query.filter_by(id=schedule_id, doctor_id=doctor.id).first()
    if slot is None:
        raise DoctorError("Schedule slot not found.")
    db.session.delete(slot)
    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="DOCTOR_SCHEDULE_REMOVED",
            entity_type="doctor_schedules",
            entity_id=schedule_id,
            details_json={"doctor_id": doctor.id},
            ip_address=ip_address,
        )
    )
    db.session.commit()
