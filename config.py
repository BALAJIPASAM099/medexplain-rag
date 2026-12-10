"""Central configuration for MedExplain-RAG.

Every tunable lives here so the rest of the codebase never reads os.environ
directly. Values come from .env (loaded via python-dotenv) with sane defaults
so the project runs out of the box even before a Gemini key is supplied.
"""
from pathlib import Path
import os

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")


def _flag(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _number(name, default, cast=int):
    try:
        return cast(os.getenv(name, default))
    except (TypeError, ValueError):
        return cast(default)


# --- Paths ----------------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
INSTANCE_DIR = BASE_DIR / "instance"
# Runtime artefacts (index cache, trained model, database) live in instance/,
# which is gitignored and safe to delete - everything in it is rebuilt.
INDEX_DIR = INSTANCE_DIR / "faiss_index"
MODEL_DIR = INSTANCE_DIR / "models"

KNOWLEDGE_PATH = DATA_DIR / "medical_knowledge.json"
MEDICINES_PATH = DATA_DIR / "medicines.json"
DB_PATH = INSTANCE_DIR / "medexplain.sqlite3"
CONDITIONS_PATH = DATA_DIR / "disease_symptoms.csv"
OUTCOME_DATASET_PATH = DATA_DIR / "diesease_symptoms.csv.csv"
OUTCOME_MODEL_PATH = MODEL_DIR / "outcome_model.joblib"

INDEX_PATH = INDEX_DIR / "medical.index"
INDEX_VECTORS_PATH = INDEX_DIR / "vectors.npy"
INDEX_MANIFEST_PATH = INDEX_DIR / "manifest.json"

# --- Gemini ---------------------------------------------------------------
PLACEHOLDER_KEYS = {"", "your_key_here", "changeme", "none", "null"}

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "models/gemini-embedding-001").strip()


def gemini_enabled():
    """True when a real-looking Gemini key is configured."""
    return GEMINI_API_KEY.lower() not in PLACEHOLDER_KEYS


# --- Retrieval ------------------------------------------------------------
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "auto").strip().lower()
LOCAL_EMBED_MODEL = os.getenv("LOCAL_EMBED_MODEL", "all-MiniLM-L6-v2").strip()
RAG_TOP_K = _number("RAG_TOP_K", 4)
RAG_MIN_SCORE = _number("RAG_MIN_SCORE", 0.18, float)

# --- App ------------------------------------------------------------------
FLASK_DEBUG = _flag("FLASK_DEBUG", True)
HOST = os.getenv("HOST", "127.0.0.1")
PORT = _number("PORT", 5000)
MAX_UPLOAD_MB = _number("MAX_UPLOAD_MB", 8)
MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/heic"}
MAX_IMAGES = 4
MAX_MESSAGE_CHARS = 2000
MAX_NOTE_CHARS = 500
MIN_PASSWORD_CHARS = 8
MAX_PASSWORD_CHARS = 128
TRIAGE_LEVELS = ("emergency", "urgent", "routine", "self-care")

DISCLAIMER = (
    "MedExplain-RAG provides general health information for education only. "
    "It is not a diagnosis and does not replace assessment by a licensed clinician."
)


# --- Flask ----------------------------------------------------------------
def _secret_key():
    """SECRET_KEY from the environment, else a random key persisted in instance/.

    Never hard-coded: a fresh checkout generates its own key on first run, so
    sessions survive restarts without a secret ever living in the repository.
    """
    configured = (os.getenv("SECRET_KEY") or "").strip()
    if configured and configured.lower() not in PLACEHOLDER_KEYS | {"change-me"}:
        return configured

    key_file = INSTANCE_DIR / "secret_key"
    try:
        return key_file.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        import secrets

        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        key = secrets.token_hex(32)
        key_file.write_text(key, encoding="utf-8")
        return key


class Config:
    SECRET_KEY = _secret_key()
    MAX_CONTENT_LENGTH = MAX_CONTENT_LENGTH
    JSON_SORT_KEYS = False

    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{DB_PATH.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SESSION_COOKIE_NAME = "medexplain_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _flag("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 365

    # The CSRF token lives as long as the session; a chat left open for an
    # afternoon should not start failing.
    WTF_CSRF_TIME_LIMIT = None


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-only-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
