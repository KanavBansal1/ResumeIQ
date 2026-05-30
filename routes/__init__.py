"""Blueprint registry for ResumeIQ."""

from routes.main import main_bp
from routes.resume import resume_bp
from routes.analysis import analysis_bp
from routes.interview import interview_bp
from routes.chatbot import chatbot_bp

__all__ = ["main_bp", "resume_bp", "analysis_bp", "interview_bp", "chatbot_bp"]


def register_blueprints(app) -> None:
    """Register all application blueprints."""
    app.register_blueprint(main_bp)
    app.register_blueprint(resume_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(interview_bp)
    app.register_blueprint(chatbot_bp)
