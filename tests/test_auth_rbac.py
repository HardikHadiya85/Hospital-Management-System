"""Authentication, password hashing, and RBAC enforcement tests."""

from types import SimpleNamespace

from extensions import db
from services import auth_service
from utils.security import hash_password, validate_password_strength, verify_password


def test_bcrypt_hashing_and_verification():
    hashed = hash_password("SecurePass1", rounds=4)
    assert hashed != "SecurePass1"
    assert hashed.startswith("$2")
    assert verify_password("SecurePass1", hashed) is True
    assert verify_password("WrongPass1", hashed) is False


def test_password_strength_policy():
    assert validate_password_strength("short1A") != []
    assert validate_password_strength("lowercase1") != []
    assert validate_password_strength("UPPERCASE1") != []
    assert validate_password_strength("NoNumbers") != []
    assert validate_password_strength("ValidPass9") == []


def test_login_and_register_pages_render(client):
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200


def test_dashboard_requires_authentication(client):
    resp = client.get("/dashboard", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_rbac_blocks_non_admin_and_allows_admin(client, monkeypatch):
    fake_users = {
        1: SimpleNamespace(id=1, email="patient@hms.local", full_name="Liam", phone="555", role="patient", is_active=True, last_login_at=None),
        2: SimpleNamespace(id=2, email="admin@hms.local", full_name="Admin", phone="555", role="admin", is_active=True, last_login_at=None),
    }
    monkeypatch.setattr(db.session, "get", lambda _model, uid: fake_users.get(uid))
    monkeypatch.setattr(
        "routes.dashboard.get_dashboard_summary",
        lambda _user: {"kpis": [], "departments": []},
    )

    with client.session_transaction() as sess:
        sess["user_id"] = 1
    assert client.get("/dashboard").status_code == 200
    assert client.get("/admin/rbac-check").status_code == 403

    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get("/admin/rbac-check").status_code == 200


def test_login_post_success_and_failure(client, monkeypatch):
    fake_doc = SimpleNamespace(
        id=10,
        email="doctor@hms.local",
        full_name="Dr. Elena Vance",
        phone="555",
        role="doctor",
        is_active=True,
        last_login_at=None,
    )

    def fake_authenticate(*, email, password, ip_address=None):
        if email == "doctor@hms.local" and password == "Doctor@1234":
            return fake_doc
        raise auth_service.AuthError("Invalid email or password.")

    monkeypatch.setattr(auth_service, "authenticate_user", fake_authenticate)
    monkeypatch.setattr(db.session, "get", lambda _model, uid: fake_doc if uid == 10 else None)

    bad = client.post("/login", data={"email": "doctor@hms.local", "password": "wrong"})
    assert bad.status_code == 401

    ok = client.post(
        "/login",
        data={"email": "doctor@hms.local", "password": "Doctor@1234"},
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert ok.headers["Location"].endswith("/dashboard")


def test_profile_update_and_admin_users_rbac(app, client, monkeypatch):
    import pytest

    users = {
        1: SimpleNamespace(id=1, email="patient@hms.local", full_name="Liam", phone="555-0103", role="patient", is_active=True, last_login_at=None, patient_profile=None),
        2: SimpleNamespace(id=2, email="admin@hms.local", full_name="Admin", phone="555-0100", role="admin", is_active=True, last_login_at=None, patient_profile=None),
    }
    monkeypatch.setattr(db.session, "get", lambda _model, uid: users.get(uid))
    monkeypatch.setattr(db.session, "add", lambda _obj: None)
    monkeypatch.setattr(db.session, "commit", lambda: None)
    monkeypatch.setattr(auth_service, "list_users", lambda role_filter="", search="": list(users.values()))

    # Patient blocked from /users, allowed to update own profile
    with client.session_transaction() as sess:
        sess["user_id"] = 1
    assert client.get("/users").status_code == 403
    assert client.get("/profile").status_code == 200
    upd = client.post("/profile/update", data={"full_name": "Liam Updated", "phone": "+1-555-0188"}, follow_redirects=False)
    assert upd.status_code == 302
    assert users[1].full_name == "Liam Updated"

    # Admin can access /users, cannot deactivate self
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get("/users").status_code == 200
    with app.app_context():
        with pytest.raises(auth_service.AuthError, match="own"):
            auth_service.toggle_user_active(users[2], actor_user=users[2])
