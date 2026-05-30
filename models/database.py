"""
ORM models for ResumeIQ.

All JSON columns are stored as TEXT (SQLite has no native JSON type) and
serialised/deserialised automatically via the JsonColumn helper property
pattern so callers always work with Python dicts/lists.
"""

import json
import uuid
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


def _dumps(value):
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _loads(raw):
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw


# ── Resume ────────────────────────────────────────────────────────────────────

class Resume(db.Model):
    __tablename__ = "resumes"

    id             = db.Column(db.String(32), primary_key=True, default=_uuid)
    original_name  = db.Column(db.String(255), nullable=False)
    stored_name    = db.Column(db.String(255), nullable=False)        # hashed filename on disk
    file_path      = db.Column(db.String(512), nullable=False)
    file_size_kb   = db.Column(db.Float, nullable=True)
    page_count     = db.Column(db.Integer, default=0)
    word_count     = db.Column(db.Integer, default=0)

    # Full extracted plain text
    raw_text       = db.Column(db.Text, nullable=True)

    # Parsed sections stored as JSON strings
    _skills         = db.Column("skills",         db.Text, nullable=True)
    _education      = db.Column("education",      db.Text, nullable=True)
    _experience     = db.Column("experience",     db.Text, nullable=True)
    _projects       = db.Column("projects",       db.Text, nullable=True)
    _certifications = db.Column("certifications", db.Text, nullable=True)
    _contact        = db.Column("contact",        db.Text, nullable=True)

    has_contact_info = db.Column(db.Boolean, default=False)
    upload_ip        = db.Column(db.String(45), nullable=True)        # IPv4/IPv6

    created_at  = db.Column(db.DateTime(timezone=True), default=_now)
    updated_at  = db.Column(db.DateTime(timezone=True), default=_now, onupdate=_now)

    # Relationships
    analyses        = db.relationship("AnalysisResult",  back_populates="resume",       cascade="all, delete-orphan")
    interview_sessions = db.relationship("InterviewSession", back_populates="resume",   cascade="all, delete-orphan")

    # ── JSON accessors ────────────────────────────────────────────────────────

    @property
    def skills(self) -> list:
        return _loads(self._skills) or []

    @skills.setter
    def skills(self, value: list):
        self._skills = _dumps(value)

    @property
    def education(self) -> list:
        return _loads(self._education) or []

    @education.setter
    def education(self, value: list):
        self._education = _dumps(value)

    @property
    def experience(self) -> list:
        return _loads(self._experience) or []

    @experience.setter
    def experience(self, value: list):
        self._experience = _dumps(value)

    @property
    def projects(self) -> list:
        return _loads(self._projects) or []

    @projects.setter
    def projects(self, value: list):
        self._projects = _dumps(value)

    @property
    def certifications(self) -> list:
        return _loads(self._certifications) or []

    @certifications.setter
    def certifications(self, value: list):
        self._certifications = _dumps(value)

    @property
    def contact(self) -> dict:
        return _loads(self._contact) or {}

    @contact.setter
    def contact(self, value: dict):
        self._contact = _dumps(value)

    # ── Convenience ───────────────────────────────────────────────────────────

    def sections_dict(self) -> dict:
        """Return all parsed sections as a single dict (used by services)."""
        return {
            "skills":         self.skills,
            "education":      self.education,
            "experience":     self.experience,
            "projects":       self.projects,
            "certifications": self.certifications,
            "contact":        self.contact,
        }

    def to_dict(self) -> dict:
        return {
            "id":              self.id,
            "original_name":   self.original_name,
            "file_path":       self.file_path,
            "page_count":      self.page_count,
            "word_count":      self.word_count,
            "has_contact_info":self.has_contact_info,
            "sections":        self.sections_dict(),
            "created_at":      self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<Resume id={self.id} name={self.original_name!r}>"


# ── JobDescription ────────────────────────────────────────────────────────────

class JobDescription(db.Model):
    __tablename__ = "job_descriptions"

    id                 = db.Column(db.String(32), primary_key=True, default=_uuid)
    title              = db.Column(db.String(255), nullable=True)
    company            = db.Column(db.String(255), nullable=True)
    raw_text           = db.Column(db.Text, nullable=False)
    experience_required = db.Column(db.String(100), nullable=True)   # e.g. "3-5 years"

    # Extracted data stored as JSON strings
    _required_skills   = db.Column("required_skills",   db.Text, nullable=True)
    _preferred_skills  = db.Column("preferred_skills",  db.Text, nullable=True)
    _keywords          = db.Column("keywords",          db.Text, nullable=True)
    _responsibilities  = db.Column("responsibilities",  db.Text, nullable=True)
    _qualifications    = db.Column("qualifications",    db.Text, nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    # Relationships
    analyses = db.relationship("AnalysisResult", back_populates="job_description", cascade="all, delete-orphan")

    # ── JSON accessors ────────────────────────────────────────────────────────

    @property
    def required_skills(self) -> list:
        return _loads(self._required_skills) or []

    @required_skills.setter
    def required_skills(self, value: list):
        self._required_skills = _dumps(value)

    @property
    def preferred_skills(self) -> list:
        return _loads(self._preferred_skills) or []

    @preferred_skills.setter
    def preferred_skills(self, value: list):
        self._preferred_skills = _dumps(value)

    @property
    def keywords(self) -> list:
        return _loads(self._keywords) or []

    @keywords.setter
    def keywords(self, value: list):
        self._keywords = _dumps(value)

    @property
    def responsibilities(self) -> list:
        return _loads(self._responsibilities) or []

    @responsibilities.setter
    def responsibilities(self, value: list):
        self._responsibilities = _dumps(value)

    @property
    def qualifications(self) -> list:
        return _loads(self._qualifications) or []

    @qualifications.setter
    def qualifications(self, value: list):
        self._qualifications = _dumps(value)

    def to_dict(self) -> dict:
        return {
            "id":                  self.id,
            "title":               self.title,
            "company":             self.company,
            "experience_required": self.experience_required,
            "required_skills":     self.required_skills,
            "preferred_skills":    self.preferred_skills,
            "keywords":            self.keywords,
            "responsibilities":    self.responsibilities,
            "qualifications":      self.qualifications,
            "created_at":          self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<JobDescription id={self.id} title={self.title!r}>"


# ── AnalysisResult ────────────────────────────────────────────────────────────

class AnalysisResult(db.Model):
    __tablename__ = "analysis_results"

    id            = db.Column(db.String(32), primary_key=True, default=_uuid)
    resume_id     = db.Column(db.String(32), db.ForeignKey("resumes.id"),          nullable=False)
    jd_id         = db.Column(db.String(32), db.ForeignKey("job_descriptions.id"), nullable=False)

    # ── Top-level scores (0–100) ──────────────────────────────────────────────
    ats_score             = db.Column(db.Float, nullable=False, default=0.0)
    semantic_score        = db.Column(db.Float, nullable=False, default=0.0)
    keyword_score         = db.Column(db.Float, nullable=False, default=0.0)
    readability_score     = db.Column(db.Float, nullable=False, default=0.0)
    completeness_score    = db.Column(db.Float, nullable=False, default=0.0)
    confidence_score      = db.Column(db.Float, nullable=False, default=0.0)
    interview_readiness   = db.Column(db.Float, nullable=False, default=0.0)
    hiring_probability    = db.Column(db.Float, nullable=False, default=0.0)

    ats_grade             = db.Column(db.String(4),  nullable=True)   # A+, A, B+, …, F
    industry_detected     = db.Column(db.String(100), nullable=True)
    industry_confidence   = db.Column(db.Float, nullable=True)

    stuffing_detected     = db.Column(db.Boolean, default=False)
    stuffing_penalty      = db.Column(db.Float, default=0.0)

    # ── Rich JSON fields ──────────────────────────────────────────────────────
    _ats_breakdown        = db.Column("ats_breakdown",       db.Text, nullable=True)
    _section_scores       = db.Column("section_scores",      db.Text, nullable=True)
    _present_keywords     = db.Column("present_keywords",    db.Text, nullable=True)
    _missing_keywords     = db.Column("missing_keywords",    db.Text, nullable=True)
    _keyword_density      = db.Column("keyword_density",     db.Text, nullable=True)
    _stuffing_words       = db.Column("stuffing_words",      db.Text, nullable=True)
    _present_skills       = db.Column("present_skills",      db.Text, nullable=True)
    _missing_skills       = db.Column("missing_skills",      db.Text, nullable=True)
    _recommended_skills   = db.Column("recommended_skills",  db.Text, nullable=True)
    _risks                = db.Column("risks",               db.Text, nullable=True)
    _strength_heatmap     = db.Column("strength_heatmap",    db.Text, nullable=True)
    _section_similarities = db.Column("section_similarities",db.Text, nullable=True)
    _recruiter_feedback   = db.Column("recruiter_feedback",  db.Text, nullable=True)
    _recommendations      = db.Column("recommendations",     db.Text, nullable=True)
    _industry_alternatives= db.Column("industry_alternatives",db.Text, nullable=True)
    _penalties            = db.Column("penalties",           db.Text, nullable=True)
    _readability_issues   = db.Column("readability_issues",  db.Text, nullable=True)
    _readability_suggestions = db.Column("readability_suggestions", db.Text, nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    # Relationships
    resume          = db.relationship("Resume",          back_populates="analyses")
    job_description = db.relationship("JobDescription",  back_populates="analyses")
    interview_sessions = db.relationship("InterviewSession", back_populates="analysis", cascade="all, delete-orphan")

    # ── JSON accessors ────────────────────────────────────────────────────────

    @property
    def ats_breakdown(self) -> dict:
        return _loads(self._ats_breakdown) or {}

    @ats_breakdown.setter
    def ats_breakdown(self, v: dict):
        self._ats_breakdown = _dumps(v)

    @property
    def section_scores(self) -> dict:
        return _loads(self._section_scores) or {}

    @section_scores.setter
    def section_scores(self, v: dict):
        self._section_scores = _dumps(v)

    @property
    def present_keywords(self) -> list:
        return _loads(self._present_keywords) or []

    @present_keywords.setter
    def present_keywords(self, v: list):
        self._present_keywords = _dumps(v)

    @property
    def missing_keywords(self) -> list:
        return _loads(self._missing_keywords) or []

    @missing_keywords.setter
    def missing_keywords(self, v: list):
        self._missing_keywords = _dumps(v)

    @property
    def keyword_density(self) -> dict:
        return _loads(self._keyword_density) or {}

    @keyword_density.setter
    def keyword_density(self, v: dict):
        self._keyword_density = _dumps(v)

    @property
    def stuffing_words(self) -> list:
        return _loads(self._stuffing_words) or []

    @stuffing_words.setter
    def stuffing_words(self, v: list):
        self._stuffing_words = _dumps(v)

    @property
    def present_skills(self) -> list:
        return _loads(self._present_skills) or []

    @present_skills.setter
    def present_skills(self, v: list):
        self._present_skills = _dumps(v)

    @property
    def missing_skills(self) -> list:
        return _loads(self._missing_skills) or []

    @missing_skills.setter
    def missing_skills(self, v: list):
        self._missing_skills = _dumps(v)

    @property
    def recommended_skills(self) -> list:
        return _loads(self._recommended_skills) or []

    @recommended_skills.setter
    def recommended_skills(self, v: list):
        self._recommended_skills = _dumps(v)

    @property
    def risks(self) -> list:
        return _loads(self._risks) or []

    @risks.setter
    def risks(self, v: list):
        self._risks = _dumps(v)

    @property
    def strength_heatmap(self) -> dict:
        return _loads(self._strength_heatmap) or {}

    @strength_heatmap.setter
    def strength_heatmap(self, v: dict):
        self._strength_heatmap = _dumps(v)

    @property
    def section_similarities(self) -> dict:
        return _loads(self._section_similarities) or {}

    @section_similarities.setter
    def section_similarities(self, v: dict):
        self._section_similarities = _dumps(v)

    @property
    def recruiter_feedback(self) -> dict:
        return _loads(self._recruiter_feedback) or {}

    @recruiter_feedback.setter
    def recruiter_feedback(self, v: dict):
        self._recruiter_feedback = _dumps(v)

    @property
    def recommendations(self) -> dict:
        return _loads(self._recommendations) or {}

    @recommendations.setter
    def recommendations(self, v: dict):
        self._recommendations = _dumps(v)

    @property
    def industry_alternatives(self) -> list:
        return _loads(self._industry_alternatives) or []

    @industry_alternatives.setter
    def industry_alternatives(self, v: list):
        self._industry_alternatives = _dumps(v)

    @property
    def penalties(self) -> list:
        return _loads(self._penalties) or []

    @penalties.setter
    def penalties(self, v: list):
        self._penalties = _dumps(v)

    @property
    def readability_issues(self) -> list:
        return _loads(self._readability_issues) or []

    @readability_issues.setter
    def readability_issues(self, v: list):
        self._readability_issues = _dumps(v)

    @property
    def readability_suggestions(self) -> list:
        return _loads(self._readability_suggestions) or []

    @readability_suggestions.setter
    def readability_suggestions(self, v: list):
        self._readability_suggestions = _dumps(v)

    # ── Convenience ───────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "id":                    self.id,
            "resume_id":             self.resume_id,
            "jd_id":                 self.jd_id,
            "ats_score":             self.ats_score,
            "ats_grade":             self.ats_grade,
            "semantic_score":        self.semantic_score,
            "keyword_score":         self.keyword_score,
            "readability_score":     self.readability_score,
            "completeness_score":    self.completeness_score,
            "confidence_score":      self.confidence_score,
            "interview_readiness":   self.interview_readiness,
            "hiring_probability":    self.hiring_probability,
            "industry_detected":     self.industry_detected,
            "industry_confidence":   self.industry_confidence,
            "stuffing_detected":     self.stuffing_detected,
            "stuffing_penalty":      self.stuffing_penalty,
            "ats_breakdown":         self.ats_breakdown,
            "section_scores":        self.section_scores,
            "present_keywords":      self.present_keywords,
            "missing_keywords":      self.missing_keywords,
            "keyword_density":       self.keyword_density,
            "stuffing_words":        self.stuffing_words,
            "present_skills":        self.present_skills,
            "missing_skills":        self.missing_skills,
            "recommended_skills":    self.recommended_skills,
            "risks":                 self.risks,
            "strength_heatmap":      self.strength_heatmap,
            "section_similarities":  self.section_similarities,
            "recruiter_feedback":    self.recruiter_feedback,
            "recommendations":       self.recommendations,
            "industry_alternatives": self.industry_alternatives,
            "penalties":             self.penalties,
            "readability_issues":    self.readability_issues,
            "readability_suggestions": self.readability_suggestions,
            "created_at":            self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<AnalysisResult id={self.id} ats={self.ats_score:.1f}>"


# ── InterviewSession ──────────────────────────────────────────────────────────

class InterviewSession(db.Model):
    __tablename__ = "interview_sessions"

    id          = db.Column(db.String(32), primary_key=True, default=_uuid)
    resume_id   = db.Column(db.String(32), db.ForeignKey("resumes.id"),          nullable=False)
    analysis_id = db.Column(db.String(32), db.ForeignKey("analysis_results.id"), nullable=True)

    # Aggregate scores
    readiness_score      = db.Column(db.Float, default=0.0)   # 0–100
    confidence_score     = db.Column(db.Float, default=0.0)
    hiring_probability   = db.Column(db.Float, default=0.0)

    # Question banks — stored as JSON arrays
    _technical_questions  = db.Column("technical_questions",  db.Text, nullable=True)
    _hr_questions         = db.Column("hr_questions",         db.Text, nullable=True)
    _behavioral_questions = db.Column("behavioral_questions", db.Text, nullable=True)
    _project_questions    = db.Column("project_questions",    db.Text, nullable=True)
    _situational_questions= db.Column("situational_questions",db.Text, nullable=True)
    _viva_questions       = db.Column("viva_questions",       db.Text, nullable=True)
    _recruiter_questions  = db.Column("recruiter_questions",  db.Text, nullable=True)
    _coding_questions     = db.Column("coding_questions",     db.Text, nullable=True)

    # Mock tests — JSON objects keyed by difficulty
    _mock_easy   = db.Column("mock_easy",   db.Text, nullable=True)
    _mock_medium = db.Column("mock_medium", db.Text, nullable=True)
    _mock_hard   = db.Column("mock_hard",   db.Text, nullable=True)

    # Study plans
    _study_plan_7  = db.Column("study_plan_7",  db.Text, nullable=True)
    _study_plan_15 = db.Column("study_plan_15", db.Text, nullable=True)
    _study_plan_30 = db.Column("study_plan_30", db.Text, nullable=True)

    # Skill assessment
    _strong_skills  = db.Column("strong_skills",  db.Text, nullable=True)
    _weak_skills    = db.Column("weak_skills",    db.Text, nullable=True)
    _learning_roadmap = db.Column("learning_roadmap", db.Text, nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    # Relationships
    resume   = db.relationship("Resume",         back_populates="interview_sessions")
    analysis = db.relationship("AnalysisResult", back_populates="interview_sessions")

    # ── JSON accessors ────────────────────────────────────────────────────────

    @property
    def technical_questions(self) -> list:
        return _loads(self._technical_questions) or []

    @technical_questions.setter
    def technical_questions(self, v: list):
        self._technical_questions = _dumps(v)

    @property
    def hr_questions(self) -> list:
        return _loads(self._hr_questions) or []

    @hr_questions.setter
    def hr_questions(self, v: list):
        self._hr_questions = _dumps(v)

    @property
    def behavioral_questions(self) -> list:
        return _loads(self._behavioral_questions) or []

    @behavioral_questions.setter
    def behavioral_questions(self, v: list):
        self._behavioral_questions = _dumps(v)

    @property
    def project_questions(self) -> list:
        return _loads(self._project_questions) or []

    @project_questions.setter
    def project_questions(self, v: list):
        self._project_questions = _dumps(v)

    @property
    def situational_questions(self) -> list:
        return _loads(self._situational_questions) or []

    @situational_questions.setter
    def situational_questions(self, v: list):
        self._situational_questions = _dumps(v)

    @property
    def viva_questions(self) -> list:
        return _loads(self._viva_questions) or []

    @viva_questions.setter
    def viva_questions(self, v: list):
        self._viva_questions = _dumps(v)

    @property
    def recruiter_questions(self) -> list:
        return _loads(self._recruiter_questions) or []

    @recruiter_questions.setter
    def recruiter_questions(self, v: list):
        self._recruiter_questions = _dumps(v)

    @property
    def coding_questions(self) -> list:
        return _loads(self._coding_questions) or []

    @coding_questions.setter
    def coding_questions(self, v: list):
        self._coding_questions = _dumps(v)

    @property
    def mock_easy(self) -> list:
        return _loads(self._mock_easy) or []

    @mock_easy.setter
    def mock_easy(self, v: list):
        self._mock_easy = _dumps(v)

    @property
    def mock_medium(self) -> list:
        return _loads(self._mock_medium) or []

    @mock_medium.setter
    def mock_medium(self, v: list):
        self._mock_medium = _dumps(v)

    @property
    def mock_hard(self) -> list:
        return _loads(self._mock_hard) or []

    @mock_hard.setter
    def mock_hard(self, v: list):
        self._mock_hard = _dumps(v)

    @property
    def study_plan_7(self) -> list:
        return _loads(self._study_plan_7) or []

    @study_plan_7.setter
    def study_plan_7(self, v: list):
        self._study_plan_7 = _dumps(v)

    @property
    def study_plan_15(self) -> list:
        return _loads(self._study_plan_15) or []

    @study_plan_15.setter
    def study_plan_15(self, v: list):
        self._study_plan_15 = _dumps(v)

    @property
    def study_plan_30(self) -> list:
        return _loads(self._study_plan_30) or []

    @study_plan_30.setter
    def study_plan_30(self, v: list):
        self._study_plan_30 = _dumps(v)

    @property
    def strong_skills(self) -> list:
        return _loads(self._strong_skills) or []

    @strong_skills.setter
    def strong_skills(self, v: list):
        self._strong_skills = _dumps(v)

    @property
    def weak_skills(self) -> list:
        return _loads(self._weak_skills) or []

    @weak_skills.setter
    def weak_skills(self, v: list):
        self._weak_skills = _dumps(v)

    @property
    def learning_roadmap(self) -> list:
        return _loads(self._learning_roadmap) or []

    @learning_roadmap.setter
    def learning_roadmap(self, v: list):
        self._learning_roadmap = _dumps(v)

    # ── Convenience ───────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "id":                   self.id,
            "resume_id":            self.resume_id,
            "analysis_id":          self.analysis_id,
            "readiness_score":      self.readiness_score,
            "confidence_score":     self.confidence_score,
            "hiring_probability":   self.hiring_probability,
            "technical_questions":  self.technical_questions,
            "hr_questions":         self.hr_questions,
            "behavioral_questions": self.behavioral_questions,
            "project_questions":    self.project_questions,
            "situational_questions":self.situational_questions,
            "viva_questions":       self.viva_questions,
            "recruiter_questions":  self.recruiter_questions,
            "coding_questions":     self.coding_questions,
            "mock_easy":            self.mock_easy,
            "mock_medium":          self.mock_medium,
            "mock_hard":            self.mock_hard,
            "study_plan_7":         self.study_plan_7,
            "study_plan_15":        self.study_plan_15,
            "study_plan_30":        self.study_plan_30,
            "strong_skills":        self.strong_skills,
            "weak_skills":          self.weak_skills,
            "learning_roadmap":     self.learning_roadmap,
            "created_at":           self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<InterviewSession id={self.id} readiness={self.readiness_score:.1f}>"


# ── DB initialisation helper ──────────────────────────────────────────────────

def init_db(app) -> None:
    """Bind SQLAlchemy to the Flask app and create all tables."""
    db.init_app(app)
    with app.app_context():
        db.create_all()
