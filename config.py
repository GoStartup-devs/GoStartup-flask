"""Application configuration.

Values are read from environment variables. A local ``.env`` file (see
``.env.example``) is loaded with python-dotenv; variables that are already set
in the environment take precedence over the file, so for example

    DB_NAME=gostartup_dev python run.py

runs the app against the development copy of the database.
"""
import os

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    # Flask
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # PostgreSQL connection settings
    DB_HOST = os.environ.get("DB_HOST", "localhost")
    DB_PORT = int(os.environ.get("DB_PORT", "5432"))
    DB_NAME = os.environ.get("DB_NAME", "gostartup")
    DB_USER = os.environ.get("DB_USER", "postgres")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")

    # Security: every POST form must carry the CSRF token (see app/security.py).
    # Test scripts may set this to False.
    CSRF_ENABLED = True

    # Page sizes used by the paginated pages
    PROJECTS_PER_PAGE = 12
    STUDENTS_PER_PAGE = 20
    NOTIFICATIONS_PER_PAGE = 20
