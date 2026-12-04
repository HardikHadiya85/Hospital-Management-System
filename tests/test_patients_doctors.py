"""RBAC, ownership, and validation tests for Patient and Doctor management."""

from datetime import date, time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from extensions import db
from services import doctor_service, patient_service
from services.doctor_service import DoctorError


def _fake_users():
    return {
        1: SimpleNamespace(
            id=1,
            email="admin@hms.local",
            full_name="Admin",
            phone="555-0100",
            role="admin",
            is_active=True,
            last_login_at=None,
            patient_profile=None,
            doctor_profile=None,
        ),
        2: SimpleNamespace(
            id=2,
            email="doctor@hms.local",
            full_name="Dr. Elena Vance",
            phone="555-0101",
            role="doctor",
            is_active=True,
            last_login_at=None,
            patient_profile=None,
            doctor_profile=SimpleNamespace(id=10),
        ),
        3: SimpleNamespace(
            id=3,
            email="reception@hms.local",
            full_name="Maya Lin",
            phone="555-0102",
            role="receptionist",
            is_active=True,
            last_login_at=None,
            patient_profile=None,
            doctor_profile=None,
        ),
        4: SimpleNamespace(
            id=4,
            email="patient@hms.local",
            full_name="Liam Carter",
            phone="555-0103",
            role="patient",
            is_active=True,
            last_login_at=None,
            patient_profile=SimpleNamespace(id=100),
            doctor_profile=None,
        ),
    }


def test_patient_rbac_and_ownership(client, monkeypatch):
    users = _fake_users()
    patients = {
        100: SimpleNamespace(
            id=100,
            user_id=4,
            mrn="HMS-P-00001",
            full_name="Liam Carter",
            phone="555-0103",
            email="patient@hms.local",
            date_of_birth=date(1992, 5, 14),
            gender="male",
            blood_group="O+",
            address="742 Evergreen Terrace",
            emergency_contact_name="Sophia",
            emergency_contact_phone="555-0199",
            allergies=None,
            medical_notes=None,
        ),
        200: SimpleNamespace(
            id=200,
            user_id=99,
            mrn="HMS-P-00002",
            full_name="Other Patient",
            phone="555-9999",
            email=None,
            date_of_birth=date(1985, 1, 1),
            gender="female",
            blood_group="A+",
            address=None,
            emergency_contact_name=None,
            emergency_contact_phone=None,
            allergies=None,
            medical_notes=None,
        ),
    }

    def fake_get(model, pk):
        if model.__name__ == "User":
            return users.get(pk)
        if model.__name__ == "Patient":
            return patients.get(pk)
        return None

    monkeypatch.setattr(db.session, "get", fake_get)
    monkeypatch.setattr(patient_service, "get_patient_appointments", lambda _pid: [])

    # Patient can view own profile, blocked from other patient & /patients/new
    with client.session_transaction() as sess:
        sess["user_id"] = 4
    assert client.get("/patients/100").status_code == 200
    assert client.get("/patients/100/edit").status_code == 200
    assert client.get("/patients/200").status_code == 403
    assert client.get("/patients/new").status_code == 403

    # Doctor can view patient, cannot edit demographics
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get("/patients/200").status_code == 200
    assert client.get("/patients/200/edit").status_code == 403

    # Receptionist can access create & edit forms
    with client.session_transaction() as sess:
        sess["user_id"] = 3
    assert client.get("/patients/new").status_code == 200
    assert client.get("/patients/200/edit").status_code == 200


def test_doctor_rbac_and_ownership(client, monkeypatch):
    users = _fake_users()
    doctors = {
        10: SimpleNamespace(
            id=10,
            user_id=2,
            department_id=1,
            license_number="MED-LIC-1042",
            specialization="Cardiology",
            qualification="MD",
            experience_years=10,
            consultation_fee=Decimal("150.00"),
            status="available",
            user=users[2],
            department=SimpleNamespace(id=1, name="Cardiology"),
            schedules=[],
        ),
        20: SimpleNamespace(
            id=20,
            user_id=999,
            department_id=1,
            license_number="MED-LIC-2000",
            specialization="Pediatrics",
            qualification="MD",
            experience_years=5,
            consultation_fee=Decimal("120.00"),
            status="available",
            user=SimpleNamespace(full_name="Dr. Other", email="other@hms.local", phone="555"),
            department=SimpleNamespace(id=1, name="Pediatrics"),
            schedules=[],
        ),
    }

    def fake_get(model, pk):
        if model.__name__ == "User":
            return users.get(pk)
        if model.__name__ == "Doctor":
            return doctors.get(pk)
        return None

    monkeypatch.setattr(db.session, "get", fake_get)
    monkeypatch.setattr(patient_service, "get_patient_appointments", lambda _pid: [])
    monkeypatch.setattr(doctor_service, "list_departments", lambda include_inactive=False: [])

    # Doctor can view & edit own profile, blocked from creating doctors or editing others
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get("/doctors/10").status_code == 200
    assert client.get("/doctors/10/edit").status_code == 200
    assert client.get("/doctors/20/edit").status_code == 403
    assert client.get("/doctors/new").status_code == 403
    assert client.post("/departments", data={"name": "Neurology"}).status_code == 403

    # Admin can access doctor creation
    with client.session_transaction() as sess:
        sess["user_id"] = 1
    assert client.get("/doctors/new").status_code == 200


def test_schedule_overlap_rejected(app, monkeypatch):
    existing = [
        SimpleNamespace(day_of_week=0, start_time=time(9, 0), end_time=time(13, 0), is_active=True)
    ]

    class FakeQuery:
        def filter_by(self, **_kwargs):
            return self

        def all(self):
            return existing

    fake_doctor = SimpleNamespace(id=10)
    fake_actor = SimpleNamespace(id=1)

    with app.app_context():
        monkeypatch.setattr(doctor_service.DoctorSchedule, "query", FakeQuery())
        with pytest.raises(DoctorError, match="overlaps"):
            doctor_service.add_schedule_slot(
                fake_doctor,
                day_of_week=0,
                start_time_str="12:00",
                end_time_str="15:00",
                slot_duration_mins=20,
                actor_user=fake_actor,
            )
