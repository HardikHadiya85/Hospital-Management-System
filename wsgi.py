"""WSGI entry point for PythonAnywhere and production WSGI servers."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from app import create_app  # noqa: E402

application = create_app(os.environ.get("FLASK_ENV", "production"))
