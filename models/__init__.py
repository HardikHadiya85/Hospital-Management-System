"""SQLAlchemy ORM models package."""

from extensions import db
from models.clinical import Appointment, Consultation
from models.hospital import Department, Doctor, DoctorSchedule, Patient
from models.user import AuditLog, User

__all__ = [
    "db",
    "User",
    "AuditLog",
    "Department",
    "Doctor",
    "DoctorSchedule",
    "Patient",
    "Appointment",
    "Consultation",
]
