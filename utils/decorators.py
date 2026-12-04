"""Authentication and role-based access control (RBAC) decorators."""

from functools import wraps

from flask import abort, flash, g, jsonify, redirect, request, url_for


def _wants_json() -> bool:
    return (
        request.path.startswith("/api/")
        or request.accept_mimetypes.best == "application/json"
    )


def login_required(view_func):
    """Require an active authenticated user in the current session."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if getattr(g, "current_user", None) is None:
            if _wants_json():
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            flash("Please sign in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.full_path))
        return view_func(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Restrict route access to users matching any role in allowed_roles."""
    allowed = {role.strip().lower() for role in allowed_roles}

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            user_role = (g.current_user.role or "").lower()
            if user_role not in allowed:
                if _wants_json():
                    return jsonify({"ok": False, "error": "Insufficient permissions."}), 403
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator
