"""Application configuration loaded from environment variables."""

from datetime import timedelta
import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def build_mysql_uri(db_name_override: str | None = None) -> str:
    """Construct a SQLAlchemy MySQL URI from environment variables."""
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url and not db_name_override:
        return explicit_url

    user = quote_plus(os.environ.get("DB_USER", "root"))
    password = quote_plus(os.environ.get("DB_PASSWORD", ""))
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "3306")
    db_name = quote_plus(db_name_override or os.environ.get("DB_NAME", "hospital_hms"))
    unix_socket = os.environ.get("DB_UNIX_SOCKET", "").strip()

    auth = f"{user}:{password}" if password else user
    base_uri = f"mysql+pymysql://{auth}@{host}:{port}/{db_name}?charset=utf8mb4"
    if unix_socket:
        base_uri += f"&unix_socket={quote_plus(unix_socket)}"
    return base_uri


class BaseConfig:
    """Shared Flask and SQLAlchemy configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-before-production")
    WTF_CSRF_ENABLED = _as_bool(os.environ.get("WTF_CSRF_ENABLED"), default=True)
    WTF_CSRF_TIME_LIMIT = 3600

    # Session Cookie Hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(os.environ.get("SESSION_COOKIE_SECURE"), default=False)
    PERMANENT_SESSION_LIFETIME = timedelta(
        minutes=int(os.environ.get("SESSION_LIFETIME_MINUTES", "480"))
    )

    # SQLAlchemy & MySQL Configuration
    SQLALCHEMY_DATABASE_URI = build_mysql_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Password Hashing Cost Factor
    BCRYPT_ROUNDS = int(os.environ.get("BCRYPT_ROUNDS", "12"))
    TRUST_PROXY = _as_bool(os.environ.get("TRUST_PROXY"), default=False)


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True


class TestingConfig(BaseConfig):
    """Automated testing configuration."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    BCRYPT_ROUNDS = 4
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "TEST_DATABASE_URL",
        build_mysql_uri(db_name_override=os.environ.get("TEST_DB_NAME", "hospital_hms_test")),
    )


class ProductionConfig(BaseConfig):
    """Production configuration."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    TRUST_PROXY = _as_bool(os.environ.get("TRUST_PROXY"), default=True)


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name: str | None = None):
    """Return the config class matching FLASK_ENV."""
    selected = (env_name or os.environ.get("FLASK_ENV", "development")).strip().lower()
    return CONFIG_MAP.get(selected, DevelopmentConfig)
