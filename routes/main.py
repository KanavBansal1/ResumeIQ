"""
Main blueprint for ResumeIQ.

Serves HTML pages (index, dashboard, analysis, interview) and a small set of
read-only JSON API endpoints for platform statistics and health checks.
"""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, render_template, abort

from models.database import db, Resume, AnalysisResult, InterviewSession, JobDescription

main_bp = Blueprint("main", __name__)


# ─────────────────────────────────────────────────────────────────────────────
# Groq-format converter
#
# Converts the stored AnalysisResult model fields back into the Groq-compatible
# dict used by analysis.html.  Keeps templates consistent whether they receive
# a freshly-computed result or one loaded from the database.
# ─────────────────────────────────────────────────────────────────────────────

def _ar_to_groq_format(ar: AnalysisResult, resume: Resume, jd) -> dict:
    """Reconstruct a Groq-compatible analysis dict from a stored AnalysisResult."""
    fb   = ar.recruiter_feedback or {}
    recs = ar.recommendations    or {}

    # Recruiter feedback fields
    if isinstance(fb, dict):
        recruiter_feedback_str = fb.get("overall_impression", "")
        strengths  = fb.get("strengths", [])
        weaknesses = fb.get("concerns",  [])
        hp_str     = fb.get("recommendation", "")
    else:
        recruiter_feedback_str = str(fb) if fb else ""
        strengths  = []
        weaknesses = []
        hp_str     = ""

    # Top recommendations — extract 'action' from improvement dicts
    improvements = recs.get("improvements", []) if isinstance(recs, dict) else []
    top_recs = []
    for imp in improvements:
        if isinstance(imp, dict):
            top_recs.append(imp.get("action", ""))
        else:
            top_recs.append(str(imp))
    if not top_recs:
        top_recs = list(ar.readability_suggestions or [])

    # ATS risks — convert stored dicts to plain strings
    risks_raw = ar.risks or []
    ats_risks = []
    for r in risks_raw:
        if isinstance(r, dict):
            ats_risks.append(r.get("risk", ""))
        else:
            ats_risks.append(str(r))

    # Hiring probability — stored as float, convert to string
    if not hp_str or hp_str.lower() not in ("low", "medium", "high"):
        hp_f = float(ar.hiring_probability or 0)
        hp_str = "High" if hp_f >= 70 else "Medium" if hp_f >= 45 else "Low"

    return {
        # Core scores
        "id":                        ar.id,
        "ats_score":                 ar.ats_score or 0,
        "ats_grade":                 ar.ats_grade or "F",
        "confidence_score":          ar.confidence_score or 0,
        "readability_score":         ar.readability_score or 0,
        "completeness_score":        ar.completeness_score or 0,
        "interview_readiness_score": ar.interview_readiness or 0,
        # Industry
        "industry":                  ar.industry_detected or "Unknown",
        # Skill & keyword data
        "section_scores":            ar.section_scores or {},
        "present_keywords":          ar.present_keywords or [],
        "missing_keywords":          ar.missing_keywords or [],
        "keyword_density":           ar.keyword_density or {},
        "present_skills":            ar.present_skills or [],
        "missing_skills":            ar.missing_skills or [],
        "recommended_skills":        ar.recommended_skills or [],
        "keyword_match_percentage":  ar.keyword_score or 0,
        "skill_match_percentage":    ar.semantic_score or 0,
        # Groq-specific narrative fields
        "strengths":                 strengths,
        "weaknesses":                weaknesses,
        "ats_risks":                 ats_risks,
        "recruiter_feedback":        recruiter_feedback_str,
        "top_recommendations":       top_recs,
        # Stuffing
        "keyword_stuffing_detected": bool(ar.stuffing_detected),
        "stuffing_words":            ar.stuffing_words or [],
        "stuffing_penalty":          ar.stuffing_penalty or 0,
        # Hiring signal
        "hiring_probability":        hp_str,
        # Compatibility extras for charts and PDF report
        "ats_breakdown":             ar.ats_breakdown or {},
        "strength_heatmap":          ar.strength_heatmap or {},
        "section_similarities":      ar.section_similarities or {},
        # Meta
        "resume_filename":           resume.original_name if resume else "",
        "jd_title":                  (jd.title if jd else "") or "",
        "created_at":                ar.created_at.isoformat() if ar.created_at else "",
    }


# ── Error handlers ────────────────────────────────────────────────────────────

@main_bp.errorhandler(404)
def not_found(exc):
    return jsonify({"error": "Resource not found"}), 404


@main_bp.errorhandler(500)
def internal_error(exc):
    return jsonify({"error": "Internal server error"}), 500


# ── Page routes ───────────────────────────────────────────────────────────────

@main_bp.route("/")
def index():
    return render_template("index.html")


@main_bp.route("/dashboard")
def dashboard():
    analyses = (
        AnalysisResult.query
        .order_by(AnalysisResult.created_at.desc())
        .limit(20)
        .all()
    )

    total_resumes   = Resume.query.count()
    total_analyses  = AnalysisResult.query.count()

    avg_score_row = db.session.query(
        db.func.avg(AnalysisResult.ats_score)
    ).scalar()
    avg_score = round(avg_score_row, 1) if avg_score_row is not None else 0.0

    # Determine the most common grade among all analyses
    top_grade_row = (
        db.session.query(
            AnalysisResult.ats_grade,
            db.func.count(AnalysisResult.ats_grade).label("cnt"),
        )
        .filter(AnalysisResult.ats_grade.isnot(None))
        .group_by(AnalysisResult.ats_grade)
        .order_by(db.desc("cnt"))
        .first()
    )
    top_grade = top_grade_row[0] if top_grade_row else "N/A"

    stats = {
        "total_resumes":   total_resumes,
        "total_analyses":  total_analyses,
        "avg_score":       avg_score,
        "top_grade":       top_grade,
    }

    # Convert each stored AnalysisResult to Groq-format for consistent templates
    groq_analyses = [
        _ar_to_groq_format(a, a.resume, a.job_description)
        for a in analyses
    ]

    return render_template(
        "dashboard.html",
        analyses=groq_analyses,
        stats=stats,
    )


@main_bp.route("/analysis/<analysis_id>")
def analysis(analysis_id):
    analysis_obj = AnalysisResult.query.get(analysis_id)
    if analysis_obj is None:
        abort(404)

    resume = analysis_obj.resume
    jd     = analysis_obj.job_description

    if resume is None or jd is None:
        abort(404)

    # Convert stored model fields → Groq-compatible dict for the template
    groq_data = _ar_to_groq_format(analysis_obj, resume, jd)

    return render_template(
        "analysis.html",
        analysis=groq_data,
        resume=resume.to_dict(),
        jd=jd.to_dict(),
    )


@main_bp.route("/interview/<session_id>")
def interview(session_id):
    session_obj = InterviewSession.query.get(session_id)
    if session_obj is None:
        abort(404)

    return render_template(
        "interview.html",
        session=session_obj.to_dict(),
    )


# ── JSON API routes ───────────────────────────────────────────────────────────

@main_bp.route("/api/stats")
def api_stats():
    total_resumes  = Resume.query.count()
    total_analyses = AnalysisResult.query.count()

    avg_score_row = db.session.query(
        db.func.avg(AnalysisResult.ats_score)
    ).scalar()
    avg_ats_score = round(avg_score_row, 2) if avg_score_row is not None else 0.0

    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    analyses_this_week = (
        AnalysisResult.query
        .filter(AnalysisResult.created_at >= week_ago)
        .count()
    )

    return jsonify({
        "total_resumes":      total_resumes,
        "total_analyses":     total_analyses,
        "avg_ats_score":      avg_ats_score,
        "analyses_this_week": analyses_this_week,
    })


@main_bp.route("/api/health")
def api_health():
    return jsonify({"status": "ok"})


# ─────────────────────────────────────────────────────────────────────────────
# Fix 1 — /test-groq diagnostic route
#
# Open http://localhost:5000/test-groq in your browser to verify the Groq
# API key works and to see the raw API response.  This route is intentionally
# unauthenticated for debugging; remove it before going to production.
# ─────────────────────────────────────────────────────────────────────────────

@main_bp.route("/test-groq")
def test_groq():
    """
    Diagnostic: call Groq with hardcoded sample text and return the full raw
    API response so you can verify the key, model, and connection.

    Visit: http://localhost:5000/test-groq
    """
    import os as _os
    import json as _json
    import requests as _req

    api_key  = _os.environ.get(
        "GROQ_API_KEY",
        "your-groq-api-key-here",
    ).strip()

    sample_resume = (
        "John Doe | john@email.com | (415) 555-0192 | San Francisco, CA\n"
        "Senior Software Engineer\n\n"
        "SKILLS\n"
        "Python, Flask, FastAPI, Docker, Kubernetes, AWS EC2 S3 Lambda, "
        "PostgreSQL, Redis, Git, GitHub Actions, REST API\n\n"
        "EXPERIENCE\n"
        "Senior Engineer, DataVault Inc (Jan 2023 - Present)\n"
        "  - Built microservices with Flask and FastAPI; reduced API latency by 35%\n"
        "  - Deployed services on AWS ECS with Docker and Kubernetes\n"
        "  - Mentored 2 junior engineers and led weekly code reviews\n\n"
        "Software Engineer, CloudForge (Jul 2021 - Dec 2022)\n"
        "  - Built CI/CD pipelines with GitHub Actions\n"
        "  - Integrated Elasticsearch for full-text search across 5M documents\n\n"
        "EDUCATION\n"
        "B.S. Computer Science, MIT, 2020, GPA 3.8/4.0\n\n"
        "CERTIFICATIONS\n"
        "AWS Certified Solutions Architect, CKA"
    )

    sample_jd = (
        "Senior Python Backend Engineer — TechNova Inc, San Francisco\n\n"
        "REQUIRED QUALIFICATIONS\n"
        "4+ years Python backend development\n"
        "Flask or FastAPI, Docker, Kubernetes in production\n"
        "PostgreSQL, Redis, AWS (EC2, S3, Lambda)\n"
        "REST API design, CI/CD experience\n\n"
        "PREFERRED QUALIFICATIONS\n"
        "Terraform, GraphQL, open-source contributions"
    )

    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an ATS analyst. "
                    "Return ONLY valid JSON — no markdown, no extra text."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Resume:\n{sample_resume}\n\n"
                    f"Job Description:\n{sample_jd}\n\n"
                    'Return JSON: {"ats_score": <0-100>, "industry": "<string>", '
                    '"present_skills": ["..."], "missing_skills": ["..."], '
                    '"recruiter_feedback": "<string>", '
                    '"hiring_probability": "<Low/Medium/High>"}'
                ),
            },
        ],
        "temperature": 0.3,
        "max_tokens": 400,
    }

    debug = {
        "api_key_prefix":  api_key[:12] + "...",
        "api_key_suffix":  "..." + api_key[-6:],
        "api_key_length":  len(api_key),
        "model":           payload["model"],
        "endpoint":        "https://api.groq.com/openai/v1/chat/completions",
        "resume_length":   len(sample_resume),
        "jd_length":       len(sample_jd),
        "payload_chars":   len(str(payload)),
    }

    try:
        response = _req.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type":  "application/json",
            },
            json=payload,
            timeout=30,
        )

        debug["status_code"]    = response.status_code
        debug["response_text"]  = response.text[:3000]

        if response.status_code == 200:
            try:
                resp_json = response.json()
                raw_content = resp_json["choices"][0]["message"]["content"]
                debug["raw_content"] = raw_content

                # Try parsing the JSON content
                clean = raw_content.strip()
                if "```" in clean:
                    parts = clean.split("```")
                    clean = parts[1] if len(parts) >= 2 else clean
                    if clean.lower().startswith("json"):
                        clean = clean[4:]
                    clean = clean.strip()
                brace = clean.find("{")
                if brace >= 0:
                    clean = clean[brace:]

                parsed = _json.loads(clean)
                debug["parsed_result"] = parsed
                debug["success"]       = True
                debug["message"]       = (
                    "Groq API is working correctly. "
                    "If analysis still returns zeros, the issue is in the resume/JD text pipeline."
                )
            except (_json.JSONDecodeError, KeyError, IndexError) as exc:
                debug["parse_error"] = str(exc)
                debug["success"]     = False
                debug["message"]     = "API call succeeded but JSON parsing failed."
        else:
            debug["success"] = False
            debug["message"] = (
                f"API returned HTTP {response.status_code}. "
                "Check api_key and model name."
            )

    except _req.exceptions.Timeout:
        debug["success"] = False
        debug["error"]   = "Request timed out after 30 seconds."
    except _req.exceptions.ConnectionError as exc:
        debug["success"] = False
        debug["error"]   = f"Connection error: {exc}"
    except Exception as exc:
        debug["success"] = False
        debug["error"]   = f"{type(exc).__name__}: {exc}"

    return jsonify(debug), 200
