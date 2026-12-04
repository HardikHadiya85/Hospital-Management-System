"""SQLAlchemy ORM models package."""

from extensions import db
from models.billing import Invoice, InvoiceItem, Payment
from models.clinical import Appointment, Consultation
from models.hospital import Department, Doctor, DoctorSchedule, Patient
from models.pharmacy import Medicine, Prescription, PrescriptionItem, StockTransaction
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
    "Medicine",
    "Prescription",
    "PrescriptionItem",
    "StockTransaction",
    "Invoice",
    "InvoiceItem",
    "Payment",
]
