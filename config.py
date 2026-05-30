import os
import logging
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    # ── Security ──────────────────────────────────────────────────────────────
    SECRET_KEY = os.environ.get("SECRET_KEY", "resumeiq-dev-secret-key-change-in-production")

    # ── Database ──────────────────────────────────────────────────────────────
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'resumeiq.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # ── File Uploads ──────────────────────────────────────────────────────────
    UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
    ALLOWED_EXTENSIONS = {"pdf"}
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB hard limit

    # ── Reports ───────────────────────────────────────────────────────────────
    REPORTS_FOLDER = BASE_DIR / "reports"

    # ── NLP / ML Models ───────────────────────────────────────────────────────
    SPACY_MODEL = "en_core_web_sm"
    SENTENCE_TRANSFORMER_MODEL = "all-MiniLM-L6-v2"

    # ── ATS Scoring Weights (must sum to 1.0) ─────────────────────────────────
    ATS_WEIGHTS = {
        "keyword_match":        0.25,
        "semantic_similarity":  0.30,
        "section_completeness": 0.20,
        "formatting":           0.10,
        "skill_match":          0.15,
    }

    # ── Keyword Stuffing ──────────────────────────────────────────────────────
    STUFFING_THRESHOLD = 5         # max occurrences of a single keyword
    STUFFING_PENALTY_PER_WORD = 2  # ATS points deducted per stuffed keyword

    # ── Logging ───────────────────────────────────────────────────────────────
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    LOG_FILE = BASE_DIR / "resumeiq.log"
    LOG_FORMAT = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s"
    LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class DevelopmentConfig(Config):
    DEBUG = True
    TESTING = False


class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    SECRET_KEY = os.environ.get("SECRET_KEY", Config.SECRET_KEY)


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    UPLOAD_FOLDER = BASE_DIR / "tests" / "uploads"


config_map = {
    "development": DevelopmentConfig,
    "production":  ProductionConfig,
    "testing":     TestingConfig,
    "default":     DevelopmentConfig,
}


def get_config(env=None) -> Config:
    """Return the config class for the given environment name."""
    key = (env or os.environ.get("FLASK_ENV", "default")).lower()
    return config_map.get(key, DevelopmentConfig)


def configure_logging(cfg: Config) -> None:
    """Apply logging configuration globally."""
    level = getattr(logging, cfg.LOG_LEVEL.upper(), logging.INFO)

    handlers = [logging.StreamHandler()]

    try:
        file_handler = logging.FileHandler(cfg.LOG_FILE, encoding="utf-8")
        handlers.append(file_handler)
    except OSError:
        pass  # skip if path not writable

    logging.basicConfig(
        level=level,
        format=cfg.LOG_FORMAT,
        datefmt=cfg.LOG_DATE_FORMAT,
        handlers=handlers,
    )

    # Suppress noisy third-party loggers
    for lib in ("urllib3", "sentence_transformers", "transformers", "torch"):
        logging.getLogger(lib).setLevel(logging.WARNING)
