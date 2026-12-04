"""Idempotent database seeding for initial departments and demo role accounts."""

from datetime import date, time

from flask import current_app

from extensions import db
from models import Department, Doctor, DoctorSchedule, Patient, User
from utils.security import hash_password


def seed_initial_data() -> dict[str, int]:
    """Seed reference departments and demo role accounts if missing."""
    rounds = int(current_app.config.get("BCRYPT_ROUNDS", 12))
    created = {"departments": 0, "users": 0}

    default_departments = [
        ("General Medicine", "Primary care, acute illness evaluation, and chronic disease management."),
        ("Cardiology", "Heart and vascular diagnostics, preventive care, and interventional consultations."),
        ("Pediatrics", "Infant, child, and adolescent outpatient and preventive care."),
        ("Orthopedics", "Musculoskeletal injuries, joint care, and rehabilitation."),
        ("Dermatology", "Skin, hair, and nail diagnostics and treatments."),
    ]
    for dept_name, desc in default_departments:
        if Department.query.filter_by(name=dept_name).first() is None:
            db.session.add(Department(name=dept_name, description=desc, is_active=True))
            created["departments"] += 1
    db.session.flush()

    demo_accounts = [
        ("admin@hms.local", "Admin@1234", "System Administrator", "+1-555-0100", "admin"),
        ("doctor@hms.local", "Doctor@1234", "Dr. Elena Vance", "+1-555-0101", "doctor"),
        ("reception@hms.local", "Reception@1234", "Maya Lin", "+1-555-0102", "receptionist"),
        ("patient@hms.local", "Patient@1234", "Liam Carter", "+1-555-0103", "patient"),
    ]
    user_map: dict[str, User] = {}
    for email, raw_password, full_name, phone, role in demo_accounts:
        existing = User.query.filter_by(email=email).first()
        if existing is None:
            existing = User(
                email=email,
                password_hash=hash_password(raw_password, rounds=rounds),
                full_name=full_name,
                phone=phone,
                role=role,
                is_active=True,
            )
            db.session.add(existing)
            created["users"] += 1
        user_map[role] = existing
    db.session.flush()

    # Ensure sample doctor profile & Mon-Fri schedule
    cardio = Department.query.filter_by(name="Cardiology").first()
    doc_user = user_map["doctor"]
    if cardio and Doctor.query.filter_by(user_id=doc_user.id).first() is None:
        doctor = Doctor(
            user_id=doc_user.id,
            department_id=cardio.id,
            license_number="MED-LIC-1042",
            specialization="Interventional Cardiology",
            qualification="MD, FACC",
            experience_years=11,
            consultation_fee=150.00,
            status="available",
        )
        db.session.add(doctor)
        db.session.flush()

        for day in range(0, 5):
            db.session.add(
                DoctorSchedule(
                    doctor_id=doctor.id,
                    day_of_week=day,
                    start_time=time(9, 0),
                    end_time=time(13, 0),
                    slot_duration_mins=20,
                    is_active=True,
                )
            )

    # Ensure sample patient profile
    pat_user = user_map["patient"]
    if Patient.query.filter_by(user_id=pat_user.id).first() is None:
        db.session.add(
            Patient(
                user_id=pat_user.id,
                mrn="HMS-P-00001",
                full_name="Liam Carter",
                phone="+1-555-0103",
                email="patient@hms.local",
                date_of_birth=date(1992, 5, 14),
                gender="male",
                blood_group="O+",
                address="742 Evergreen Terrace, Suite 4B",
                emergency_contact_name="Sophia Carter",
                emergency_contact_phone="+1-555-0199",
            )
        )

    db.session.commit()
    return created
