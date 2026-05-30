"""Interview preparation routes for ResumeIQ."""

import logging
import re

from flask import Blueprint, request, jsonify, current_app

from models.database import db, Resume, JobDescription, AnalysisResult, InterviewSession
from services.interview_engine import InterviewEngine
from services.resume_parser import ResumeParser

logger = logging.getLogger(__name__)

interview_bp = Blueprint("interview", __name__, url_prefix="/api/interview")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

COMMON_SKILLS = [
    "python", "java", "javascript", "typescript", "c++", "c#", "go", "rust",
    "ruby", "php", "swift", "kotlin", "scala", "r", "matlab",
    "react", "angular", "vue", "next.js", "node.js", "express", "django",
    "flask", "spring", "fastapi", "rails", "laravel",
    "sql", "postgresql", "mysql", "mongodb", "redis", "elasticsearch",
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "jenkins",
    "git", "linux", "bash", "rest", "graphql", "grpc",
    "machine learning", "deep learning", "nlp", "computer vision",
    "tensorflow", "pytorch", "scikit-learn", "pandas", "numpy",
]


def _err(msg: str, code: int):
    return jsonify({"error": msg}), code


def _build_resume_data_from_orm(resume) -> dict:
    return {
        "text": resume.raw_text or "",
        "word_count": resume.word_count or 0,
        "page_count": resume.page_count or 0,
        "has_contact_info": resume.has_contact_info,
        "sections": resume.sections_dict(),
    }


def _build_jd_data(jd_text_or_orm) -> dict:
    if hasattr(jd_text_or_orm, "raw_text"):
        jd = jd_text_or_orm
        return {
            "text": jd.raw_text or "",
            "title": getattr(jd, "title", ""),
            "company": getattr(jd, "company", ""),
            "required_skills": getattr(jd, "required_skills", []) or [],
            "preferred_skills": getattr(jd, "preferred_skills", []) or [],
            "experience_required": getattr(jd, "experience_required", None),
        }

    # Plain string — extract skills via regex scan
    text = jd_text_or_orm or ""
    text_lower = text.lower()
    found_skills = [
        skill for skill in COMMON_SKILLS
        if re.search(r"\b" + re.escape(skill) + r"\b", text_lower)
    ]
    return {
        "text": text,
        "title": "",
        "company": "",
        "required_skills": found_skills,
        "preferred_skills": [],
        "experience_required": None,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@interview_bp.route("/generate", methods=["POST"])
def generate_interview_prep():
    """Generate a complete interview preparation package."""
    body = request.get_json(silent=True) or {}

    analysis_id = body.get("analysis_id")
    resume_id = body.get("resume_id")
    jd_text = body.get("jd_text")

    ar = None
    resume = None

    if analysis_id:
        ar = AnalysisResult.query.get(analysis_id)
        if ar is None:
            return _err(f"AnalysisResult '{analysis_id}' not found.", 404)

        resume = ar.resume
        jd = ar.job_description

        resume_data = _build_resume_data_from_orm(resume)
        jd_data = _build_jd_data(jd)
        analysis_data = ar.to_dict()

    elif resume_id and jd_text:
        resume = Resume.query.get(resume_id)
        if resume is None:
            return _err(f"Resume '{resume_id}' not found.", 404)

        # Auto-parse if resume hasn't been parsed yet
        if not resume.raw_text:
            try:
                parser = ResumeParser()
                parsed = parser.parse(resume)
                resume.raw_text = parsed.get("text", "")
                resume.word_count = parsed.get("word_count", 0)
                resume.page_count = parsed.get("page_count", 0)
                db.session.commit()
            except Exception as exc:
                logger.warning("Auto-parse failed for resume %s: %s", resume_id, exc)

        resume_data = _build_resume_data_from_orm(resume)
        jd_data = _build_jd_data(jd_text)
        analysis_data = {}

    else:
        return _err(
            "Provide either 'analysis_id' or both 'resume_id' and 'jd_text'.",
            400,
        )

    # ------------------------------------------------------------------
    # Run engine
    # ------------------------------------------------------------------
    try:
        engine = InterviewEngine(resume_data, jd_data, analysis_data)
        all_data = engine.generate_all()
    except Exception as exc:
        logger.error("InterviewEngine.generate_all() failed: %s", exc, exc_info=True)
        return _err("Failed to generate interview preparation content.", 500)

    # ------------------------------------------------------------------
    # Unpack sections
    # ------------------------------------------------------------------
    tech_qs = all_data.get("technical_questions", [])
    hr_qs = all_data.get("hr_questions", [])
    behavioral = [q for q in hr_qs if q.get("category") != "situational"]
    situational = [q for q in hr_qs if q.get("category") == "situational"]
    viva = all_data.get("project_viva", [])
    mock = all_data.get("mock_test", {})
    readiness_data = all_data.get("readiness", {})
    recruiter_sim = all_data.get("recruiter_simulation", {})
    coding_qs = all_data.get("coding_questions", [])

    # ------------------------------------------------------------------
    # Persist to DB
    # ------------------------------------------------------------------
    session = InterviewSession()

    session.technical_questions = tech_qs
    session.hr_questions = hr_qs
    session.behavioral_questions = behavioral
    session.situational_questions = situational
    session.viva_questions = viva
    session.recruiter_questions = recruiter_sim
    session.coding_questions = coding_qs

    # generate_mock_test() returns each tier as a dict:
    #   {"mcqs": [...], "scenarios": [...], "time_limit": "...", "total_questions": N}
    # Flatten to a single list so the ORM / template always receives a list.
    def _flat_tier(tier):
        if isinstance(tier, dict):
            return list(tier.get("mcqs", [])) + list(tier.get("scenarios", []))
        return list(tier) if tier else []

    session.mock_easy   = _flat_tier(mock.get("easy"))
    session.mock_medium = _flat_tier(mock.get("medium"))
    session.mock_hard   = _flat_tier(mock.get("hard"))

    # generate_all() nests study plans under "study_plans" → {"7_day": [...], ...}
    _plans = all_data.get("study_plans") or {}
    session.study_plan_7  = _plans.get("7_day",  [])
    session.study_plan_15 = _plans.get("15_day", [])
    session.study_plan_30 = _plans.get("30_day", [])

    session.strong_skills = readiness_data.get("strong_skills", [])
    session.weak_skills = readiness_data.get("weak_skills", [])
    session.learning_roadmap = readiness_data.get("learning_roadmap", [])

    session.readiness_score = readiness_data.get("readiness_score", 0.0)
    session.confidence_score = readiness_data.get("confidence_score", 0.0)
    session.hiring_probability = readiness_data.get("hiring_probability", 0.0)

    session.resume_id = resume.id
    session.analysis_id = ar.id if ar else None

    db.session.add(session)
    db.session.commit()

    return jsonify({
        "session_id": session.id,
        "message": "Interview prep generated",
        "summary": {
            "readiness_score": session.readiness_score,
            "confidence_score": session.confidence_score,
            "hiring_probability": session.hiring_probability,
            "total_technical_questions": len(tech_qs),
            "total_hr_questions": len(hr_qs),
            "has_study_plans": True,
        },
    }), 201


@interview_bp.route("/<session_id>", methods=["GET"])
def get_interview_session(session_id: str):
    """Return the full interview session record."""
    session = InterviewSession.query.get(session_id)
    if session is None:
        return _err(f"InterviewSession '{session_id}' not found.", 404)
    return jsonify(session.to_dict()), 200


@interview_bp.route("/<session_id>/questions", methods=["GET"])
def get_questions(session_id: str):
    """Return questions filtered by type, or all types if no filter given."""
    session = InterviewSession.query.get(session_id)
    if session is None:
        return _err(f"InterviewSession '{session_id}' not found.", 404)

    type_map = {
        "technical": session.technical_questions,
        "hr": session.hr_questions,
        "behavioral": session.behavioral_questions,
        "situational": session.situational_questions,
        "viva": session.viva_questions,
        "recruiter": session.recruiter_questions,
        "coding": session.coding_questions,
    }

    q_type = request.args.get("type")
    if q_type:
        if q_type not in type_map:
            return _err(
                f"Unknown question type '{q_type}'. "
                f"Valid types: {', '.join(type_map)}.",
                400,
            )
        return jsonify({"type": q_type, "questions": type_map[q_type]}), 200

    # No filter — return everything
    return jsonify({
        key: questions for key, questions in type_map.items()
    }), 200


@interview_bp.route("/<session_id>/mock-test", methods=["GET"])
def get_mock_test(session_id: str):
    """Return mock test questions, optionally filtered by difficulty."""
    session = InterviewSession.query.get(session_id)
    if session is None:
        return _err(f"InterviewSession '{session_id}' not found.", 404)

    all_difficulties = {
        "easy": session.mock_easy,
        "medium": session.mock_medium,
        "hard": session.mock_hard,
    }

    difficulty = request.args.get("difficulty")
    if difficulty:
        if difficulty not in all_difficulties:
            return _err(
                f"Unknown difficulty '{difficulty}'. Valid values: easy, medium, hard.",
                400,
            )
        return jsonify({difficulty: all_difficulties[difficulty]}), 200

    return jsonify(all_difficulties), 200


@interview_bp.route("/<session_id>/study-plan", methods=["GET"])
def get_study_plan(session_id: str):
    """Return study plan for the requested duration (7, 15, or 30 days)."""
    session = InterviewSession.query.get(session_id)
    if session is None:
        return _err(f"InterviewSession '{session_id}' not found.", 404)

    plan_map = {
        7: session.study_plan_7,
        15: session.study_plan_15,
        30: session.study_plan_30,
    }

    try:
        days = int(request.args.get("days", 30))
    except ValueError:
        return _err("'days' must be an integer (7, 15, or 30).", 400)

    if days not in plan_map:
        return _err("'days' must be one of: 7, 15, 30.", 400)

    return jsonify({"days": days, "study_plan": plan_map[days]}), 200


@interview_bp.route("/<session_id>/readiness", methods=["GET"])
def get_readiness(session_id: str):
    """Return readiness metrics and skill breakdown for a session."""
    session = InterviewSession.query.get(session_id)
    if session is None:
        return _err(f"InterviewSession '{session_id}' not found.", 404)

    return jsonify({
        "readiness_score": session.readiness_score,
        "confidence_score": session.confidence_score,
        "hiring_probability": session.hiring_probability,
        "strong_skills": session.strong_skills,
        "weak_skills": session.weak_skills,
        "learning_roadmap": session.learning_roadmap,
    }), 200


@interview_bp.route("/list", methods=["GET"])
def list_sessions():
    """Return a paginated list of interview sessions ordered by creation date."""
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(20, max(1, int(request.args.get("per_page", 10))))
    except ValueError:
        return _err("'page' and 'per_page' must be integers.", 400)

    pagination = (
        InterviewSession.query
        .order_by(InterviewSession.created_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )

    sessions = [
        {
            "id": s.id,
            "resume_id": s.resume_id,
            "analysis_id": s.analysis_id,
            "readiness_score": s.readiness_score,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in pagination.items
    ]

    return jsonify({
        "sessions": sessions,
        "total": pagination.total,
        "pages": pagination.pages,
        "current_page": pagination.page,
    }), 200
