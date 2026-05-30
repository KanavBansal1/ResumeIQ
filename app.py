"""
ResumeIQ — Flask application entry point.

Start the server:
    python app.py

Environment variables (all optional — fall back to safe defaults):
    FLASK_ENV          development | production | testing  (default: development)
    SECRET_KEY         overrides the default secret key
    DATABASE_URL       SQLite URI  (default: sqlite:///resumeiq.db)
    LOG_LEVEL          DEBUG | INFO | WARNING | ERROR       (default: INFO)
    PORT               TCP port to bind                    (default: 5000)
"""

import os
import sys
import logging
import subprocess
from pathlib import Path

from flask import Flask, jsonify
from flask_cors import CORS


# ─────────────────────────────────────────────────────────────────────────────
# Logging — configured before any other import so every module sees it
# ─────────────────────────────────────────────────────────────────────────────

def _bootstrap_logging(level: str = "INFO") -> None:
    """Set up a clean console + file handler before Flask takes over."""
    numeric = getattr(logging, level.upper(), logging.INFO)
    fmt = "%(asctime)s  %(levelname)-8s  %(name)-30s  %(message)s"
    date_fmt = "%Y-%m-%d %H:%M:%S"

    root = logging.getLogger()
    root.setLevel(numeric)

    # Console handler (always)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(numeric)
    ch.setFormatter(logging.Formatter(fmt, date_fmt))
    root.addHandler(ch)

    # File handler (best-effort — skip on read-only FS)
    log_file = Path(__file__).parent / "resumeiq.log"
    try:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(numeric)
        fh.setFormatter(logging.Formatter(fmt, date_fmt))
        root.addHandler(fh)
    except OSError as exc:
        root.warning("Could not open log file %s: %s", log_file, exc)

    # Silence noisy third-party loggers
    for lib in (
        "urllib3", "sentence_transformers", "transformers",
        "torch", "filelock", "huggingface_hub", "tqdm",
    ):
        logging.getLogger(lib).setLevel(logging.WARNING)


_bootstrap_logging(os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# spaCy model bootstrap
# ─────────────────────────────────────────────────────────────────────────────

def _ensure_spacy_model(model_name: str = "en_core_web_sm") -> None:
    """Download the spaCy model if it is not already installed."""
    try:
        import spacy  # noqa: PLC0415
        spacy.load(model_name)
        logger.info("spaCy model '%s' is available.", model_name)
    except OSError:
        logger.warning(
            "spaCy model '%s' not found — downloading now (one-time setup)…",
            model_name,
        )
        result = subprocess.run(
            [sys.executable, "-m", "spacy", "download", model_name],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            logger.info("spaCy model '%s' downloaded successfully.", model_name)
        else:
            logger.error(
                "Failed to download spaCy model '%s'.\n%s",
                model_name,
                result.stderr,
            )
    except ImportError:
        logger.error(
            "spaCy is not installed. Run: pip install spacy"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Directory bootstrap
# ─────────────────────────────────────────────────────────────────────────────

def _ensure_directories(cfg) -> None:
    """Create upload and reports directories if they do not exist."""
    dirs = [
        Path(cfg.UPLOAD_FOLDER),
        Path(cfg.REPORTS_FOLDER),
    ]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        logger.debug("Directory ready: %s", d)


# ─────────────────────────────────────────────────────────────────────────────
# Application factory
# ─────────────────────────────────────────────────────────────────────────────

def create_app(env=None) -> Flask:
    """
    Flask application factory.

    Parameters
    ----------
    env : environment name — ``development``, ``production``, or ``testing``.
          Falls back to the ``FLASK_ENV`` environment variable, then
          ``development``.

    Returns
    -------
    Configured :class:`flask.Flask` instance.
    """
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    # ── Config ────────────────────────────────────────────────────────────────
    from config import get_config, configure_logging  # noqa: PLC0415

    cfg_class = get_config(env or os.environ.get("FLASK_ENV"))
    app.config.from_object(cfg_class)

    # Re-apply logging with the level that config declares
    configure_logging(cfg_class)

    logger.info(
        "Starting ResumeIQ  [env=%s  debug=%s]",
        env or os.environ.get("FLASK_ENV", "development"),
        app.config.get("DEBUG", False),
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    # ── Database ──────────────────────────────────────────────────────────────
    from models.database import init_db  # noqa: PLC0415

    init_db(app)
    logger.info(
        "Database ready: %s",
        app.config.get("SQLALCHEMY_DATABASE_URI", "").split("///")[-1],
    )

    # ── Blueprints ────────────────────────────────────────────────────────────
    from routes import register_blueprints  # noqa: PLC0415

    register_blueprints(app)
    logger.info(
        "Blueprints registered: %s",
        [r.name for r in app.blueprints.values()],
    )

    # ── Filesystem setup ──────────────────────────────────────────────────────
    _ensure_directories(cfg_class)

    # ── Global error handlers ─────────────────────────────────────────────────
    _register_error_handlers(app)

    # ── Request / response hooks ──────────────────────────────────────────────
    _register_hooks(app)

    return app


# ─────────────────────────────────────────────────────────────────────────────
# Error handlers
# ─────────────────────────────────────────────────────────────────────────────

def _register_error_handlers(app: Flask) -> None:

    @app.errorhandler(400)
    def bad_request(exc):
        return _json_error("Bad request.", 400, str(exc))

    @app.errorhandler(401)
    def unauthorised(exc):
        return _json_error("Authentication required.", 401)

    @app.errorhandler(403)
    def forbidden(exc):
        return _json_error("Access forbidden.", 403)

    @app.errorhandler(404)
    def not_found(exc):
        # Return JSON for API routes; HTML for page routes
        from flask import request  # noqa: PLC0415

        if request.path.startswith("/api/"):
            return _json_error(f"Resource not found: {request.path}", 404)
        # Render a simple inline 404 for page routes (no template required)
        return (
            "<h2>404 — Page Not Found</h2>"
            "<p><a href='/'>Return to ResumeIQ</a></p>",
            404,
        )

    @app.errorhandler(405)
    def method_not_allowed(exc):
        return _json_error("Method not allowed.", 405)

    @app.errorhandler(413)
    def request_entity_too_large(exc):
        max_mb = app.config.get("MAX_CONTENT_LENGTH", 10 * 1024 * 1024) // (1024 * 1024)
        return _json_error(f"File too large. Maximum allowed size is {max_mb} MB.", 413)

    @app.errorhandler(422)
    def unprocessable(exc):
        return _json_error("Unprocessable request.", 422, str(exc))

    @app.errorhandler(500)
    def internal_error(exc):
        logger.exception("Unhandled server error: %s", exc)
        return _json_error("Internal server error.", 500)


def _json_error(message: str, status: int, detail: str = "") -> tuple:
    payload = {"error": message, "status": status}
    if detail:
        payload["detail"] = detail
    return jsonify(payload), status


# ─────────────────────────────────────────────────────────────────────────────
# Request / response hooks
# ─────────────────────────────────────────────────────────────────────────────

def _register_hooks(app: Flask) -> None:

    @app.after_request
    def add_security_headers(response):
        """Attach a minimal set of security headers to every response."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Allow inline scripts/styles for the frontend (relax CSP in development)
        if not app.config.get("TESTING"):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' cdn.jsdelivr.net cdnjs.cloudflare.com; "
                "style-src 'self' 'unsafe-inline' cdn.jsdelivr.net cdnjs.cloudflare.com fonts.googleapis.com; "
                "font-src 'self' fonts.gstatic.com cdn.jsdelivr.net; "
                "img-src 'self' data:; "
                "connect-src 'self';",
            )
        return response

    @app.before_request
    def log_request():
        from flask import request  # noqa: PLC0415

        if not request.path.startswith("/static"):
            logger.debug("→ %s %s", request.method, request.path)


# ─────────────────────────────────────────────────────────────────────────────
# CLI commands
# ─────────────────────────────────────────────────────────────────────────────

def _register_cli(app: Flask) -> None:
    """Register Flask CLI commands (accessible via `flask <command>`)."""

    @app.cli.command("init-db")
    def init_db_cmd():
        """Drop and recreate all database tables."""
        from models.database import db  # noqa: PLC0415

        db.drop_all()
        db.create_all()
        click_echo("Database initialised.")

    @app.cli.command("download-spacy")
    def download_spacy_cmd():
        """Download the spaCy English model."""
        _ensure_spacy_model(app.config.get("SPACY_MODEL", "en_core_web_sm"))
        click_echo("Done.")

    @app.cli.command("routes")
    def list_routes_cmd():
        """Print all registered routes."""
        from flask import current_app  # noqa: PLC0415

        rules = sorted(current_app.url_map.iter_rules(), key=lambda r: r.rule)
        for rule in rules:
            methods = ",".join(sorted(rule.methods - {"HEAD", "OPTIONS"}))
            click_echo(f"{methods:20s}  {rule.rule}")


def click_echo(msg: str) -> None:
    """Safe print that works with or without Click installed."""
    try:
        import click  # noqa: PLC0415
        click.echo(msg)
    except ImportError:
        print(msg)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

# Build the application at import time so that `flask run` (which imports this
# module) also gets a fully configured app.
app = create_app()
_register_cli(app)


def _print_startup_banner(host: str, port: int, debug: bool) -> None:
    env = os.environ.get("FLASK_ENV", "development")
    banner = f"""
╔══════════════════════════════════════════════════════╗
║              ResumeIQ — AI Resume Analyzer           ║
╠══════════════════════════════════════════════════════╣
║  URL      →  http://{host}:{port:<5}                   ║
║  Env      →  {env:<38}  ║
║  Debug    →  {str(debug):<38}  ║
║  Docs     →  http://{host}:{port}/api/stats             ║
╚══════════════════════════════════════════════════════╝
"""
    print(banner, flush=True)


if __name__ == "__main__":
    host  = os.environ.get("HOST",  "0.0.0.0")
    port  = int(os.environ.get("PORT", 5000))
    debug = app.config.get("DEBUG", True)

    # Ensure spaCy model is available before serving the first request
    spacy_model = app.config.get("SPACY_MODEL", "en_core_web_sm")
    _ensure_spacy_model(spacy_model)

    _print_startup_banner(
        host="127.0.0.1" if host == "0.0.0.0" else host,
        port=port,
        debug=debug,
    )

    app.run(
        host=host,
        port=port,
        debug=debug,
        use_reloader=debug,       # auto-reload on file change in dev
        threaded=True,            # handle concurrent requests
    )
