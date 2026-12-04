"""SQLAlchemy models for user authentication and security audit logs."""

from sqlalchemy.dialects.mysql import BIGINT, ENUM, INTEGER, JSON

from extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    email = db.Column(db.String(190), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(25), nullable=True)
    role = db.Column(
        ENUM("admin", "doctor", "receptionist", "patient", name="user_roles"),
        nullable=False,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
        nullable=False,
    )

    patient_profile = db.relationship("Patient", back_populates="user", uselist=False)
    doctor_profile = db.relationship("Doctor", back_populates="user", uselist=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "phone": self.phone,
            "role": self.role,
            "is_active": self.is_active,
            "last_login_at": self.last_login_at,
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(60), nullable=False)
    entity_id = db.Column(BIGINT(unsigned=True), nullable=True)
    details_json = db.Column(JSON, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp(), nullable=False)
