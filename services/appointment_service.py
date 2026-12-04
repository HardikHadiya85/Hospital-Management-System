"""Appointment slot generation, double-booking prevention, lifecycle, and consultations."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import func

from extensions import db
from models import Appointment, AuditLog, Consultation, Doctor, DoctorSchedule, Patient, User
from utils.validators import clean_str, parse_date

ACTIVE_APPT_STATUSES = ("scheduled", "checked_in", "in_progress", "completed")
ALL_APPT_STATUSES = ("scheduled", "checked_in", "in_progress", "completed", "cancelled", "no_show")

ALLOWED_TRANSITIONS = {
    "scheduled": {
        "checked_in": {"admin", "receptionist"},
        "in_progress": {"admin", "doctor"},
        "cancelled": {"admin", "receptionist", "patient"},
        "no_show": {"admin", "receptionist", "doctor"},
    },
    "checked_in": {
        "in_progress": {"admin", "doctor"},
        "cancelled": {"admin", "receptionist"},
        "no_show": {"admin", "receptionist", "doctor"},
    },
    "in_progress": {
        "completed": {"admin", "doctor"},
    },
}


class AppointmentError(Exception):
    """Domain validation error for appointment and consultation operations."""


def _parse_time_str(value: str | None) -> time | None:
    raw = clean_str(value)
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def _generate_slots_from_window(
    start_t: time,
    end_t: time,
    duration_mins: int,
    base_date: date,
) -> list[tuple[time, time]]:
    slots: list[tuple[time, time]] = []
    cursor_dt = datetime.combine(base_date, start_t)
    end_dt = datetime.combine(base_date, end_t)
    step = timedelta(minutes=duration_mins)
    while cursor_dt + step <= end_dt:
        slots.append((cursor_dt.time(), (cursor_dt + step).time()))
        cursor_dt += step
    return slots


def get_available_slots(doctor_id: int, target_date: date) -> list[dict]:
    """Compute time slots for a doctor on target_date with availability flags."""
    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None or doctor.status != "available":
        return []
    if target_date < date.today():
        return []

    weekday = target_date.weekday()
    windows = (
        DoctorSchedule.query.filter_by(doctor_id=doctor_id, day_of_week=weekday, is_active=True)
        .order_by(DoctorSchedule.start_time.asc())
        .all()
    )
    if not windows:
        return []

    existing = Appointment.query.filter(
        Appointment.doctor_id == doctor_id,
        Appointment.appointment_date == target_date,
        Appointment.status.in_(ACTIVE_APPT_STATUSES),
    ).all()

    now_time = datetime.now().time() if target_date == date.today() else None
    result: list[dict] = []

    for window in windows:
        for slot_start, slot_end in _generate_slots_from_window(
            window.start_time,
            window.end_time,
            window.slot_duration_mins,
            target_date,
        ):
            overlaps = any(
                slot_start < appt.end_time and slot_end > appt.start_time
                for appt in existing
            )
            is_past = now_time is not None and slot_start <= now_time
            available = (not overlaps) and (not is_past)
            state = "available" if available else ("booked" if overlaps else "past")
            result.append(
                {
                    "start": slot_start.strftime("%H:%M"),
                    "end": slot_end.strftime("%H:%M"),
                    "available": available,
                    "state": state,
                }
            )

    return result


def list_appointments(
    *,
    actor_user: User,
    date_filter: date | None = None,
    status_filter: str | None = None,
    doctor_id: int | None = None,
) -> list[Appointment]:
    """Return appointments scoped to the authenticated user's role."""
    query = Appointment.query

    if actor_user.role == "patient":
        pat = actor_user.patient_profile
        if pat is None:
            return []
        query = query.filter(Appointment.patient_id == pat.id)
    elif actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None:
            return []
        query = query.filter(Appointment.doctor_id == doc.id)
    elif doctor_id:
        query = query.filter(Appointment.doctor_id == doctor_id)

    if date_filter:
        query = query.filter(Appointment.appointment_date == date_filter)
    if status_filter and status_filter in ALL_APPT_STATUSES:
        query = query.filter(Appointment.status == status_filter)

    return query.order_by(
        Appointment.appointment_date.desc(),
        Appointment.start_time.asc(),
    ).all()


def book_appointment(
    *,
    patient_id: int,
    doctor_id: int,
    appointment_date_str: str,
    start_time_str: str,
    reason: str,
    actor_user: User,
    ip_address: str | None = None,
) -> Appointment:
    """Book a validated non-overlapping appointment slot inside a transaction."""
    if actor_user.role == "patient":
        own_pat = actor_user.patient_profile
        if own_pat is None or own_pat.id != patient_id:
            raise AppointmentError("Patients can only book appointments for themselves.")

    patient = db.session.get(Patient, patient_id)
    if patient is None:
        raise AppointmentError("Selected patient was not found.")

    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None or doctor.status != "available":
        raise AppointmentError("Selected doctor is currently unavailable for booking.")

    appt_date = parse_date(appointment_date_str)
    if appt_date is None or appt_date < date.today():
        raise AppointmentError("Appointment date must be today or in the future.")

    start_t = _parse_time_str(start_time_str)
    if start_t is None:
        raise AppointmentError("Please select a valid appointment time slot.")

    if appt_date == date.today() and start_t <= datetime.now().time():
        raise AppointmentError("Cannot book a time slot that has already passed.")

    # Verify slot belongs to doctor's active schedule for that weekday
    slots = get_available_slots(doctor_id, appt_date)
    matching_slot = next(
        (s for s in slots if s["start"] == start_t.strftime("%H:%M")),
        None,
    )
    if matching_slot is None:
        raise AppointmentError("Selected time does not match the doctor's schedule for that day.")
    end_t = _parse_time_str(matching_slot["end"])
    assert end_t is not None

    try:
        # Lock active appointments for this doctor/date to prevent concurrent double booking
        conflicts = (
            Appointment.query.filter(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == appt_date,
                Appointment.status.in_(ACTIVE_APPT_STATUSES),
                Appointment.start_time < end_t,
                Appointment.end_time > start_t,
            )
            .with_for_update()
            .all()
        )
        if conflicts:
            raise AppointmentError("This slot has just been booked. Please choose another time.")

        max_token = (
            db.session.query(func.coalesce(func.max(Appointment.token_number), 0))
            .filter(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == appt_date,
            )
            .scalar()
        )
        next_token = int(max_token or 0) + 1

        appt = Appointment(
            appointment_code=f"TMP-{uuid4().hex[:12]}",
            patient_id=patient.id,
            doctor_id=doctor.id,
            booked_by_user_id=actor_user.id,
            appointment_date=appt_date,
            start_time=start_t,
            end_time=end_t,
            token_number=next_token,
            reason=clean_str(reason) or None,
            status="scheduled",
        )
        db.session.add(appt)
        db.session.flush()
        appt.appointment_code = f"APT-{appt_date.strftime('%Y%m%d')}-{appt.id:04d}"

        db.session.add(
            AuditLog(
                user_id=actor_user.id,
                action="APPOINTMENT_BOOKED",
                entity_type="appointments",
                entity_id=appt.id,
                details_json={
                    "code": appt.appointment_code,
                    "doctor_id": doctor.id,
                    "patient_id": patient.id,
                    "date": appt_date.isoformat(),
                    "slot": start_t.strftime("%H:%M"),
                },
                ip_address=ip_address,
            )
        )
        db.session.commit()
        return appt
    except Exception:
        db.session.rollback()
        raise


def transition_status(
    appointment: Appointment,
    new_status: str,
    *,
    actor_user: User,
    cancellation_reason: str = "",
    ip_address: str | None = None,
) -> Appointment:
    """Validate and apply an appointment status transition with role/ownership checks."""
    allowed_next = ALLOWED_TRANSITIONS.get(appointment.status, {})
    allowed_roles = allowed_next.get(new_status)
    if allowed_roles is None:
        raise AppointmentError(
            f"Cannot transition appointment from '{appointment.status}' to '{new_status}'."
        )
    if actor_user.role not in allowed_roles:
        raise AppointmentError("You do not have permission to perform this status update.")

    if actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None or doc.id != appointment.doctor_id:
            raise AppointmentError("Doctors can only update their own appointments.")
    if actor_user.role == "patient":
        pat = actor_user.patient_profile
        if pat is None or pat.id != appointment.patient_id:
            raise AppointmentError("Patients can only cancel their own appointments.")

    old_status = appointment.status
    appointment.status = new_status
    if new_status == "cancelled":
        appointment.cancellation_reason = clean_str(cancellation_reason) or "Cancelled by user"

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="APPOINTMENT_STATUS_CHANGED",
            entity_type="appointments",
            entity_id=appointment.id,
            details_json={"from": old_status, "to": new_status},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return appointment


def save_consultation(
    appointment: Appointment,
    data: dict,
    *,
    actor_user: User,
    ip_address: str | None = None,
) -> Consultation:
    """Create or update clinical consultation notes and mark appointment completed."""
    if actor_user.role not in {"admin", "doctor"}:
        raise AppointmentError("Only doctors or admins can record clinical consultations.")
    if actor_user.role == "doctor":
        doc = actor_user.doctor_profile
        if doc is None or doc.id != appointment.doctor_id:
            raise AppointmentError("You can only record consultations for your own appointments.")
    if appointment.status in {"cancelled", "no_show"}:
        raise AppointmentError("Cannot record a consultation for a cancelled or no-show appointment.")

    diagnosis = clean_str(data.get("diagnosis"))
    if len(diagnosis) < 2:
        raise AppointmentError("Clinical diagnosis is required.")

    vitals_bp = clean_str(data.get("vitals_bp")) or None
    symptoms = clean_str(data.get("symptoms")) or None
    treatment_notes = clean_str(data.get("treatment_notes")) or None

    vitals_temp = None
    raw_temp = clean_str(data.get("vitals_temp"))
    if raw_temp:
        try:
            vitals_temp = Decimal(raw_temp).quantize(Decimal("0.1"))
            if vitals_temp < Decimal("30.0") or vitals_temp > Decimal("45.0"):
                raise AppointmentError("Temperature (°C) must be between 30.0 and 45.0.")
        except InvalidOperation:
            raise AppointmentError("Temperature must be a valid decimal value.")

    vitals_pulse = None
    raw_pulse = clean_str(data.get("vitals_pulse"))
    if raw_pulse:
        try:
            vitals_pulse = int(raw_pulse)
            if vitals_pulse < 20 or vitals_pulse > 250:
                raise AppointmentError("Pulse (bpm) must be between 20 and 250.")
        except ValueError:
            raise AppointmentError("Pulse must be a whole number.")

    vitals_weight = None
    raw_weight = clean_str(data.get("vitals_weight"))
    if raw_weight:
        try:
            vitals_weight = Decimal(raw_weight).quantize(Decimal("0.01"))
            if vitals_weight <= 0 or vitals_weight > Decimal("500"):
                raise AppointmentError("Weight (kg) must be between 0 and 500.")
        except InvalidOperation:
            raise AppointmentError("Weight must be a valid number.")

    follow_up_date = None
    raw_follow_up = clean_str(data.get("follow_up_date"))
    if raw_follow_up:
        follow_up_date = parse_date(raw_follow_up)
        if follow_up_date is None or follow_up_date < appointment.appointment_date:
            raise AppointmentError("Follow-up date must be on or after the appointment date.")

    consultation = appointment.consultation
    is_new = consultation is None
    if is_new:
        consultation = Consultation(
            appointment_id=appointment.id,
            patient_id=appointment.patient_id,
            doctor_id=appointment.doctor_id,
            diagnosis=diagnosis,
        )
        db.session.add(consultation)

    consultation.vitals_bp = vitals_bp
    consultation.vitals_temp = vitals_temp
    consultation.vitals_pulse = vitals_pulse
    consultation.vitals_weight = vitals_weight
    consultation.symptoms = symptoms
    consultation.diagnosis = diagnosis
    consultation.treatment_notes = treatment_notes
    consultation.follow_up_date = follow_up_date

    appointment.status = "completed"
    db.session.flush()

    db.session.add(
        AuditLog(
            user_id=actor_user.id,
            action="CONSULTATION_RECORDED" if is_new else "CONSULTATION_UPDATED",
            entity_type="consultations",
            entity_id=consultation.id,
            details_json={"appointment_code": appointment.appointment_code},
            ip_address=ip_address,
        )
    )
    db.session.commit()
    return consultation
