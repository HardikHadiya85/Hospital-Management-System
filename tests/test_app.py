"""Core application startup, configuration, and production WSGI tests."""

import pytest
from werkzeug.middleware.proxy_fix import ProxyFix

from app import create_app
from config import ProductionConfig, build_mysql_uri


def test_app_configures_sqlalchemy_from_env(app):
    assert app.config["SQLALCHEMY_DATABASE_URI"].startswith("mysql+pymysql://")
    assert app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] is False


def test_build_mysql_uri_encodes_pythonanywhere_db_name(monkeypatch):
    monkeypatch.setenv("DB_USER", "hardik")
    monkeypatch.setenv("DB_PASSWORD", "p@ss:word")
    monkeypatch.setenv("DB_HOST", "hardik.mysql.pythonanywhere-services.com")
    monkeypatch.setenv("DB_PORT", "3306")
    monkeypatch.setenv("DB_NAME", "hardik$hospital_hms")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    uri = build_mysql_uri()
    assert "hardik:p%40ss%3Aword@hardik.mysql.pythonanywhere-services.com:3306/hardik%24hospital_hms" in uri


def test_production_requires_non_default_secret_and_enables_proxy_fix(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "dev-only-change-before-production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "a-very-strong-production-secret-key")
    prod_app = create_app("production")
    assert isinstance(prod_app.wsgi_app, ProxyFix)
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True


def test_root_redirects_to_login_when_unauthenticated(client):
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_health_endpoint_responds(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["ok"] is True
    assert payload["app"] == "CareCore HMS"
    assert "database" in payload
