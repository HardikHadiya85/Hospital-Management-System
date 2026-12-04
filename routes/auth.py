"""Authentication, profile management, and admin staff user routes."""

from urllib.parse import urlparse

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from extensions import db
from models import User
from services import auth_service
from services.auth_service import AuthError
from utils.decorators import login_required, role_required

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/") and not target.startswith("//")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        next_url = request.form.get("next") or request.args.get("next")

        try:
            user = auth_service.authenticate_user(
                email=email,
                password=password,
                ip_address=request.remote_addr,
            )
            session.clear()
            session["user_id"] = user.id
            session.permanent = remember
            flash(f"Welcome back, {user.full_name}.", "success")
            if _is_safe_redirect(next_url):
                return redirect(next_url)
            return redirect(url_for("dashboard.index"))
        except AuthError as exc:
            flash(str(exc), "error")
            return render_template("auth/login.html", email=email, next_url=next_url), 401

    return render_template("auth/login.html", email="", next_url=request.args.get("next"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard.index"))

    form_data = {}
    if request.method == "POST":
        form_data = {
            "full_name": request.form.get("full_name", ""),
            "email": request.form.get("email", ""),
            "phone": request.form.get("phone", ""),
            "date_of_birth": request.form.get("date_of_birth", ""),
            "gender": request.form.get("gender", ""),
            "blood_group": request.form.get("blood_group", "Unknown"),
        }
        try:
            user, patient = auth_service.register_patient(
                full_name=form_data["full_name"],
                email=form_data["email"],
                phone=form_data["phone"],
                password=request.form.get("password", ""),
                confirm_password=request.form.get("confirm_password", ""),
                date_of_birth=form_data["date_of_birth"],
                gender=form_data["gender"],
                blood_group=form_data["blood_group"],
                ip_address=request.remote_addr,
            )
            session.clear()
            session["user_id"] = user.id
            flash(f"Account created! Your Medical Record Number is {patient.mrn}.", "success")
            return redirect(url_for("dashboard.index"))
        except AuthError as exc:
            flash(str(exc), "error")
            return render_template("auth/register.html", form=form_data), 400

    return render_template("auth/register.html", form=form_data)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        try:
            auth_service.change_password(
                user=g.current_user,
                current_password=request.form.get("current_password", ""),
                new_password=request.form.get("new_password", ""),
                confirm_password=request.form.get("confirm_password", ""),
                ip_address=request.remote_addr,
            )
            flash("Your password has been updated.", "success")
            return redirect(url_for("auth.profile"))
        except AuthError as exc:
            flash(str(exc), "error")
            return render_template("auth/profile.html"), 400

    return render_template("auth/profile.html")


@auth_bp.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    try:
        auth_service.update_own_profile(
            user=g.current_user,
            full_name=request.form.get("full_name", ""),
            phone=request.form.get("phone", ""),
            ip_address=request.remote_addr,
        )
        flash("Profile details updated.", "success")
    except AuthError as exc:
        flash(str(exc), "error")
    return redirect(url_for("auth.profile"))


@auth_bp.route("/users", methods=["GET", "POST"])
@role_required("admin")
def users_view():
    if request.method == "POST":
        try:
            created = auth_service.create_staff_user(
                full_name=request.form.get("full_name", ""),
                email=request.form.get("email", ""),
                phone=request.form.get("phone", ""),
                role=request.form.get("role", ""),
                password=request.form.get("password", ""),
                actor_user=g.current_user,
                ip_address=request.remote_addr,
            )
            flash(f"Staff user {created.full_name} ({created.role}) created.", "success")
            return redirect(url_for("auth.users_view"))
        except AuthError as exc:
            flash(str(exc), "error")

    role_filter = request.args.get("role", "")
    search = request.args.get("q", "")
    users = auth_service.list_users(role_filter=role_filter, search=search)
    return render_template(
        "auth/users.html",
        users=users,
        role_filter=role_filter,
        search=search,
    )


@auth_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_user_view(user_id: int):
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    try:
        updated = auth_service.toggle_user_active(
            target,
            actor_user=g.current_user,
            ip_address=request.remote_addr,
        )
        state = "activated" if updated.is_active else "deactivated"
        flash(f"Account for {updated.full_name} has been {state}.", "info")
    except AuthError as exc:
        flash(str(exc), "error")
    return redirect(url_for("auth.users_view"))
