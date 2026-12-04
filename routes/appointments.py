"""Appointment scheduling, status queue, slot API, and clinical consultation routes."""

from datetime import date

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from extensions import db
from models import Appointment, Consultation, Doctor, Patient
from services import appointment_service
from services.appointment_service import ALL_APPT_STATUSES, AppointmentError
from utils.decorators import login_required, role_required
from utils.validators import parse_date

appointments_bp = Blueprint("appointments", __name__, url_prefix="/appointments")


def _authorize_appointment_view(appt: Appointment) -> None:
    role = g.current_user.role
    if role in {"admin", "receptionist"}:
        return
    if role == "doctor" and g.current_user.doctor_profile and appt.doctor_id == g.current_user.doctor_profile.id:
        return
    if role == "patient" and g.current_user.patient_profile and appt.patient_id == g.current_user.patient_profile.id:
        return
    abort(403)


@appointments_bp.route("/")
@login_required
def list_view():
    date_str = request.args.get("date", "")
    status = request.args.get("status", "")
    doctor_id = request.args.get("doctor_id", type=int)

    parsed_date = parse_date(date_str) if date_str else None
    appointments = appointment_service.list_appointments(
        actor_user=g.current_user,
        date_filter=parsed_date,
        status_filter=status or None,
        doctor_id=doctor_id,
    )
    doctors = Doctor.query.filter(Doctor.status != "inactive").all()
    return render_template(
        "appointments/list.html",
        appointments=appointments,
        doctors=doctors,
        statuses=ALL_APPT_STATUSES,
        selected_date=date_str,
        selected_status=status,
        selected_doctor=doctor_id,
        today_str=date.today().isoformat(),
    )


@appointments_bp.route("/book", methods=["GET", "POST"])
@role_required("admin", "receptionist", "patient")
def book_view():
    doctors = Doctor.query.filter_by(status="available").all()
    patients = (
        Patient.query.order_by(Patient.full_name.asc()).all()
        if g.current_user.role in {"admin", "receptionist"}
        else []
    )
    own_patient = g.current_user.patient_profile

    if g.current_user.role == "patient" and own_patient is None:
        flash("Please complete your patient profile before booking an appointment.", "warning")
        return redirect(url_for("dashboard.index"))

    form_data = {
        "patient_id": str(own_patient.id) if own_patient else request.args.get("patient_id", ""),
        "doctor_id": request.args.get("doctor_id", ""),
        "appointment_date": request.args.get("date", date.today().isoformat()),
        "start_time": "",
        "reason": "",
    }

    if request.method == "POST":
        patient_id = (
            own_patient.id
            if g.current_user.role == "patient"
            else request.form.get("patient_id", 0, type=int)
        )
        doctor_id = request.form.get("doctor_id", 0, type=int)
        appt_date = request.form.get("appointment_date", "")
        start_time = request.form.get("start_time", "")
        reason = request.form.get("reason", "")

        form_data = {
            "patient_id": str(patient_id),
            "doctor_id": str(doctor_id),
            "appointment_date": appt_date,
            "start_time": start_time,
            "reason": reason,
        }
        try:
            appt = appointment_service.book_appointment(
                patient_id=patient_id,
                doctor_id=doctor_id,
                appointment_date_str=appt_date,
                start_time_str=start_time,
                reason=reason,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(
                f"Appointment {appt.appointment_code} confirmed (Token #{appt.token_number}).",
                "success",
            )
            return redirect(url_for("appointments.detail_view", appt_id=appt.id))
        except AppointmentError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "appointments/book.html",
                    doctors=doctors,
                    patients=patients,
                    own_patient=own_patient,
                    form=form_data,
                    today_str=date.today().isoformat(),
                ),
                400,
            )

    return render_template(
        "appointments/book.html",
        doctors=doctors,
        patients=patients,
        own_patient=own_patient,
        form=form_data,
        today_str=date.today().isoformat(),
    )


@appointments_bp.route("/<int:appt_id>")
@login_required
def detail_view(appt_id: int):
    appt = db.session.get(Appointment, appt_id)
    if appt is None:
        abort(404)
    _authorize_appointment_view(appt)
    return render_template("appointments/detail.html", appt=appt)


@appointments_bp.route("/<int:appt_id>/status", methods=["POST"])
@login_required
def update_status_view(appt_id: int):
    appt = db.session.get(Appointment, appt_id)
    if appt is None:
        abort(404)
    _authorize_appointment_view(appt)

    new_status = request.form.get("status", "")
    reason = request.form.get("cancellation_reason", "")
    try:
        appointment_service.transition_status(
            appt,
            new_status,
            actor_user=g.current_user,
            cancellation_reason=reason,
            ip_address=request.remote_addr,
        )
        flash(f"Appointment status updated to '{new_status.replace('_', ' ')}'.", "success")
    except AppointmentError as exc:
        flash(str(exc), "error")

    return redirect(url_for("appointments.detail_view", appt_id=appt.id))


@appointments_bp.route("/<int:appt_id>/consult", methods=["GET", "POST"])
@role_required("admin", "doctor")
def consult_view(appt_id: int):
    appt = db.session.get(Appointment, appt_id)
    if appt is None:
        abort(404)
    if g.current_user.role == "doctor":
        doc = g.current_user.doctor_profile
        if doc is None or appt.doctor_id != doc.id:
            abort(403)

    past_consultations = (
        Consultation.query.filter(
            Consultation.patient_id == appt.patient_id,
            Consultation.appointment_id != appt.id,
        )
        .order_by(Consultation.created_at.desc())
        .limit(5)
        .all()
    )

    existing = appt.consultation
    if request.method == "POST":
        form_data = {
            "vitals_bp": request.form.get("vitals_bp", ""),
            "vitals_temp": request.form.get("vitals_temp", ""),
            "vitals_pulse": request.form.get("vitals_pulse", ""),
            "vitals_weight": request.form.get("vitals_weight", ""),
            "symptoms": request.form.get("symptoms", ""),
            "diagnosis": request.form.get("diagnosis", ""),
            "treatment_notes": request.form.get("treatment_notes", ""),
            "follow_up_date": request.form.get("follow_up_date", ""),
        }
        try:
            appointment_service.save_consultation(
                appt,
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash("Clinical consultation saved and visit marked completed.", "success")
            return redirect(url_for("appointments.detail_view", appt_id=appt.id))
        except AppointmentError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "appointments/consult.html",
                    appt=appt,
                    form=form_data,
                    past_consultations=past_consultations,
                ),
                400,
            )

    form_data = {
        "vitals_bp": existing.vitals_bp if existing and existing.vitals_bp else "",
        "vitals_temp": str(existing.vitals_temp) if existing and existing.vitals_temp is not None else "",
        "vitals_pulse": str(existing.vitals_pulse) if existing and existing.vitals_pulse is not None else "",
        "vitals_weight": str(existing.vitals_weight) if existing and existing.vitals_weight is not None else "",
        "symptoms": existing.symptoms if existing and existing.symptoms else "",
        "diagnosis": existing.diagnosis if existing else "",
        "treatment_notes": existing.treatment_notes if existing and existing.treatment_notes else "",
        "follow_up_date": existing.follow_up_date.isoformat() if existing and existing.follow_up_date else "",
    }
    return render_template(
        "appointments/consult.html",
        appt=appt,
        form=form_data,
        past_consultations=past_consultations,
    )


@appointments_bp.route("/api/slots")
@login_required
def api_slots():
    doctor_id = request.args.get("doctor_id", type=int)
    date_str = request.args.get("date", "")
    target_date = parse_date(date_str)
    if not doctor_id or target_date is None:
        return jsonify({"ok": False, "error": "doctor_id and valid YYYY-MM-DD date are required."}), 400

    slots = appointment_service.get_available_slots(doctor_id, target_date)
    return jsonify({"ok": True, "slots": slots}), 200
