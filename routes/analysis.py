"""
routes/analysis.py — ResumeIQ analysis blueprint.

Orchestrates the full ATS scoring pipeline:
  POST   /api/analysis/run                  — run analysis
  GET    /api/analysis/<id>                 — fetch result
  GET    /api/analysis/<id>/report.pdf      — download PDF report
  GET    /api/analysis/history              — paginated history
  GET    /api/analysis/<id>/scores          — lightweight score breakdown
"""

import io
import re
import logging
from datetime import datetime

from flask import Blueprint, request, jsonify, current_app, send_file

from models.database import db, Resume, JobDescription, AnalysisResult
from services.resume_parser import ResumeParser
from services.groq_analyzer import GroqAnalyzer

logger = logging.getLogger(__name__)

analysis_bp = Blueprint("analysis", __name__, url_prefix="/api/analysis")

# ─────────────────────────────────────────────────────────────────────────────
# Known tech skills list (sorted longest-first for regex matching precedence)
# ─────────────────────────────────────────────────────────────────────────────

_TECH_SKILLS = [
    "Python", "Java", "JavaScript", "TypeScript", "Go", "Rust", "C++", "C#",
    "Ruby", "PHP", "Scala", "R", "Kotlin", "Swift", "Dart",
    "React", "Angular", "Vue.js", "Node.js", "Django", "Flask", "FastAPI",
    "Spring Boot", "Express.js", "Next.js", "NestJS",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "SQLite", "Elasticsearch",
    "DynamoDB", "Cassandra",
    "Docker", "Kubernetes", "Terraform", "Ansible", "Jenkins",
    "GitHub Actions", "GitLab CI",
    "AWS", "Azure", "GCP", "Linux", "Bash", "Git", "CI/CD", "Nginx",
    "Prometheus", "Grafana",
    "Machine Learning", "Deep Learning", "NLP", "TensorFlow", "PyTorch",
    "Scikit-learn", "Pandas", "NumPy", "Spark", "Kafka", "Airflow", "MLflow",
    "GraphQL", "REST", "gRPC", "Microservices", "Agile", "Scrum", "TDD",
    "Docker Compose", "Helm",
    "React Native", "Flutter", "iOS", "Android", "HTML", "CSS",
    "Tailwind CSS", "Bootstrap",
    "Selenium", "Jest", "PyTest", "SQL", "NoSQL", "System Design", "OOP",
    "Design Patterns",
]

# Sort longest-first so multi-word and longer skills match before substrings
_TECH_SKILLS_SORTED = sorted(_TECH_SKILLS, key=len, reverse=True)

# Pre-compile per-skill patterns once at import time (word-boundary aware)
_SKILL_PATTERNS: list[tuple[str, re.Pattern]] = [
    (skill, re.compile(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", re.IGNORECASE))
    for skill in _TECH_SKILLS_SORTED
]

# Patterns used to split JD text into required / preferred sections
_REQUIRED_SECTION_RE = re.compile(
    r"(?:required|must[\s-]have|mandatory|essential)[^\n]*\n",
    re.IGNORECASE,
)
_PREFERRED_SECTION_RE = re.compile(
    r"(?:preferred|nice[\s-]to[\s-]have|bonus|optional|desired)[^\n]*\n",
    re.IGNORECASE,
)


# ─────────────────────────────────────────────────────────────────────────────
# Module-level helpers
# ─────────────────────────────────────────────────────────────────────────────

def _err(msg: str, code: int):
    """Return a uniform JSON error response."""
    return jsonify({"error": msg}), code


def _compute_grade(score: float) -> str:
    """Map a 0-100 ATS score to a letter grade."""
    for threshold, letter in [
        (93,"A+"),(87,"A"),(80,"A-"),(74,"B+"),(67,"B"),
        (60,"B-"),(54,"C+"),(47,"C"),(40,"C-"),(33,"D+"),(25,"D"),
    ]:
        if score >= threshold:
            return letter
    return "F"


def _extract_jd_skills(jd_text: str) -> tuple[list, list]:
    """
    Parse *jd_text* and return (required_skills, preferred_skills).

    Strategy
    --------
    1. Try to split the text into a "required" block and a "preferred" block
       by looking for section headers matching those keywords.
    2. Search each block (or the whole text if no split was found) for the
       known tech skills using word-boundary regex.
    3. Deduplicate while preserving canonical casing from _TECH_SKILLS_SORTED.
    """
    # Attempt to locate preferred and required section boundaries
    req_match = _REQUIRED_SECTION_RE.search(jd_text)
    pref_match = _PREFERRED_SECTION_RE.search(jd_text)

    if req_match or pref_match:
        # Determine section ranges
        boundaries = []
        if req_match:
            boundaries.append(("required", req_match.end()))
        if pref_match:
            boundaries.append(("preferred", pref_match.end()))
        boundaries.sort(key=lambda x: x[1])

        section_texts: dict[str, str] = {}
        for i, (label, start) in enumerate(boundaries):
            end = boundaries[i + 1][1] if i + 1 < len(boundaries) else len(jd_text)
            section_texts[label] = jd_text[start:end]

        required_text = section_texts.get("required", "")
        preferred_text = section_texts.get("preferred", "")

        # Anything not in a labelled section falls into required
        if required_text or preferred_text:
            required_skills = _find_skills_in_text(required_text or jd_text)
            preferred_skills = _find_skills_in_text(preferred_text)
            # Remove preferred skills that already appear in required
            req_set = {s.lower() for s in required_skills}
            preferred_skills = [s for s in preferred_skills if s.lower() not in req_set]
            return required_skills, preferred_skills

    # No section headers found — treat everything as required
    return _find_skills_in_text(jd_text), []


def _find_skills_in_text(text: str) -> list:
    """Return deduplicated list of tech skills found in *text*."""
    found: list[str] = []
    seen_lower: set[str] = set()
    for skill, pattern in _SKILL_PATTERNS:
        if pattern.search(text) and skill.lower() not in seen_lower:
            found.append(skill)
            seen_lower.add(skill.lower())
    return found


def _update_resume_from_parsed(resume: Resume, parsed: dict) -> None:
    """
    Copy fields from a ResumeParser.parse() result onto a Resume ORM instance.

    ResumeParser returns:
        {
          "text": str,          ← full plain text
          "word_count": int,
          "page_count": int,
          "has_contact_info": bool,
          "sections": {
              "skills": list,
              "education": list,
              "experience": list,
              "projects": list,
              "certifications": list,
              "contact": dict,
              "summary": str,
          }
        }
    """
    # raw_text: try both key names for backward-compatibility
    resume.raw_text = (
        parsed.get("raw_text")
        or parsed.get("text")
        or ""
    )
    resume.word_count       = parsed.get("word_count", 0)
    resume.page_count       = parsed.get("page_count", 0)
    resume.has_contact_info = bool(parsed.get("has_contact_info", False))

    # Sections are nested under "sections" in the parser output
    sections = parsed.get("sections") or {}
    resume.skills         = sections.get("skills",         [])
    resume.education      = sections.get("education",      [])
    resume.experience     = sections.get("experience",     [])
    resume.projects       = sections.get("projects",       [])
    resume.certifications = sections.get("certifications", [])
    resume.contact        = sections.get("contact",        {})


# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

@analysis_bp.route("/run", methods=["POST"])
def run_analysis():
    """
    POST /api/analysis/run

    Runs the full ATS scoring pipeline for a given resume against a job
    description supplied in the request body.
    """
    body = request.get_json(silent=True)
    if not body:
        return _err("Request body must be JSON.", 400)

    # ── 1. Validate inputs ────────────────────────────────────────────────────
    resume_id = (body.get("resume_id") or "").strip()

    # Check 4: JD MUST come from the current request body — never from DB or session
    # body is the freshly parsed JSON from this HTTP request, so this is always fresh.
    jd_text_raw = body.get("jd_text") or body.get("job_description") or ""
    jd_text = str(jd_text_raw).strip()

    import hashlib as _hs
    print("=== ANALYSIS ROUTE INPUT CHECK ===")
    print(f"resume_id from request:  {resume_id!r}")
    print(f"jd_text  from request.body — length={len(jd_text)}, "
          f"hash={_hs.md5(jd_text.encode()).hexdigest()[:8]}")
    print(f"jd_text  source: body['jd_text'] (current HTTP request, NOT database)")

    if not resume_id:
        return _err("resume_id is required.", 422)
    if not jd_text:
        return _err(
            "Job description is required. Please paste the job description and try again.",
            422,
        )
    if len(jd_text) < 20:
        return _err(
            "Job description is too short (minimum 20 characters). "
            "Please paste the full job description.",
            422,
        )

    jd_title = body.get("jd_title", "").strip() or None
    jd_company = body.get("jd_company", "").strip() or None

    # ── 2. Fetch resume ───────────────────────────────────────────────────────
    resume = Resume.query.get(resume_id)
    if resume is None:
        return _err(f"Resume '{resume_id}' not found.", 404)

    # ── 3. Auto-parse resume if needed ────────────────────────────────────────
    # Refresh from DB so we see the latest committed raw_text value
    db.session.refresh(resume)

    if not resume.raw_text or len(str(resume.raw_text).strip()) < 10:
        logger.info("resume_id=%s has no raw_text in DB — auto-parsing now", resume_id)
        print(f"=== ANALYSIS ROUTE: auto-parsing resume_id={resume_id} ===")
        try:
            parser = ResumeParser()
            parsed = parser.parse(resume.file_path)
            extracted = parsed.get("text", "")
            print(f"Auto-parse extracted: {len(extracted)} chars")
            print(f"Auto-parse preview:   {extracted[:300]!r}")

            if not extracted or len(extracted.split()) < 10:
                logger.error("Auto-parse returned empty text for resume_id=%s", resume_id)
                return _err(
                    "Resume text could not be extracted from the PDF. "
                    "Please use a text-based PDF (not a scanned image) "
                    "and re-parse before running analysis.",
                    422,
                )

            _update_resume_from_parsed(resume, parsed)
            db.session.commit()
            db.session.refresh(resume)
            print(f"Auto-parse saved to DB: raw_text length = {len(resume.raw_text or '')}")
        except Exception as exc:
            logger.exception("ResumeParser failed for resume_id=%s: %s", resume_id, exc)
            return _err(f"Failed to parse resume file: {exc}", 500)

    # ── 4. Read resume text from DB as a guaranteed plain string ─────────────
    # Requirement 3: always read as plain string, never dict/bytes
    raw_text_stored = resume.raw_text

    # Defensive type coercions
    if isinstance(raw_text_stored, bytes):
        resume_text = raw_text_stored.decode("utf-8", errors="replace")
    elif isinstance(raw_text_stored, dict):
        resume_text = (
            raw_text_stored.get("raw_text")
            or raw_text_stored.get("text")
            or ""
        )
    elif raw_text_stored is None:
        resume_text = ""
    else:
        resume_text = raw_text_stored

    resume_text = str(resume_text).strip()

    # Check 5: verify we are reading the correct resume from DB
    import hashlib as _hs2
    print("=== ANALYSIS ROUTE DB READ ===")
    print(f"resume_id:              {resume_id}")
    print(f"resume.file_path:       {resume.file_path}")
    print(f"resume.original_name:   {resume.original_name}")
    print(f"raw_text DB type:       {type(raw_text_stored).__name__}")
    print(f"resume_text length:     {len(resume_text)}")
    print(f"RESUME HASH from DB:    {_hs2.md5(resume_text.encode('utf-8','replace')).hexdigest()}")
    print(f"resume_text FIRST 200:  {resume_text[:200]!r}")
    print(f"jd_text length:         {len(jd_text)}")
    print(f"JD HASH:                {_hs2.md5(jd_text.encode('utf-8','replace')).hexdigest()}")
    print(f"jd_text FIRST 200:      {jd_text[:200]!r}")

    if not resume_text or len(resume_text.split()) < 10:
        logger.error(
            "resume_id=%s has empty/thin text after all extraction attempts (%d chars).",
            resume_id, len(resume_text),
        )
        return _err(
            "Resume text is empty or too short to analyse. "
            "Please upload a text-based PDF (not a scanned image) "
            "and ensure the Parse step completes successfully before running analysis.",
            422,
        )

    resume_data = {
        "text": resume_text,
        "word_count": resume.word_count,
        "page_count": resume.page_count,
        "has_contact_info": resume.has_contact_info,
        "sections": resume.sections_dict(),
    }

    # ── 5. Persist JobDescription ─────────────────────────────────────────────
    jd = JobDescription(
        title=jd_title,
        company=jd_company,
        raw_text=jd_text,
    )
    db.session.add(jd)
    db.session.flush()          # get jd.id without full commit

    # ── 6. Call Groq for all analysis ─────────────────────────────────────────
    logger.info("Calling GroqAnalyzer for resume_id=%s", resume_id)
    print(
        f"Sending to Groq — Resume: {len(resume_text)} chars, "
        f"JD: {len(jd_text)} chars"
    )
    groq_result = GroqAnalyzer().analyze(resume_text, jd_text)

    # Log if Groq returned all-zeros (indicates a silent failure)
    if groq_result.get("ats_score", 0) == 0 and not groq_result.get("present_skills"):
        logger.warning(
            "Groq returned all-zero result for resume_id=%s. "
            "Check terminal for === GROQ DEBUG === output.",
            resume_id,
        )
        print("=== WARNING: Groq returned all-zero result — check debug output above ===")

    # ── 7. Derive grade from ATS score ───────────────────────────────────────
    ats_score = float(groq_result.get("ats_score", 0))
    grade     = _compute_grade(ats_score)

    # Map "Low/Medium/High" → float for DB storage
    hp_map    = {"low": 25.0, "medium": 55.0, "high": 80.0}
    hp_str    = str(groq_result.get("hiring_probability", "Low")).lower()
    hp_float  = hp_map.get(hp_str, 25.0)

    # Build ats_breakdown compatible with existing template/report logic
    kw_pct    = float(groq_result.get("keyword_match_percentage", 0))
    sk_pct    = float(groq_result.get("skill_match_percentage",   0))
    rd_score  = float(groq_result.get("readability_score",        0))
    co_score  = float(groq_result.get("completeness_score",       0))
    ats_breakdown = {
        "keyword_match_score":        kw_pct,
        "semantic_score":             kw_pct,
        "section_completeness_score": co_score,
        "formatting_score":           rd_score,
        "skill_match_score":          sk_pct,
    }

    # Build strength_heatmap from section_scores
    ss = groq_result.get("section_scores", {})
    strength_heatmap = {}
    for k, v in ss.items():
        v = float(v) if isinstance(v, (int, float)) else 0.0
        lv = ("excellent" if v >= 80 else "good" if v >= 60
              else "moderate" if v >= 40 else "weak" if v > 0 else "missing")
        strength_heatmap[k] = {"score": v, "level": lv, "label": f"{k.title()}: {int(v)}/100"}

    # Format risks list (store as list of dicts for backward-compat with PDF report)
    ats_risks_dicts = [
        {"risk": r, "severity": "MEDIUM",
         "suggestion": "Address this issue to improve your ATS score."}
        for r in groq_result.get("ats_risks", [])
    ]

    # Structured recruiter_feedback dict (for PDF report + older templates)
    fb_dict = {
        "overall_impression": groq_result.get("recruiter_feedback", ""),
        "strengths":          groq_result.get("strengths",  []),
        "concerns":           groq_result.get("weaknesses", []),
        "recommendation":     groq_result.get("hiring_probability", "Low"),
        "hire_likelihood":    f"{hp_float:.0f}% likelihood based on AI analysis",
    }

    # Structured recommendations dict (for PDF report + older templates)
    top_recs = groq_result.get("top_recommendations", [])
    recs_dict = {
        "why_score": (
            f"AI-powered analysis (Groq llama-3.3-70b-versatile) assigned "
            f"an ATS score of {int(ats_score)}/100."
        ),
        "improvements": [
            {
                "action":         rec,
                "impact":         "High",
                "priority":       i + 1,
                "category":       "General",
                "estimated_time": "20–30 minutes",
            }
            for i, rec in enumerate(top_recs)
        ],
        "quick_wins":        top_recs[:3],
        "recruiter_feedback": fb_dict,
        "strength_heatmap":  strength_heatmap,
    }

    # ── 8. Persist AnalysisResult ─────────────────────────────────────────────
    ar = AnalysisResult(
        resume_id=resume.id,
        jd_id=jd.id,
        ats_score=ats_score,
        ats_grade=grade,
        semantic_score=kw_pct,
        keyword_score=kw_pct,
        readability_score=rd_score,
        completeness_score=co_score,
        confidence_score=float(groq_result.get("confidence_score", 0)),
        interview_readiness=float(groq_result.get("interview_readiness_score", 0)),
        hiring_probability=hp_float,
        industry_detected=str(groq_result.get("industry", "")),
        industry_confidence=float(groq_result.get("confidence_score", 0)),
        stuffing_detected=bool(groq_result.get("keyword_stuffing_detected", False)),
        stuffing_penalty=5.0 if groq_result.get("keyword_stuffing_detected") else 0.0,
    )

    ar.ats_breakdown       = ats_breakdown
    ar.section_scores      = ss
    ar.present_keywords    = groq_result.get("present_keywords", [])
    ar.missing_keywords    = groq_result.get("missing_keywords", [])
    ar.keyword_density     = {kw: 1 for kw in groq_result.get("present_keywords", [])}
    ar.stuffing_words      = []
    ar.present_skills      = groq_result.get("present_skills", [])
    ar.missing_skills      = groq_result.get("missing_skills", [])
    ar.recommended_skills  = [
        {"skill": s, "priority": 2, "reason": "Required by job description",
         "category": "Technical", "learning_resource": ""}
        for s in groq_result.get("missing_skills", [])[:8]
    ]
    ar.risks               = ats_risks_dicts
    ar.strength_heatmap    = strength_heatmap
    ar.section_similarities= {}
    ar.recruiter_feedback  = fb_dict
    ar.recommendations     = recs_dict
    ar.industry_alternatives = []
    ar.penalties           = []
    ar.readability_issues  = groq_result.get("ats_risks", [])
    ar.readability_suggestions = top_recs

    db.session.add(ar)
    db.session.commit()

    # ── 9. Build the Groq-format dict to return ───────────────────────────────
    groq_result.update({
        "id":               ar.id,
        "ats_grade":        grade,
        "resume_filename":  resume.original_name,
        "jd_title":         jd.title or "",
        "created_at":       ar.created_at.isoformat() if ar.created_at else None,
        "ats_breakdown":    ats_breakdown,
        "strength_heatmap": strength_heatmap,
        "stuffing_words":   [],
        "stuffing_penalty": ar.stuffing_penalty,
        "keyword_density":  ar.keyword_density,
    })

    return jsonify({
        "analysis_id": ar.id,
        "message":     "Analysis complete",
        "result":      groq_result,
    }), 201


@analysis_bp.route("/<analysis_id>", methods=["GET"])
def get_analysis(analysis_id: str):
    """
    GET /api/analysis/<analysis_id>

    Return the full AnalysisResult enriched with resume filename and JD title.
    """
    ar: AnalysisResult = AnalysisResult.query.get(analysis_id)
    if ar is None:
        return _err(f"Analysis '{analysis_id}' not found.", 404)

    result = ar.to_dict()
    result["resume_filename"] = ar.resume.original_name if ar.resume else None
    result["jd_title"] = ar.job_description.title if ar.job_description else None
    return jsonify(result), 200


@analysis_bp.route("/<analysis_id>/report.pdf", methods=["GET"])
def download_report(analysis_id: str):
    """
    GET /api/analysis/<analysis_id>/report.pdf

    Generate and stream a PDF report for the given analysis.
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.lib.colors import HexColor, black, white, grey
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            Table,
            TableStyle,
            HRFlowable,
        )
    except ImportError:
        return _err("reportlab is not installed. Cannot generate PDF.", 500)

    ar: AnalysisResult = AnalysisResult.query.get(analysis_id)
    if ar is None:
        return _err(f"Analysis '{analysis_id}' not found.", 404)

    resume_filename = ar.resume.original_name if ar.resume else "Unknown"
    jd_title = (ar.job_description.title if ar.job_description else "") or ""

    # ── Colours ───────────────────────────────────────────────────────────────
    BLUE = HexColor("#2563eb")
    RED = HexColor("#ef4444")
    GREEN = HexColor("#16a34a")
    LIGHT_GREY = HexColor("#f3f4f6")
    DARK_GREY = HexColor("#374151")

    # ── Styles ────────────────────────────────────────────────────────────────
    styles = getSampleStyleSheet()

    style_title = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontSize=22,
        textColor=BLUE,
        spaceAfter=4,
        alignment=TA_CENTER,
    )
    style_subtitle = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=DARK_GREY,
        spaceAfter=16,
        alignment=TA_CENTER,
    )
    style_section = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=BLUE,
        spaceBefore=14,
        spaceAfter=6,
        borderPad=2,
    )
    style_body = ParagraphStyle(
        "BodyText",
        parent=styles["Normal"],
        fontSize=10,
        textColor=DARK_GREY,
        spaceAfter=4,
        leading=14,
    )
    style_mono = ParagraphStyle(
        "Mono",
        parent=styles["Code"],
        fontSize=9,
        textColor=DARK_GREY,
        spaceAfter=2,
    )
    style_warning = ParagraphStyle(
        "Warning",
        parent=styles["Normal"],
        fontSize=10,
        textColor=RED,
        spaceAfter=4,
    )
    style_success = ParagraphStyle(
        "Success",
        parent=styles["Normal"],
        fontSize=10,
        textColor=GREEN,
        spaceAfter=4,
    )
    style_big_score = ParagraphStyle(
        "BigScore",
        parent=styles["Normal"],
        fontSize=36,
        textColor=BLUE,
        alignment=TA_CENTER,
        spaceBefore=6,
        spaceAfter=2,
    )

    # ── Bar helper ────────────────────────────────────────────────────────────
    def _score_bar(score: float, width: int = 20) -> str:
        filled = max(0, min(width, int(round(score / 100 * width))))
        return "█" * filled + "░" * (width - filled)

    # ── Build story ───────────────────────────────────────────────────────────
    story = []

    # 1. Title
    story.append(Paragraph("ResumeIQ — ATS Analysis Report", style_title))

    # 2. Subtitle
    report_date = datetime.utcnow().strftime("%B %d, %Y")
    story.append(
        Paragraph(
            f"Resume: <b>{resume_filename}</b> &nbsp;|&nbsp; Date: {report_date}",
            style_subtitle,
        )
    )
    if jd_title:
        story.append(
            Paragraph(f"Position: <b>{jd_title}</b>", style_subtitle)
        )
    story.append(Spacer(1, 0.3 * cm))

    # 3. ATS Score box
    story.append(Paragraph(f"{ar.ats_score:.1f}", style_big_score))
    story.append(
        Paragraph(
            f"<b>Grade: {ar.ats_grade or 'N/A'}</b> &nbsp; | &nbsp; "
            f"Confidence: {ar.confidence_score:.1f}%",
            ParagraphStyle(
                "ScoreBox",
                parent=styles["Normal"],
                fontSize=12,
                textColor=DARK_GREY,
                alignment=TA_CENTER,
                spaceAfter=10,
            ),
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=10))

    # 4. Score breakdown table
    story.append(Paragraph("Score Breakdown", style_section))
    breakdown_data = [
        ["Factor", "Score", "Visual"],
        ["ATS Overall", f"{ar.ats_score:.1f}/100", _score_bar(ar.ats_score)],
        ["Semantic Match", f"{ar.semantic_score:.1f}/100", _score_bar(ar.semantic_score)],
        ["Keyword Match", f"{ar.keyword_score:.1f}/100", _score_bar(ar.keyword_score)],
        ["Readability", f"{ar.readability_score:.1f}/100", _score_bar(ar.readability_score)],
        ["Completeness", f"{ar.completeness_score:.1f}/100", _score_bar(ar.completeness_score)],
    ]
    breakdown_table = Table(
        breakdown_data,
        colWidths=[5 * cm, 3 * cm, 9 * cm],
        hAlign="LEFT",
    )
    breakdown_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT_GREY, white]),
                ("GRID", (0, 0), (-1, -1), 0.4, grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(breakdown_table)
    story.append(Spacer(1, 0.3 * cm))

    # 5. Section scores table
    section_scores = ar.section_scores or {}
    if section_scores:
        story.append(Paragraph("Section Scores", style_section))
        sec_data = [["Section", "Score", "Visual"]]
        for section, score in section_scores.items():
            score_val = float(score) if isinstance(score, (int, float)) else 0.0
            sec_data.append(
                [section.replace("_", " ").title(), f"{score_val:.1f}/100", _score_bar(score_val)]
            )
        sec_table = Table(sec_data, colWidths=[5 * cm, 3 * cm, 9 * cm], hAlign="LEFT")
        sec_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BLUE),
                    ("TEXTCOLOR", (0, 0), (-1, 0), white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT_GREY, white]),
                    ("GRID", (0, 0), (-1, -1), 0.4, grey),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(sec_table)
        story.append(Spacer(1, 0.3 * cm))

    # 6. HR separator
    story.append(HRFlowable(width="100%", thickness=0.8, color=grey, spaceAfter=8))

    # 7. Skills
    story.append(Paragraph("Skills Analysis", style_section))

    present_skills = (ar.present_skills or [])[:10]
    missing_skills = (ar.missing_skills or [])[:10]

    if present_skills:
        story.append(Paragraph("✓ Present Skills", style_success))
        for s in present_skills:
            story.append(Paragraph(f"&nbsp;&nbsp;• {s}", style_body))
    else:
        story.append(Paragraph("✓ Present Skills: None detected.", style_body))

    story.append(Spacer(1, 0.2 * cm))

    if missing_skills:
        story.append(Paragraph("✗ Missing Skills", style_warning))
        for s in missing_skills:
            story.append(Paragraph(f"&nbsp;&nbsp;• {s}", style_body))
    else:
        story.append(Paragraph("✗ Missing Skills: None — great coverage!", style_body))

    story.append(Spacer(1, 0.3 * cm))

    # 8. Keywords
    story.append(Paragraph("Keyword Coverage", style_section))

    present_kws = (ar.present_keywords or [])[:10]
    missing_kws = (ar.missing_keywords or [])[:10]

    if present_kws:
        story.append(Paragraph("Found Keywords:", style_success))
        story.append(Paragraph(", ".join(present_kws), style_body))
    if missing_kws:
        story.append(Paragraph("Missing Keywords:", style_warning))
        story.append(Paragraph(", ".join(missing_kws), style_body))

    story.append(Spacer(1, 0.3 * cm))
    story.append(HRFlowable(width="100%", thickness=0.8, color=grey, spaceAfter=8))

    # 9. Top 5 Recommendations
    story.append(Paragraph("Top Recommendations", style_section))
    recommendations = ar.recommendations or {}
    rec_list = []
    if isinstance(recommendations, dict):
        rec_list = recommendations.get("recommendations", [])
    elif isinstance(recommendations, list):
        rec_list = recommendations
    for i, rec in enumerate(rec_list[:5], start=1):
        text = rec.get("text", rec) if isinstance(rec, dict) else str(rec)
        story.append(Paragraph(f"{i}. {text}", style_body))

    story.append(Spacer(1, 0.3 * cm))

    # 10. Top 3 Risks
    story.append(Paragraph("Key Risks", style_section))
    risks = ar.risks or []
    for risk in risks[:3]:
        if isinstance(risk, dict):
            severity = risk.get("severity", "medium").upper()
            desc = risk.get("description", risk.get("text", str(risk)))
            story.append(Paragraph(f"• [{severity}] {desc}", style_warning))
        else:
            story.append(Paragraph(f"• {risk}", style_warning))

    story.append(Spacer(1, 0.3 * cm))

    # 11. Recruiter Feedback
    story.append(Paragraph("Recruiter Feedback", style_section))
    rf = ar.recruiter_feedback or {}
    if isinstance(rf, dict):
        impression = rf.get("overall_impression", rf.get("impression", ""))
        recommendation = rf.get("recommendation", rf.get("summary", ""))
        if impression:
            story.append(Paragraph(f"<b>Overall Impression:</b> {impression}", style_body))
        if recommendation:
            story.append(Paragraph(f"<b>Recommendation:</b> {recommendation}", style_body))
        if not impression and not recommendation:
            story.append(Paragraph("No recruiter feedback available.", style_body))
    else:
        story.append(Paragraph(str(rf), style_body))

    story.append(Spacer(1, 0.5 * cm))

    # 12. Footer
    footer_text = f"Generated by ResumeIQ | {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
    story.append(HRFlowable(width="100%", thickness=0.5, color=grey, spaceAfter=4))
    story.append(
        Paragraph(
            footer_text,
            ParagraphStyle(
                "Footer",
                parent=styles["Normal"],
                fontSize=8,
                textColor=grey,
                alignment=TA_CENTER,
            ),
        )
    )

    # ── Render to BytesIO ─────────────────────────────────────────────────────
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=f"ResumeIQ Report — {resume_filename}",
        author="ResumeIQ",
    )
    doc.build(story)
    pdf_bytes = buf.getvalue()

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"ResumeIQ_Report_{analysis_id[:8]}.pdf",
    )


@analysis_bp.route("/history", methods=["GET"])
def analysis_history():
    """
    GET /api/analysis/history?page=1&per_page=10

    Return a paginated list of analysis results (most recent first).
    per_page is capped at 20.
    """
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = min(20, max(1, int(request.args.get("per_page", 10))))
    except (ValueError, TypeError):
        per_page = 10

    pagination = (
        AnalysisResult.query.order_by(AnalysisResult.created_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )

    items = []
    for ar in pagination.items:
        item = {
            "analysis_id": ar.id,
            "resume_id": ar.resume_id,
            "jd_id": ar.jd_id,
            "ats_score": ar.ats_score,
            "ats_grade": ar.ats_grade,
            "keyword_score": ar.keyword_score,
            "semantic_score": ar.semantic_score,
            "hiring_probability": ar.hiring_probability,
            "industry_detected": ar.industry_detected,
            "created_at": ar.created_at.isoformat() if ar.created_at else None,
            "resume_filename": ar.resume.original_name if ar.resume else None,
            "jd_title": ar.job_description.title if ar.job_description else None,
        }
        items.append(item)

    return (
        jsonify(
            {
                "page": pagination.page,
                "per_page": pagination.per_page,
                "total": pagination.total,
                "pages": pagination.pages,
                "has_next": pagination.has_next,
                "has_prev": pagination.has_prev,
                "items": items,
            }
        ),
        200,
    )


@analysis_bp.route("/<analysis_id>/scores", methods=["GET"])
def get_scores(analysis_id: str):
    """
    GET /api/analysis/<analysis_id>/scores

    Lightweight endpoint returning just the score breakdown — useful for
    chart rendering without transferring the full analysis payload.
    """
    ar: AnalysisResult = AnalysisResult.query.get(analysis_id)
    if ar is None:
        return _err(f"Analysis '{analysis_id}' not found.", 404)

    return (
        jsonify(
            {
                "analysis_id": ar.id,
                "ats_score": ar.ats_score,
                "ats_grade": ar.ats_grade,
                "semantic_score": ar.semantic_score,
                "keyword_score": ar.keyword_score,
                "readability_score": ar.readability_score,
                "completeness_score": ar.completeness_score,
                "confidence_score": ar.confidence_score,
                "hiring_probability": ar.hiring_probability,
                "interview_readiness": ar.interview_readiness,
                "industry_detected": ar.industry_detected,
                "industry_confidence": ar.industry_confidence,
                "stuffing_detected": ar.stuffing_detected,
                "stuffing_penalty": ar.stuffing_penalty,
                "section_scores": ar.section_scores,
                "ats_breakdown": ar.ats_breakdown,
            }
        ),
        200,
    )
