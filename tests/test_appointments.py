"""Tests for appointment slot computation, booking conflict guards, RBAC, and consultations."""

from datetime import date, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from extensions import db
from services import appointment_service
from services.appointment_service import AppointmentError


def test_slot_generation_marks_booked_slots_unavailable(app, monkeypatch):
    # Pick the next Monday so weekday == 0
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7 or 7
    target = today + timedelta(days=days_ahead)

    fake_doc = SimpleNamespace(id=1, status="available")
    fake_windows = [
        SimpleNamespace(start_time=time(9, 0), end_time=time(10, 0), slot_duration_mins=20)
    ]
    fake_existing = [
        SimpleNamespace(start_time=time(9, 20), end_time=time(9, 40))
    ]

    class FakeScheduleQuery:
        def filter_by(self, **_kwargs):
            return self

        def order_by(self, *_args):
            return self

        def all(self):
            return fake_windows

    class FakeApptQuery:
        def filter(self, *_args):
            return self

        def all(self):
            return fake_existing

    with app.app_context():
        monkeypatch.setattr(db.session, "get", lambda _m, _id: fake_doc)
        monkeypatch.setattr(appointment_service.DoctorSchedule, "query", FakeScheduleQuery())
        monkeypatch.setattr(appointment_service.Appointment, "query", FakeApptQuery())

        slots = appointment_service.get_available_slots(1, target)

    assert len(slots) == 3
    assert slots[0] == {"start": "09:00", "end": "09:20", "available": True, "state": "available"}
    assert slots[1] == {"start": "09:20", "end": "09:40", "available": False, "state": "booked"}
    assert slots[2] == {"start": "09:40", "end": "10:00", "available": True, "state": "available"}


def test_double_booking_rejected(app, monkeypatch):
    today = date.today()
    target = today + timedelta(days=1)

    fake_patient = SimpleNamespace(id=100)
    fake_doctor = SimpleNamespace(id=1, status="available")
    fake_actor = SimpleNamespace(id=3, role="receptionist", patient_profile=None)

    def fake_get(model, pk):
        if model.__name__ == "Patient":
            return fake_patient if pk == 100 else None
        if model.__name__ == "Doctor":
            return fake_doctor if pk == 1 else None
        return None

    class FakeConflictQuery:
        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [SimpleNamespace(id=999)]

    with app.app_context():
        monkeypatch.setattr(db.session, "get", fake_get)
        monkeypatch.setattr(
            appointment_service,
            "get_available_slots",
            lambda _did, _dt: [{"start": "09:00", "end": "09:20", "available": True, "state": "available"}],
        )
        monkeypatch.setattr(appointment_service.Appointment, "query", FakeConflictQuery())

        with pytest.raises(AppointmentError, match="just been booked"):
            appointment_service.book_appointment(
                patient_id=100,
                doctor_id=1,
                appointment_date_str=target.isoformat(),
                start_time_str="09:00",
                reason="Checkup",
                actor_user=fake_actor,
            )


def test_status_transition_rbac(app, monkeypatch):
    monkeypatch.setattr(db.session, "add", lambda _obj: None)
    monkeypatch.setattr(db.session, "commit", lambda: None)

    appt = SimpleNamespace(id=5, doctor_id=10, patient_id=100, status="scheduled", cancellation_reason=None)
    patient_actor = SimpleNamespace(role="patient", id=4, patient_profile=SimpleNamespace(id=100))
    reception_actor = SimpleNamespace(role="receptionist", id=3)

    with app.app_context():
        with pytest.raises(AppointmentError, match="permission"):
            appointment_service.transition_status(appt, "checked_in", actor_user=patient_actor)

        updated = appointment_service.transition_status(appt, "checked_in", actor_user=reception_actor)
        assert updated.status == "checked_in"


def test_appointment_and_consultation_route_rbac(app, client, monkeypatch):
    users = {
        2: SimpleNamespace(
            id=2,
            email="doc@hms.local",
            full_name="Dr. Vance",
            phone="555",
            role="doctor",
            is_active=True,
            last_login_at=None,
            doctor_profile=SimpleNamespace(id=10),
            patient_profile=None,
        ),
        4: SimpleNamespace(
            id=4,
            email="pat@hms.local",
            full_name="Liam",
            phone="555",
            role="patient",
            is_active=True,
            last_login_at=None,
            doctor_profile=None,
            patient_profile=SimpleNamespace(id=100),
        ),
    }
    appt = SimpleNamespace(
        id=1,
        appointment_code="APT-20261202-0001",
        patient_id=100,
        doctor_id=10,
        appointment_date=date.today(),
        start_time=time(9, 0),
        end_time=time(9, 20),
        token_number=1,
        reason="Annual exam",
        status="scheduled",
        cancellation_reason=None,
        consultation=None,
        patient=SimpleNamespace(
            id=100,
            mrn="HMS-P-00001",
            full_name="Liam",
            gender="male",
            blood_group="O+",
            allergies=None,
            medical_notes=None,
        ),
        doctor=SimpleNamespace(
            id=10,
            consultation_fee=Decimal("150.00"),
            user=SimpleNamespace(full_name="Dr. Vance"),
            department=SimpleNamespace(name="Cardiology"),
        ),
    )

    def fake_get(model, pk):
        if model.__name__ == "User":
            return users.get(pk)
        if model.__name__ == "Appointment":
            return appt if pk == 1 else None
        return None

    class FakeConsultQuery:
        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def limit(self, _n):
            return self

        def all(self):
            return []

    monkeypatch.setattr(db.session, "get", fake_get)
    with app.app_context():
        monkeypatch.setattr(appointment_service.Consultation, "query", FakeConsultQuery())

        # Patient can view own appointment, blocked from /consult
        with client.session_transaction() as sess:
            sess["user_id"] = 4
        assert client.get("/appointments/1").status_code == 200
        assert client.get("/appointments/1/consult").status_code == 403

        # Doctor cannot access /appointments/book, CAN open own consultation
        with client.session_transaction() as sess:
            sess["user_id"] = 2
        assert client.get("/appointments/book").status_code == 403
        assert client.get("/appointments/1/consult").status_code == 200
