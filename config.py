import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")
DATABASE = os.environ.get("DATABASE", os.path.join(BASE_DIR, "scholarship.db"))
UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))

# Hard cap on a whole request (Flask rejects bigger ones with HTTP 413)
MAX_CONTENT_LENGTH = 5 * 1024 * 1024
# Cap on a single uploaded document
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024

# Session cookie hardening
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_LIFETIME_HOURS = 8
