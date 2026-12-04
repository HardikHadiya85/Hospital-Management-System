"""Doctor, department, and weekly schedule routes."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from extensions import db
from models import Department, Doctor
from services import doctor_service
from services.doctor_service import (
    DAY_NAMES,
    DOCTOR_STATUSES,
    VALID_SLOT_DURATIONS,
    DoctorError,
)
from utils.decorators import login_required, role_required

doctors_bp = Blueprint("doctors", __name__)


def _authorize_doctor_edit(doctor: Doctor) -> None:
    if g.current_user.role == "admin":
        return
    if g.current_user.role == "doctor" and doctor.user_id == g.current_user.id:
        return
    abort(403)


@doctors_bp.route("/doctors")
@login_required
def list_view():
    dept_id = request.args.get("department_id", type=int)
    status = request.args.get("status", "")
    search = request.args.get("q", "")

    doctors = doctor_service.list_doctors(
        department_id=dept_id,
        status=status or None,
        search=search,
    )
    departments = doctor_service.list_departments(include_inactive=False)
    return render_template(
        "doctors/list.html",
        doctors=doctors,
        departments=departments,
        statuses=DOCTOR_STATUSES,
        selected_dept=dept_id,
        selected_status=status,
        search=search,
    )


@doctors_bp.route("/doctors/new", methods=["GET", "POST"])
@role_required("admin")
def create_view():
    departments = doctor_service.list_departments(include_inactive=False)
    form_data = {}

    if request.method == "POST":
        form_data = {
            "full_name": request.form.get("full_name", ""),
            "email": request.form.get("email", ""),
            "phone": request.form.get("phone", ""),
            "password": request.form.get("password", ""),
            "department_id": request.form.get("department_id", ""),
            "license_number": request.form.get("license_number", ""),
            "specialization": request.form.get("specialization", ""),
            "qualification": request.form.get("qualification", ""),
            "experience_years": request.form.get("experience_years", "0"),
            "consultation_fee": request.form.get("consultation_fee", "0.00"),
            "status": request.form.get("status", "available"),
        }
        try:
            doctor = doctor_service.create_doctor(
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Doctor profile created for {doctor.user.full_name}.", "success")
            return redirect(url_for("doctors.detail_view", doctor_id=doctor.id))
        except DoctorError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "doctors/form.html",
                    mode="create",
                    doctor=None,
                    form=form_data,
                    departments=departments,
                    statuses=DOCTOR_STATUSES,
                ),
                400,
            )

    return render_template(
        "doctors/form.html",
        mode="create",
        doctor=None,
        form=form_data,
        departments=departments,
        statuses=DOCTOR_STATUSES,
    )


@doctors_bp.route("/doctors/<int:doctor_id>")
@login_required
def detail_view(doctor_id: int):
    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None:
        abort(404)
    can_manage = g.current_user.role == "admin" or (
        g.current_user.role == "doctor" and doctor.user_id == g.current_user.id
    )
    schedules = sorted(doctor.schedules, key=lambda s: (s.day_of_week, s.start_time))
    return render_template(
        "doctors/detail.html",
        doctor=doctor,
        schedules=schedules,
        day_names=DAY_NAMES,
        slot_durations=VALID_SLOT_DURATIONS,
        can_manage=can_manage,
    )


@doctors_bp.route("/doctors/<int:doctor_id>/edit", methods=["GET", "POST"])
@role_required("admin", "doctor")
def edit_view(doctor_id: int):
    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None:
        abort(404)
    _authorize_doctor_edit(doctor)

    departments = doctor_service.list_departments(include_inactive=True)
    if request.method == "POST":
        form_data = {
            "full_name": request.form.get("full_name", doctor.user.full_name),
            "phone": request.form.get("phone", ""),
            "department_id": request.form.get("department_id", str(doctor.department_id)),
            "license_number": request.form.get("license_number", doctor.license_number),
            "specialization": request.form.get("specialization", doctor.specialization),
            "qualification": request.form.get("qualification", ""),
            "experience_years": request.form.get("experience_years", "0"),
            "consultation_fee": request.form.get("consultation_fee", str(doctor.consultation_fee)),
            "status": request.form.get("status", doctor.status),
        }
        try:
            doctor_service.update_doctor(
                doctor,
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash("Doctor profile updated successfully.", "success")
            return redirect(url_for("doctors.detail_view", doctor_id=doctor.id))
        except DoctorError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "doctors/form.html",
                    mode="edit",
                    doctor=doctor,
                    form=form_data,
                    departments=departments,
                    statuses=DOCTOR_STATUSES,
                ),
                400,
            )

    form_data = {
        "full_name": doctor.user.full_name,
        "email": doctor.user.email,
        "phone": doctor.user.phone or "",
        "department_id": str(doctor.department_id),
        "license_number": doctor.license_number,
        "specialization": doctor.specialization,
        "qualification": doctor.qualification or "",
        "experience_years": str(doctor.experience_years),
        "consultation_fee": f"{doctor.consultation_fee:.2f}",
        "status": doctor.status,
    }
    return render_template(
        "doctors/form.html",
        mode="edit",
        doctor=doctor,
        form=form_data,
        departments=departments,
        statuses=DOCTOR_STATUSES,
    )


@doctors_bp.route("/doctors/<int:doctor_id>/schedules", methods=["POST"])
@role_required("admin", "doctor")
def add_schedule_view(doctor_id: int):
    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None:
        abort(404)
    _authorize_doctor_edit(doctor)

    try:
        doctor_service.add_schedule_slot(
            doctor,
            day_of_week=request.form.get("day_of_week", -1, type=int),
            start_time_str=request.form.get("start_time", ""),
            end_time_str=request.form.get("end_time", ""),
            slot_duration_mins=request.form.get("slot_duration_mins", 20, type=int),
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash("Availability schedule slot added.", "success")
    except DoctorError as exc:
        flash(str(exc), "error")

    return redirect(url_for("doctors.detail_view", doctor_id=doctor.id))


@doctors_bp.route("/doctors/<int:doctor_id>/schedules/<int:schedule_id>/delete", methods=["POST"])
@role_required("admin", "doctor")
def delete_schedule_view(doctor_id: int, schedule_id: int):
    doctor = db.session.get(Doctor, doctor_id)
    if doctor is None:
        abort(404)
    _authorize_doctor_edit(doctor)

    try:
        doctor_service.delete_schedule_slot(
            doctor,
            schedule_id,
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        flash("Schedule slot removed.", "info")
    except DoctorError as exc:
        flash(str(exc), "error")

    return redirect(url_for("doctors.detail_view", doctor_id=doctor.id))


@doctors_bp.route("/departments", methods=["GET", "POST"])
@login_required
def departments_view():
    if request.method == "POST":
        if g.current_user.role != "admin":
            abort(403)
        try:
            dept = doctor_service.create_department(
                name=request.form.get("name", ""),
                description=request.form.get("description", ""),
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Department '{dept.name}' created.", "success")
            return redirect(url_for("doctors.departments_view"))
        except DoctorError as exc:
            flash(str(exc), "error")

    departments = doctor_service.list_departments(include_inactive=(g.current_user.role == "admin"))
    return render_template("doctors/departments.html", departments=departments)


@doctors_bp.route("/departments/<int:dept_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_department_view(dept_id: int):
    dept = db.session.get(Department, dept_id)
    if dept is None:
        abort(404)
    doctor_service.toggle_department(
        dept,
        actor_user=g.current_user,
        ip_address=request.remote_addr,
    )
    flash(f"Department '{dept.name}' status updated.", "info")
    return redirect(url_for("doctors.departments_view"))
