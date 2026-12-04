"""Patient directory, registration, profile, and search routes."""

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from extensions import db
from models import Patient
from services import patient_service
from services.patient_service import BLOOD_GROUPS, PatientError
from utils.decorators import login_required, role_required

patients_bp = Blueprint("patients", __name__, url_prefix="/patients")


def _authorize_patient_access(patient: Patient) -> None:
    if g.current_user.role in {"admin", "doctor", "receptionist"}:
        return
    if g.current_user.role == "patient" and patient.user_id == g.current_user.id:
        return
    abort(403)


@patients_bp.route("/")
@login_required
def list_view():
    if g.current_user.role == "patient":
        profile = g.current_user.patient_profile
        if profile is None:
            flash("No patient profile is linked to this account yet.", "warning")
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("patients.detail_view", patient_id=profile.id))

    search = request.args.get("q", "")
    page = request.args.get("page", 1, type=int)
    pagination = patient_service.list_patients(search=search, page=page, per_page=12)
    return render_template(
        "patients/list.html",
        patients=pagination.items,
        pagination=pagination,
        search=search,
    )


@patients_bp.route("/new", methods=["GET", "POST"])
@role_required("admin", "receptionist")
def create_view():
    form_data = {}
    if request.method == "POST":
        form_data = {
            "full_name": request.form.get("full_name", ""),
            "phone": request.form.get("phone", ""),
            "email": request.form.get("email", ""),
            "date_of_birth": request.form.get("date_of_birth", ""),
            "gender": request.form.get("gender", ""),
            "blood_group": request.form.get("blood_group", "Unknown"),
            "address": request.form.get("address", ""),
            "emergency_contact_name": request.form.get("emergency_contact_name", ""),
            "emergency_contact_phone": request.form.get("emergency_contact_phone", ""),
            "allergies": request.form.get("allergies", ""),
            "medical_notes": request.form.get("medical_notes", ""),
            "create_portal_account": request.form.get("create_portal_account") == "on",
            "portal_password": request.form.get("portal_password", ""),
        }
        try:
            patient = patient_service.create_patient(
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Patient registered successfully (MRN: {patient.mrn}).", "success")
            return redirect(url_for("patients.detail_view", patient_id=patient.id))
        except PatientError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "patients/form.html",
                    mode="create",
                    patient=None,
                    form=form_data,
                    blood_groups=BLOOD_GROUPS,
                ),
                400,
            )

    return render_template(
        "patients/form.html",
        mode="create",
        patient=None,
        form=form_data,
        blood_groups=BLOOD_GROUPS,
    )


@patients_bp.route("/<int:patient_id>")
@login_required
def detail_view(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if patient is None:
        abort(404)
    _authorize_patient_access(patient)
    recent_appointments = patient_service.get_patient_appointments(patient.id)
    return render_template(
        "patients/detail.html",
        patient=patient,
        recent_appointments=recent_appointments,
    )


@patients_bp.route("/<int:patient_id>/edit", methods=["GET", "POST"])
@role_required("admin", "receptionist", "patient")
def edit_view(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if patient is None:
        abort(404)
    _authorize_patient_access(patient)

    if request.method == "POST":
        form_data = {
            "full_name": request.form.get("full_name", patient.full_name),
            "phone": request.form.get("phone", ""),
            "email": request.form.get("email", patient.email or ""),
            "date_of_birth": request.form.get(
                "date_of_birth",
                patient.date_of_birth.isoformat() if patient.date_of_birth else "",
            ),
            "gender": request.form.get("gender", patient.gender),
            "blood_group": request.form.get("blood_group", patient.blood_group),
            "address": request.form.get("address", ""),
            "emergency_contact_name": request.form.get("emergency_contact_name", ""),
            "emergency_contact_phone": request.form.get("emergency_contact_phone", ""),
            "allergies": request.form.get("allergies", patient.allergies or ""),
            "medical_notes": request.form.get("medical_notes", patient.medical_notes or ""),
        }
        try:
            patient_service.update_patient(
                patient,
                form_data,
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash("Patient record updated successfully.", "success")
            return redirect(url_for("patients.detail_view", patient_id=patient.id))
        except PatientError as exc:
            flash(str(exc), "error")
            return (
                render_template(
                    "patients/form.html",
                    mode="edit",
                    patient=patient,
                    form=form_data,
                    blood_groups=BLOOD_GROUPS,
                ),
                400,
            )

    form_data = {
        "full_name": patient.full_name,
        "phone": patient.phone,
        "email": patient.email or "",
        "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else "",
        "gender": patient.gender,
        "blood_group": patient.blood_group,
        "address": patient.address or "",
        "emergency_contact_name": patient.emergency_contact_name or "",
        "emergency_contact_phone": patient.emergency_contact_phone or "",
        "allergies": patient.allergies or "",
        "medical_notes": patient.medical_notes or "",
    }
    return render_template(
        "patients/form.html",
        mode="edit",
        patient=patient,
        form=form_data,
        blood_groups=BLOOD_GROUPS,
    )


@patients_bp.route("/api/search")
@role_required("admin", "doctor", "receptionist")
def api_search():
    q = request.args.get("q", "")
    pagination = patient_service.list_patients(search=q, page=1, per_page=10)
    results = [
        {
            "id": p.id,
            "mrn": p.mrn,
            "full_name": p.full_name,
            "phone": p.phone,
            "blood_group": p.blood_group,
        }
        for p in pagination.items
    ]
    return jsonify({"ok": True, "patients": results}), 200
