"""
RecommendationEngine for ResumeIQ.

Final service in the pipeline — consumes merged analyzer output and produces
human-readable recommendations, recruiter feedback, and a strength heatmap for
the dashboard.

Public API:
    engine = RecommendationEngine()
    result = engine.generate(analysis_data)
"""

import re
import math
import logging
from typing import Any

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

QUICK_WIN_TIMES = {"2 minutes", "5 minutes", "10 minutes", "15 minutes"}

SCORE_BAND_THRESHOLDS = [
    (85, "excellent"),
    (70, "good"),
    (55, "moderate"),
    (40, "poor"),
]

HEATMAP_LEVEL_THRESHOLDS = [
    (80, "excellent"),
    (60, "good"),
    (40, "moderate"),
    (1,  "weak"),
]

RECOMMENDATION_THRESHOLDS = [
    (85, "Strong Yes"),
    (70, "Yes"),
    (55, "Maybe"),
    (40, "No"),
]

READINESS_HIGH    = 80
READINESS_MEDIUM  = 60

HIRE_LIKELIHOOD_MAP = {
    "Strong Yes": "90% likely to shortlist",
    "Yes":        "72% likely to shortlist",
    "Maybe":      "48% likely to shortlist",
    "No":         "22% likely to shortlist",
    "Strong No":  "5% likely to shortlist",
}

CONFIDENCE_HIGH_THRESHOLD   = 70
CONFIDENCE_MEDIUM_THRESHOLD = 45


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _score_band(score: float) -> str:
    """Map a 0-100 score to a named band."""
    for threshold, label in SCORE_BAND_THRESHOLDS:
        if score >= threshold:
            return label
    return "very_poor"


def _level(score: float) -> str:
    """Map a 0-100 score to a heatmap level string."""
    if score == 0:
        return "missing"
    for threshold, label in HEATMAP_LEVEL_THRESHOLDS:
        if score >= threshold:
            return label
    return "weak"


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _top_n(lst: list, n: int) -> list:
    return lst[:n] if lst else []


def _join_items(items: list, n: int = 3, fallback: str = "key areas") -> str:
    top = _top_n(items, n)
    if not top:
        return fallback
    return ", ".join(str(x) for x in top)


# ─────────────────────────────────────────────────────────────────────────────
# RecommendationEngine
# ─────────────────────────────────────────────────────────────────────────────

class RecommendationEngine:
    """Generates human-readable recommendations from merged analyzer output."""

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def generate(self, analysis_data: dict) -> dict:
        """
        Produce the full recommendation payload.

        Parameters
        ----------
        analysis_data : dict
            Merged output from all ResumeIQ analyzers.

        Returns
        -------
        dict
            Keys: why_score, score_band, improvements, top_priorities,
                  quick_wins, recruiter_feedback, strength_heatmap,
                  resume_confidence, interview_readiness_hint
        """
        try:
            # --- Extract sub-dicts with safe defaults ---
            resume_data        = analysis_data.get("resume_data", {})
            jd_data            = analysis_data.get("jd_data", {})
            ats_result         = analysis_data.get("ats_result", {})
            semantic_result    = analysis_data.get("semantic_result", {})
            keyword_result     = analysis_data.get("keyword_result", {})
            skill_result       = analysis_data.get("skill_result", {})
            formatting_result  = analysis_data.get("formatting_result", {})
            completeness_result= analysis_data.get("completeness_result", {})
            stuffing_result    = analysis_data.get("stuffing_result", {})
            section_scores_raw = analysis_data.get("section_scores", {})

            # --- Core scalars ---
            total_score   = float(ats_result.get("total_score", 0))
            grade         = ats_result.get("grade", "N/A")
            band          = _score_band(total_score)

            # --- Build outputs ---
            improvements        = self._build_improvements(
                resume_data, jd_data, ats_result, semantic_result,
                keyword_result, skill_result, formatting_result,
                completeness_result, stuffing_result
            )
            quick_wins          = self._build_quick_wins(improvements)
            top_priorities      = self._build_top_priorities(improvements)
            strength_heatmap    = self._build_strength_heatmap(
                section_scores_raw, keyword_result, formatting_result, semantic_result
            )
            why_score           = self._build_why_score(
                total_score, grade, ats_result, semantic_result, keyword_result
            )
            recruiter_feedback  = self._build_recruiter_feedback(
                total_score, band, skill_result, resume_data,
                stuffing_result, completeness_result, jd_data
            )
            resume_confidence   = self._build_confidence(total_score)
            readiness_hint      = self._build_readiness_hint(skill_result)

            return {
                "why_score":               why_score,
                "score_band":              band,
                "improvements":            improvements,
                "top_priorities":          top_priorities,
                "quick_wins":              quick_wins,
                "recruiter_feedback":      recruiter_feedback,
                "strength_heatmap":        strength_heatmap,
                "resume_confidence":       resume_confidence,
                "interview_readiness_hint": readiness_hint,
            }

        except Exception:
            logger.exception("RecommendationEngine.generate() failed")
            return self._empty_result()

    # ------------------------------------------------------------------
    # Why-score explanation
    # ------------------------------------------------------------------

    def _build_why_score(
        self,
        total_score: float,
        grade: str,
        ats_result: dict,
        semantic_result: dict,
        keyword_result: dict,
    ) -> str:
        breakdown = ats_result.get("breakdown", {})

        # Find highest and lowest contributors
        if breakdown:
            sorted_bd = sorted(breakdown.items(), key=lambda x: x[1], reverse=True)
            highest_name, highest_val = sorted_bd[0]
            lowest_name,  lowest_val  = sorted_bd[-1]
        else:
            highest_name, highest_val = "skill matching", 0
            lowest_name,  lowest_val  = "keyword coverage", 0

        highest_label = highest_name.replace("_", " ").title()
        lowest_label  = lowest_name.replace("_", " ").title()

        semantic_score   = float(semantic_result.get("score", 0))
        missing_keywords = keyword_result.get("missing_keywords", [])
        top_missing      = _join_items(missing_keywords, 2, "several key terms")

        # Positive / negative framing based on score
        if total_score >= 70:
            positive_aspect = "strong alignment with the job description"
            negative_aspect = f"there is room to improve {lowest_label.lower()}"
        elif total_score >= 55:
            positive_aspect = "reasonable coverage of core requirements"
            negative_aspect = f"gaps in {lowest_label.lower()} are reducing your ranking"
        else:
            positive_aspect = "some foundational elements are in place"
            negative_aspect = f"critical deficiencies in {lowest_label.lower()} are significantly lowering your score"

        actionable = (
            f"Adding missing keywords such as {top_missing} and boosting semantic "
            f"alignment (currently {semantic_score:.0f}/100) would have the highest "
            f"immediate impact on your ATS ranking."
            if missing_keywords
            else
            f"Strengthening {lowest_label.lower()} from {lowest_val:.0f}% would yield the "
            f"greatest immediate improvement to your overall ranking."
        )

        return (
            f"Your ATS score of {total_score:.0f}/100 ({grade}) reflects {positive_aspect} "
            f"but {negative_aspect}. "
            f"The strongest contributing factor is {highest_label} at {highest_val:.0f}%, "
            f"while {lowest_label} is dragging the score down at {lowest_val:.0f}%. "
            f"{actionable}"
        )

    # ------------------------------------------------------------------
    # Improvements list
    # ------------------------------------------------------------------

    def _build_improvements(
        self,
        resume_data: dict,
        jd_data: dict,
        ats_result: dict,
        semantic_result: dict,
        keyword_result: dict,
        skill_result: dict,
        formatting_result: dict,
        completeness_result: dict,
        stuffing_result: dict,
    ) -> list[dict]:
        improvements: list[dict] = []

        # ── Priority 1: Critical ─────────────────────────────────────
        section_presence = completeness_result.get("section_presence", {})
        missing_sections = completeness_result.get("missing_sections", [])

        for section in missing_sections:
            improvements.append({
                "action":         f"Add a '{section.title()}' section to your resume",
                "impact":         "High",
                "priority":       1,
                "category":       "Sections",
                "estimated_time": "15 minutes",
            })

        has_contact = resume_data.get("has_contact_info", True)
        if not has_contact:
            improvements.append({
                "action":         "Add your name, email, phone number, and LinkedIn URL to the resume header",
                "impact":         "High",
                "priority":       1,
                "category":       "Formatting",
                "estimated_time": "5 minutes",
            })

        word_count = int(resume_data.get("word_count", 500))
        if word_count < 200:
            improvements.append({
                "action":         (
                    f"Expand your resume content — it currently has only {word_count} words; "
                    "aim for at least 400-600 words to pass ATS length filters"
                ),
                "impact":         "High",
                "priority":       1,
                "category":       "Content",
                "estimated_time": "1-2 hours",
            })

        stuffing_detected = stuffing_result.get("detected", False)
        stuffed_words     = stuffing_result.get("stuffed_words", [])
        if stuffing_detected:
            top_stuffed = _join_items(stuffed_words, 3, "flagged keywords")
            improvements.append({
                "action":         (
                    f"Reduce unnatural repetition of terms like {top_stuffed} — "
                    "keyword stuffing triggers ATS penalties and raises recruiter red flags"
                ),
                "impact":         "High",
                "priority":       1,
                "category":       "Keywords",
                "estimated_time": "30 minutes",
            })

        # ── Priority 2: High ─────────────────────────────────────────
        missing_skills = skill_result.get("missing_skills", [])
        for skill in _top_n(missing_skills, 5):
            improvements.append({
                "action":         f"Add '{skill}' to your Skills section if you have experience with it",
                "impact":         "High",
                "priority":       2,
                "category":       "Skills",
                "estimated_time": "2 minutes",
            })

        missing_keywords = keyword_result.get("missing_keywords", [])
        for kw in _top_n(missing_keywords, 5):
            improvements.append({
                "action":         f"Incorporate the keyword '{kw}' naturally into your experience or skills",
                "impact":         "High",
                "priority":       2,
                "category":       "Keywords",
                "estimated_time": "5 minutes",
            })

        semantic_score = float(semantic_result.get("score", 0))
        if semantic_score < 50:
            improvements.append({
                "action":         (
                    "Rewrite your Professional Summary to more closely mirror the language "
                    "and priorities described in the job description"
                ),
                "impact":         "High",
                "priority":       2,
                "category":       "Content",
                "estimated_time": "30 minutes",
            })

        # ── Priority 3: Medium ───────────────────────────────────────
        formatting_issues = formatting_result.get("issues", [])
        for issue in formatting_issues:
            issue_str = str(issue)
            improvements.append({
                "action":         f"Fix formatting issue: {issue_str}",
                "impact":         "Medium",
                "priority":       3,
                "category":       "Formatting",
                "estimated_time": "10 minutes",
            })

        recommended_skills = skill_result.get("recommended_skills", [])
        for skill in _top_n(recommended_skills, 3):
            improvements.append({
                "action":         f"Consider adding '{skill}' — it is commonly expected for this role",
                "impact":         "Medium",
                "priority":       3,
                "category":       "Skills",
                "estimated_time": "2 minutes",
            })

        formatting_score = float(formatting_result.get("score", 100))
        if 40 <= formatting_score < 65:
            improvements.append({
                "action":         (
                    "Improve section content depth — add quantified achievements "
                    "(e.g., 'reduced load time by 40%') rather than listing duties"
                ),
                "impact":         "Medium",
                "priority":       3,
                "category":       "Content",
                "estimated_time": "1-2 hours",
            })

        # ── Priority 4: Low ──────────────────────────────────────────
        resume_text = resume_data.get("text", "").lower()

        if "linkedin.com" not in resume_text:
            improvements.append({
                "action":         "Add your LinkedIn profile URL to the contact header",
                "impact":         "Low",
                "priority":       4,
                "category":       "Formatting",
                "estimated_time": "2 minutes",
            })

        if "github.com" not in resume_text:
            improvements.append({
                "action":         "Add your GitHub profile URL — especially valuable for technical roles",
                "impact":         "Low",
                "priority":       4,
                "category":       "Formatting",
                "estimated_time": "2 minutes",
            })

        has_summary = any(
            kw in resume_text
            for kw in ("summary", "objective", "profile", "about me")
        )
        if not has_summary:
            improvements.append({
                "action":         (
                    "Add a 3-4 sentence Professional Summary at the top of your resume "
                    "tailored to the target role"
                ),
                "impact":         "Low",
                "priority":       4,
                "category":       "Sections",
                "estimated_time": "15 minutes",
            })

        has_certs = section_presence.get("certifications", False)
        if not has_certs:
            improvements.append({
                "action":         (
                    "Add a Certifications section if you hold any relevant certifications — "
                    "they can boost ATS score by up to 5 points"
                ),
                "impact":         "Low",
                "priority":       4,
                "category":       "Sections",
                "estimated_time": "5 minutes",
            })

        # Sort by priority then impact
        impact_order = {"High": 0, "Medium": 1, "Low": 2}
        improvements.sort(key=lambda x: (x["priority"], impact_order.get(x["impact"], 3)))

        return improvements

    # ------------------------------------------------------------------
    # Quick wins
    # ------------------------------------------------------------------

    def _build_quick_wins(self, improvements: list[dict]) -> list[str]:
        return [
            item["action"]
            for item in improvements
            if item.get("estimated_time") in QUICK_WIN_TIMES
        ]

    # ------------------------------------------------------------------
    # Top priorities
    # ------------------------------------------------------------------

    def _build_top_priorities(self, improvements: list[dict]) -> list[str]:
        return [item["action"] for item in improvements[:5]]

    # ------------------------------------------------------------------
    # Strength heatmap
    # ------------------------------------------------------------------

    def _build_strength_heatmap(
        self,
        section_scores_raw: dict,
        keyword_result: dict,
        formatting_result: dict,
        semantic_result: dict,
    ) -> dict:
        def _entry(score: float, label: str) -> dict:
            s = _clamp(score)
            return {"score": round(s, 1), "level": _level(s), "label": label}

        skills_score   = _clamp(float(section_scores_raw.get("skills", 0)))
        exp_score      = _clamp(float(section_scores_raw.get("experience", 0)))
        edu_score      = _clamp(float(section_scores_raw.get("education", 0)))
        proj_score     = _clamp(float(section_scores_raw.get("projects", 0)))
        cert_score     = _clamp(float(section_scores_raw.get("certifications", 0)))
        fmt_score      = _clamp(float(formatting_result.get("score", 0)))
        sem_score      = _clamp(float(semantic_result.get("score", 0)))

        # Keyword score: average density vs keyword_score
        kw_score_raw   = float(keyword_result.get("keyword_score", 0))
        kw_score       = _clamp(kw_score_raw)

        present_skills  = len(keyword_result.get("present_keywords", []))
        total_skills    = present_skills + len(keyword_result.get("missing_keywords", []))
        kw_label        = (
            f"Keywords: {present_skills}/{total_skills} JD keywords matched"
            if total_skills > 0
            else f"Keywords: score {kw_score:.0f}/100"
        )

        return {
            "skills":       _entry(skills_score,  f"Skills: score {skills_score:.0f}/100"),
            "experience":   _entry(exp_score,      f"Experience: score {exp_score:.0f}/100"),
            "education":    _entry(edu_score,      f"Education: score {edu_score:.0f}/100"),
            "projects":     _entry(proj_score,     f"Projects: score {proj_score:.0f}/100"),
            "certifications": _entry(cert_score,   f"Certifications: score {cert_score:.0f}/100"),
            "keywords":     _entry(kw_score,       kw_label),
            "formatting":   _entry(fmt_score,      f"Formatting: score {fmt_score:.0f}/100"),
            "semantic_fit": _entry(sem_score,      f"Semantic Fit: {sem_score:.0f}/100 content relevance"),
        }

    # ------------------------------------------------------------------
    # Recruiter feedback
    # ------------------------------------------------------------------

    def _build_recruiter_feedback(
        self,
        total_score: float,
        band: str,
        skill_result: dict,
        resume_data: dict,
        stuffing_result: dict,
        completeness_result: dict,
        jd_data: dict,
    ) -> dict:
        match_pct       = float(skill_result.get("match_percentage", 0))
        present_skills  = skill_result.get("present_skills", [])
        missing_skills  = skill_result.get("missing_skills", [])
        has_contact     = resume_data.get("has_contact_info", True)
        stuffing        = stuffing_result.get("detected", False)
        stuffed_words   = stuffing_result.get("stuffed_words", [])
        missing_sections= completeness_result.get("missing_sections", [])
        job_title       = jd_data.get("job_title", "this role")

        # Overall impression
        impression = self._overall_impression(
            total_score, band, match_pct, stuffing, has_contact, missing_sections, job_title
        )

        # Strengths
        strengths = self._build_strengths(
            total_score, match_pct, present_skills, has_contact, resume_data
        )

        # Concerns
        concerns = self._build_concerns(
            total_score, match_pct, missing_skills, stuffing, stuffed_words,
            has_contact, missing_sections
        )

        # Recruiter questions
        questions = self._build_recruiter_questions(
            skill_result, resume_data, stuffing, stuffed_words, completeness_result
        )

        # Recommendation
        recommendation = self._recommendation(total_score)
        hire_likelihood = HIRE_LIKELIHOOD_MAP.get(recommendation, "Unknown")

        return {
            "overall_impression": impression,
            "strengths":          strengths,
            "concerns":           concerns,
            "questions":          questions,
            "recommendation":     recommendation,
            "hire_likelihood":    hire_likelihood,
        }

    def _overall_impression(
        self,
        total_score: float,
        band: str,
        match_pct: float,
        stuffing: bool,
        has_contact: bool,
        missing_sections: list,
        job_title: str,
    ) -> str:
        if band == "excellent":
            base = (
                f"This resume presents a compelling and well-structured candidacy for {job_title}. "
                f"The candidate demonstrates strong alignment with our requirements, covering "
                f"{match_pct:.0f}% of the skills we're looking for. "
                f"With an ATS score of {total_score:.0f}/100, this would comfortably pass our screening filters."
            )
        elif band == "good":
            base = (
                f"This is a solid resume for {job_title} with good fundamentals in place. "
                f"Skill coverage sits at {match_pct:.0f}%, which is above our threshold. "
                f"A few targeted improvements would push this into our 'strong candidate' tier."
            )
        elif band == "moderate":
            base = (
                f"This resume shows potential for {job_title} but falls short in several areas. "
                f"With only {match_pct:.0f}% skill alignment, the candidate would likely struggle "
                f"to clear automated screening without revisions. "
                f"The content needs stronger keyword integration and section depth."
            )
        else:
            base = (
                f"This resume, as submitted, is unlikely to pass ATS screening for {job_title}. "
                f"Critical gaps — including {match_pct:.0f}% skill match and structural deficiencies — "
                f"significantly reduce shortlisting probability. "
                f"A substantial revision is recommended before reapplication."
            )

        addendum = ""
        if stuffing:
            addendum += " Note: the document contains repeated keyword clusters that may flag as stuffing."
        if not has_contact:
            addendum += " Contact information appears to be missing, which is an immediate disqualifier."
        if missing_sections:
            addendum += f" Key sections ({', '.join(missing_sections[:2])}) are absent."

        return base + addendum

    def _build_strengths(
        self,
        total_score: float,
        match_pct: float,
        present_skills: list,
        has_contact: bool,
        resume_data: dict,
    ) -> list[str]:
        strengths = []
        if match_pct >= 70:
            strengths.append(
                f"Strong skill alignment at {match_pct:.0f}% — covers most of our core requirements"
            )
        if total_score >= 70:
            strengths.append(
                f"High ATS score ({total_score:.0f}/100) — will pass most automated screening systems"
            )
        if has_contact:
            strengths.append("Contact information is clearly presented and complete")
        if present_skills:
            top_skills = _join_items(present_skills, 3, "relevant technologies")
            strengths.append(f"Demonstrates proficiency in key technologies: {top_skills}")
        word_count = int(resume_data.get("word_count", 0))
        if word_count >= 400:
            strengths.append(
                f"Resume length ({word_count} words) is appropriate and provides sufficient detail"
            )
        page_count = int(resume_data.get("page_count", 0))
        if page_count in (1, 2):
            strengths.append(
                f"Concise {page_count}-page format is well-suited for ATS and recruiter review"
            )

        # Ensure at least 3 strengths
        if len(strengths) < 3:
            strengths.append("Resume follows a conventional structure that ATS systems can parse")
        if len(strengths) < 3:
            strengths.append("Demonstrates awareness of the target role's requirements")

        return strengths[:5]

    def _build_concerns(
        self,
        total_score: float,
        match_pct: float,
        missing_skills: list,
        stuffing: bool,
        stuffed_words: list,
        has_contact: bool,
        missing_sections: list,
    ) -> list[str]:
        concerns = []
        if match_pct < 50:
            top_missing = _join_items(missing_skills, 3, "several required skills")
            concerns.append(
                f"Skill gap is significant — missing {top_missing} which are listed as requirements"
            )
        if stuffing:
            top_stuffed = _join_items(stuffed_words, 2, "certain keywords")
            concerns.append(
                f"Keyword stuffing detected around terms like {top_stuffed} — "
                f"this can trigger spam filters and appears unnatural to reviewers"
            )
        if not has_contact:
            concerns.append(
                "No contact information found — the candidate cannot be reached for follow-up"
            )
        if missing_sections:
            concerns.append(
                f"Missing sections: {', '.join(missing_sections[:3])} — "
                f"these are expected for this type of role"
            )
        if total_score < 55:
            concerns.append(
                f"Overall ATS score of {total_score:.0f}/100 suggests the resume "
                f"is unlikely to surface in keyword-filtered searches"
            )

        # Ensure at least 2 concerns
        if len(concerns) < 2:
            concerns.append("Content could be strengthened with more quantified achievements")

        return concerns[:4]

    def _build_recruiter_questions(
        self,
        skill_result: dict,
        resume_data: dict,
        stuffing: bool,
        stuffed_words: list,
        completeness_result: dict,
    ) -> list[str]:
        questions = []
        missing_skills  = skill_result.get("missing_skills", [])
        section_presence= completeness_result.get("section_presence", {})
        resume_text     = resume_data.get("text", "").lower()

        if missing_skills:
            top_skill = missing_skills[0] if missing_skills else "the required technologies"
            questions.append(
                f"You don't mention {top_skill} on your resume — "
                f"do you have any experience with it, even informally?"
            )

        if not section_presence.get("projects", False):
            questions.append(
                "Can you walk me through any side projects, open-source contributions, "
                "or personal work that demonstrates your technical abilities?"
            )

        if stuffing and stuffed_words:
            top_word = stuffed_words[0]
            questions.append(
                f"I noticed '{top_word}' appears quite frequently in your resume — "
                f"can you give me a specific example of how you've used it in a professional context?"
            )

        if not section_presence.get("experience", False):
            questions.append(
                "Your resume doesn't include a clear work experience section — "
                "can you describe your professional background in more detail?"
            )

        if "linkedin.com" not in resume_text:
            questions.append(
                "Do you have a LinkedIn profile or online portfolio we could review "
                "to learn more about your work history?"
            )

        # Generic fallback questions to round out to at least 3
        generic = [
            "What draws you to this particular role and company at this stage in your career?",
            "Can you describe your most impactful project and your specific technical contribution?",
            "How do you stay current with the latest developments in your field?",
        ]
        for q in generic:
            if len(questions) >= 5:
                break
            if q not in questions:
                questions.append(q)

        return questions[:5]

    def _recommendation(self, total_score: float) -> str:
        for threshold, label in RECOMMENDATION_THRESHOLDS:
            if total_score >= threshold:
                return label
        return "Strong No"

    # ------------------------------------------------------------------
    # Confidence
    # ------------------------------------------------------------------

    def _build_confidence(self, total_score: float) -> str:
        if total_score >= CONFIDENCE_HIGH_THRESHOLD:
            return "high"
        if total_score >= CONFIDENCE_MEDIUM_THRESHOLD:
            return "medium"
        return "low"

    # ------------------------------------------------------------------
    # Interview readiness hint
    # ------------------------------------------------------------------

    def _build_readiness_hint(self, skill_result: dict) -> str:
        match_pct      = float(skill_result.get("match_percentage", 0))
        missing_skills = skill_result.get("missing_skills", [])

        if match_pct >= READINESS_HIGH:
            return (
                "Your skill coverage is strong — focus on preparing deep technical examples "
                "for the matched skills to impress in the interview."
            )
        elif match_pct >= READINESS_MEDIUM:
            top2 = _join_items(missing_skills, 2, "the identified skill gaps")
            return (
                f"You cover most key skills; brush up on {top2} before the interview "
                f"to address the likely gap questions with confidence."
            )
        else:
            top3 = _join_items(missing_skills, 3, "the core required skills")
            return (
                f"Significant skill gaps exist; invest time learning {top3} before applying — "
                f"interviewers will almost certainly probe these areas."
            )

    # ------------------------------------------------------------------
    # Empty result fallback
    # ------------------------------------------------------------------

    def _empty_result(self) -> dict:
        empty_heatmap_entry = {"score": 0.0, "level": "missing", "label": "No data available"}
        return {
            "why_score": (
                "Unable to generate a score explanation due to insufficient data. "
                "Please ensure all analyzers have completed successfully."
            ),
            "score_band": "very_poor",
            "improvements": [],
            "top_priorities": [],
            "quick_wins": [],
            "recruiter_feedback": {
                "overall_impression": "Analysis data is incomplete — please re-run the analysis.",
                "strengths": [],
                "concerns": ["Analysis could not be completed due to missing data."],
                "questions": ["Could you resubmit your resume for a full analysis?"],
                "recommendation": "No",
                "hire_likelihood": "Unknown",
            },
            "strength_heatmap": {
                "skills":         {**empty_heatmap_entry},
                "experience":     {**empty_heatmap_entry},
                "education":      {**empty_heatmap_entry},
                "projects":       {**empty_heatmap_entry},
                "certifications": {**empty_heatmap_entry},
                "keywords":       {**empty_heatmap_entry},
                "formatting":     {**empty_heatmap_entry},
                "semantic_fit":   {**empty_heatmap_entry},
            },
            "resume_confidence": "low",
            "interview_readiness_hint": (
                "Analysis incomplete — unable to assess interview readiness."
            ),
        }
