import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def normalize_db_url(url):
    """Accept the plain URLs hosts hand out and use the installed driver (psycopg2).

    SQLAlchemy 2.1 maps a bare "postgresql://" to psycopg 3, which is not installed.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def require_ssl_for_supabase(url):
    """Supabase databases are reached over the internet, so always connect with SSL."""
    if "supabase." in url and "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def _database_url():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///" + os.path.join(BASE_DIR, "instance", "campus_food.db")
    return require_ssl_for_supabase(normalize_db_url(url))


def _engine_options():
    # pool_pre_ping and pool_recycle replace connections a hosted database or its pooler closed while idle.
    options = {"pool_pre_ping": True, "pool_recycle": 300}
    # DB_POOL_SIZE keeps the app under a hosted plan's connection limit (Supabase free: keep it small).
    if os.environ.get("DB_POOL_SIZE") and os.environ.get("DATABASE_URL", "").strip():
        options["pool_size"] = int(os.environ["DB_POOL_SIZE"])
        options["max_overflow"] = int(os.environ.get("DB_MAX_OVERFLOW", "2"))
    return options


class Config:
    # Unset: a random key is generated at start-up (sessions end on restart). Always set it in production.
    SECRET_KEY = os.environ.get("SECRET_KEY") or None
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options()

    # NFR-SEC-05: end the session after 60 minutes without activity.
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=60)
    SESSION_REFRESH_EACH_REQUEST = True
    # Browsers share cookies between ports on one host, so two copies on localhost need different names.
    SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME", "campus_eats_session")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    REMEMBER_COOKIE_DURATION = timedelta(seconds=0)

    WTF_CSRF_TIME_LIMIT = None
    LOG_DIR = os.environ.get("LOG_DIR", os.path.join(BASE_DIR, "logs"))
    # Vendor-uploaded menu photos. Kept outside the code so a rebuild or redeploy doesn't lose them.
    UPLOAD_DIR = os.environ.get("UPLOAD_DIR", os.path.join(BASE_DIR, "instance", "uploads"))
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # largest request (a photo upload) the app will read

    # Students must register with an address on this domain (data dictionary: users.email).
    STUDENT_EMAIL_DOMAIN = os.environ.get("STUDENT_EMAIL_DOMAIN", "giki.edu.pk")

    # Pending orders the outlet hasn't accepted after this long become Missed.
    MISSED_AFTER_MINUTES = int(os.environ.get("MISSED_AFTER_MINUTES", 120))
    # How often (at most) a request runs that check.
    MISSED_CHECK_SECONDS = 60


class TestConfig(Config):
    TESTING = True
    # Set TEST_DATABASE_URL to run the suite against PostgreSQL (CI does this).
    SQLALCHEMY_DATABASE_URI = normalize_db_url(os.environ.get("TEST_DATABASE_URL", "").strip()) or "sqlite://"
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test"
