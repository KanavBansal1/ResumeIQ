"""
ATS Scorer service for ResumeIQ.

Scoring factors (configurable weights, default sum = 1.0):
  keyword_match        25%  – JD keyword coverage in resume text
  semantic_similarity  30%  – sentence-transformer cosine similarity
  section_completeness 20%  – critical sections present and populated
  formatting           10%  – length, structure, contact info
  skill_match          15%  – required JD skills covered

Post-computation:
  • Keyword stuffing penalty   (up to –30 pts)
  • Certification bonus        (up to +5 pts)

Public API:
    scorer = ATSScorer()
    result = scorer.score(resume_data, jd_data)
"""

import re
import math
import logging
from collections import Counter
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_WEIGHTS: dict[str, float] = {
    "keyword_match":        0.25,
    "semantic_similarity":  0.30,
    "section_completeness": 0.20,
    "formatting":           0.10,
    "skill_match":          0.15,
}

# Piecewise linear calibration anchors: (cosine_similarity, ats_score)
# Reflects realistic sentence-transformer cosine similarity distribution for
# resume vs. job-description pairs with all-MiniLM-L6-v2.
_SIM_ANCHORS: list[tuple[float, float]] = [
    (0.00,  0.0),
    (0.15, 10.0),
    (0.30, 25.0),
    (0.42, 42.0),
    (0.52, 57.0),
    (0.62, 70.0),
    (0.72, 82.0),
    (0.83, 92.0),
    (1.00, 100.0),
]

# English stop words for keyword extraction
_STOP_WORDS: frozenset[str] = frozenset(
    """a about above after again against all also am an and any are aren't
    as at be because been before being below between both but by can can't
    cannot could couldn't did didn't do does doesn't doing don't down during
    each few for from further get goes great had hadn't has hasn't have
    haven't having he he'd he'll he's her here here's hers herself him
    himself his how how's i i'd i'll i'm i've if in into is isn't it it's
    its itself just know let's like look made make many me more most mustn't
    my myself new no nor not of off on once only or other ought our ours
    ourselves out over own same shan't she she'd she'll she's should
    shouldn't so some such than that that's the their theirs them themselves
    then there there's these they they'd they'll they're they've this those
    through to too under until up using very want was wasn't we we'd we'll
    we're we've were weren't what what's when when's where where's which
    while who who's whom why why's will with won't would wouldn't you you'd
    you'll you're you've your yours yourself yourselves years experience
    strong excellent required responsibilities ability knowledge team good
    working great including looking ideal candidate""".split()
)

# ATS-relevant section weights for completeness scoring
_COMPLETENESS_WEIGHTS: dict[str, float] = {
    "experience":     0.30,
    "skills":         0.25,
    "education":      0.20,
    "projects":       0.15,
    "certifications": 0.10,
}

# Keyword stuffing configuration
_STUFFING_COUNT_THRESHOLD   = 5    # flag if keyword appears more than this many times
_STUFFING_DENSITY_THRESHOLD = 0.03 # flag if keyword density > 3 %
_STUFFING_PENALTY_PER_KW    = 3    # ATS points deducted per stuffed keyword
_STUFFING_MAX_PENALTY       = 30   # ceiling on total stuffing penalty

# Certification bonus
_CERT_BONUS_MAX = 5.0


# ─────────────────────────────────────────────────────────────────────────────
# ATSScorer
# ─────────────────────────────────────────────────────────────────────────────

class ATSScorer:
    """
    Multi-factor ATS scoring engine.

    Parameters
    ----------
    model_name : sentence-transformer model identifier
    weights    : dict overriding DEFAULT_WEIGHTS (must sum to 1.0)
    """

    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        weights: Optional[dict] = None,
    ) -> None:
        self._model_name = model_name
        self._model      = None          # lazy-loaded on first use
        self._weights    = {**DEFAULT_WEIGHTS, **(weights or {})}
        self._validate_weights()

    # ── Public ────────────────────────────────────────────────────────────────

    def score(self, resume_data: dict, jd_data: dict) -> dict:
        """
        Compute a comprehensive ATS score.

        Parameters
        ----------
        resume_data : output of ResumeParser.parse()
        jd_data     : dict with keys text, required_skills, preferred_skills,
                      keywords, job_title, experience_required

        Returns
        -------
        dict with total_score, grade, confidence_score, breakdown,
        section_scores, keyword_result, semantic_result, stuffing_result,
        skill_result, formatting_result, risks, strength_heatmap, penalties
        """
        resume_text = resume_data.get("text", "")
        jd_text     = jd_data.get("text", "")
        sections    = resume_data.get("sections", {})

        # ── Factor scoring ────────────────────────────────────────────────────
        keyword_result     = self._score_keywords(resume_text, jd_data)
        semantic_result    = self._score_semantic(resume_text, jd_text)
        completeness_result = self._score_section_completeness(sections)
        formatting_result  = self._score_formatting(resume_data)
        skill_result       = self._score_skills(
            sections.get("skills", []),
            jd_data.get("required_skills", []),
        )

        # ── Section-by-section scores ─────────────────────────────────────────
        section_scores = self._compute_section_scores(sections, jd_data)

        # ── Keyword stuffing ──────────────────────────────────────────────────
        stuffing_result = self._detect_keyword_stuffing(resume_text, jd_data)

        # ── Weighted composite score ──────────────────────────────────────────
        raw_score = (
            keyword_result["score"]      * self._weights["keyword_match"]
            + semantic_result["score"]   * self._weights["semantic_similarity"]
            + completeness_result["score"] * self._weights["section_completeness"]
            + formatting_result["score"] * self._weights["formatting"]
            + skill_result["score"]      * self._weights["skill_match"]
        )

        # ── Certification bonus ───────────────────────────────────────────────
        cert_bonus = self._compute_cert_bonus(
            sections.get("certifications", []),
            jd_data.get("text", ""),
        )

        # ── Apply penalty and bonus ───────────────────────────────────────────
        final_score = raw_score - stuffing_result["penalty"] + cert_bonus
        final_score = max(0.0, min(100.0, final_score))

        # ── Derived metrics ───────────────────────────────────────────────────
        confidence_score  = self._compute_confidence(
            resume_data, keyword_result, semantic_result
        )
        grade             = self._compute_grade(final_score)
        risks             = self._detect_risks(
            resume_data, jd_data,
            keyword_result, semantic_result, stuffing_result, completeness_result,
        )
        strength_heatmap  = self._compute_strength_heatmap(section_scores)
        hiring_probability = self._estimate_hiring_probability(
            final_score, semantic_result["score"], skill_result["score"]
        )

        # ── Aggregate penalties list ──────────────────────────────────────────
        all_penalties = list(stuffing_result["penalties"])
        if stuffing_result["penalty"] > 0:
            all_penalties.append({
                "reason": "Keyword stuffing total deduction",
                "points": -stuffing_result["penalty"],
            })

        return {
            "total_score":         round(final_score, 1),
            "raw_score":           round(raw_score, 1),
            "grade":               grade,
            "confidence_score":    round(confidence_score, 1),
            "hiring_probability":  round(hiring_probability, 1),
            "cert_bonus":          round(cert_bonus, 1),
            "breakdown": {
                "keyword_match_score":        round(keyword_result["score"], 1),
                "semantic_score":             round(semantic_result["score"], 1),
                "section_completeness_score": round(completeness_result["score"], 1),
                "formatting_score":           round(formatting_result["score"], 1),
                "skill_match_score":          round(skill_result["score"], 1),
            },
            "section_scores":        section_scores,
            "keyword_result":        keyword_result,
            "semantic_result":       semantic_result,
            "stuffing_result":       stuffing_result,
            "skill_result":          skill_result,
            "formatting_result":     formatting_result,
            "completeness_result":   completeness_result,
            "penalties":             all_penalties,
            "risks":                 risks,
            "strength_heatmap":      strength_heatmap,
        }

    # ── Factor 1: Keyword Match ───────────────────────────────────────────────

    def _score_keywords(self, resume_text: str, jd_data: dict) -> dict:
        """
        Check what fraction of JD keywords appear in the resume.
        Uses word-boundary-aware matching and supports multi-word keywords.
        """
        resume_lower = resume_text.lower()
        resume_words = re.findall(r"\b\w+\b", resume_lower)
        word_count   = len(resume_words)
        word_freq    = Counter(resume_words)

        # Prefer pre-extracted JD keywords; fall back to on-the-fly extraction
        jd_keywords: list[str] = jd_data.get("keywords", [])
        if not jd_keywords:
            jd_text = jd_data.get("text", "")
            jd_keywords = self._extract_keywords(jd_text, top_n=40)

        # Also include required + preferred skills as keywords
        extra = jd_data.get("required_skills", []) + jd_data.get("preferred_skills", [])
        all_keywords = list(dict.fromkeys(jd_keywords + extra))  # deduplicate, order-stable

        if not all_keywords:
            return {
                "score":            50.0,
                "present_keywords": [],
                "missing_keywords": [],
                "keyword_density":  {},
                "match_ratio":      0.5,
            }

        present: list[str]          = []
        missing: list[str]          = []
        keyword_density: dict[str, int] = {}

        for kw in all_keywords:
            kw_lower = kw.lower()
            if " " in kw_lower:
                count = len(re.findall(re.escape(kw_lower), resume_lower))
            else:
                count = word_freq.get(kw_lower, 0)

            if count > 0:
                present.append(kw)
                keyword_density[kw] = count
            else:
                missing.append(kw)

        match_ratio = len(present) / len(all_keywords)
        score = match_ratio * 100

        return {
            "score":            round(score, 1),
            "present_keywords": present,
            "missing_keywords": missing,
            "keyword_density":  keyword_density,
            "match_ratio":      round(match_ratio, 4),
        }

    # ── Factor 2: Semantic Similarity ─────────────────────────────────────────

    def _score_semantic(self, resume_text: str, jd_text: str) -> dict:
        """
        Cosine similarity via sentence-transformers with a TF-IDF fallback.
        Raw cosine similarity is mapped to an ATS score via calibrated
        piecewise-linear anchors.
        """
        model = self._load_model()

        if model is not None:
            try:
                # Chunked embedding: average embeddings of overlapping 1 500-char
                # windows so the full resume content influences the score.
                resume_emb = self._embed_chunked(model, resume_text, chunk_size=1500)
                jd_emb     = self._embed_chunked(model, jd_text,     chunk_size=1500)

                # Both are L2-normalised, so dot product == cosine similarity
                cosine_sim = float(np.dot(resume_emb, jd_emb))
                cosine_sim = max(0.0, min(1.0, cosine_sim))  # numerical safety

                score = self._calibrate_similarity(cosine_sim)

                # Also compute section-level similarities for the heatmap
                section_sims = self._score_section_similarities(model, resume_text, jd_text)

                return {
                    "score":               round(score, 1),
                    "cosine_similarity":   round(cosine_sim, 4),
                    "method":              "sentence_transformer",
                    "section_similarities": section_sims,
                }
            except Exception as exc:
                logger.warning("sentence-transformer scoring failed: %s", exc)

        return self._score_semantic_tfidf(resume_text, jd_text)

    def _embed_chunked(self, model, text: str, chunk_size: int = 1500) -> np.ndarray:
        """
        Split text into overlapping chunks, encode each, and return the
        L2-normalised mean embedding.
        """
        stride = chunk_size - 200  # 200-char overlap
        chunks = [text[i: i + chunk_size] for i in range(0, max(1, len(text)), stride)]
        chunks = [c for c in chunks if c.strip()]
        if not chunks:
            chunks = [" "]

        embeddings = model.encode(chunks, normalize_embeddings=True, show_progress_bar=False)
        mean_emb   = np.mean(embeddings, axis=0)
        norm       = np.linalg.norm(mean_emb)
        if norm > 0:
            mean_emb = mean_emb / norm
        return mean_emb

    @staticmethod
    def _calibrate_similarity(sim: float) -> float:
        """Piecewise linear mapping from cosine similarity → ATS score (0–100)."""
        anchors = _SIM_ANCHORS
        if sim <= anchors[0][0]:
            return anchors[0][1]
        if sim >= anchors[-1][0]:
            return anchors[-1][1]
        for i in range(len(anchors) - 1):
            x0, y0 = anchors[i]
            x1, y1 = anchors[i + 1]
            if x0 <= sim <= x1:
                t = (sim - x0) / (x1 - x0)
                return y0 + t * (y1 - y0)
        return sim * 100  # fallback

    def _score_section_similarities(
        self, model, resume_text: str, jd_text: str
    ) -> dict[str, float]:
        """Compute similarity of each resume section against the full JD."""
        # Identify rough section positions via common section keywords
        section_snippets: dict[str, str] = self._extract_section_snippets(resume_text)
        if not section_snippets:
            return {}

        jd_emb = self._embed_chunked(model, jd_text)
        result: dict[str, float] = {}

        for section, snippet in section_snippets.items():
            if not snippet.strip():
                result[section] = 0.0
                continue
            sec_emb  = self._embed_chunked(model, snippet)
            sim      = float(np.dot(sec_emb, jd_emb))
            result[section] = round(max(0.0, min(100.0, self._calibrate_similarity(sim))), 1)

        return result

    @staticmethod
    def _extract_section_snippets(text: str) -> dict[str, str]:
        """
        Very lightweight section splitter for heatmap similarity.
        Returns {section_name: text_snippet}.
        """
        _QUICK_HEADERS = {
            "skills":         re.compile(r"(?i)^\s*(?:technical\s+)?skills?\s*:?\s*$"),
            "experience":     re.compile(r"(?i)^\s*(?:work\s+|professional\s+)?experience\s*:?\s*$"),
            "education":      re.compile(r"(?i)^\s*education(?:al)?(?:\s+background)?\s*:?\s*$"),
            "projects":       re.compile(r"(?i)^\s*projects?\s*:?\s*$"),
            "certifications": re.compile(r"(?i)^\s*certifications?\s*:?\s*$"),
        }
        lines   = text.splitlines()
        buckets: dict[str, list[str]] = {}
        current = None

        for line in lines:
            stripped = line.strip()
            matched  = None
            for name, pat in _QUICK_HEADERS.items():
                if pat.match(stripped):
                    matched = name
                    break
            if matched:
                current = matched
                buckets.setdefault(current, [])
            elif current:
                buckets[current].append(line)

        return {k: "\n".join(v) for k, v in buckets.items()}

    def _score_semantic_tfidf(self, resume_text: str, jd_text: str) -> dict:
        """TF-IDF cosine similarity fallback (no neural model required)."""
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity as sk_cosine

            vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=5000)
            mat = vec.fit_transform([resume_text, jd_text])
            sim = float(sk_cosine(mat[0:1], mat[1:2])[0][0])
            # TF-IDF similarity tends to be lower; scale up by a factor
            score = min(100.0, sim * 140.0)
            return {
                "score":               round(score, 1),
                "cosine_similarity":   round(sim, 4),
                "method":              "tfidf_fallback",
                "section_similarities":{},
            }
        except Exception as exc:
            logger.error("TF-IDF semantic fallback failed: %s", exc)
            return {
                "score":               50.0,
                "cosine_similarity":   0.5,
                "method":              "default_fallback",
                "section_similarities":{},
            }

    # ── Factor 3: Section Completeness ────────────────────────────────────────

    def _score_section_completeness(self, sections: dict) -> dict:
        """
        Weighted sum: each section is either present (full weight) or absent (0).
        An empty list/string counts as absent.
        """
        presence: dict[str, bool] = {}
        for section in _COMPLETENESS_WEIGHTS:
            val = sections.get(section)
            presence[section] = bool(val) if isinstance(val, (list, str)) else False

        score = sum(
            _COMPLETENESS_WEIGHTS[s] * 100
            for s, present in presence.items()
            if present
        )
        missing = [s for s, p in presence.items() if not p]

        return {
            "score":            round(score, 1),
            "section_presence": presence,
            "missing_sections": missing,
        }

    # ── Factor 4: Formatting ──────────────────────────────────────────────────

    def _score_formatting(self, resume_data: dict) -> dict:
        """
        Score based on word count, page count, contact info, summary presence,
        and overall section count.
        """
        score   = 0.0
        issues: list[str] = []
        sections    = resume_data.get("sections", {})
        word_count  = resume_data.get("word_count", 0)
        page_count  = resume_data.get("page_count", 1)
        has_contact = resume_data.get("has_contact_info", False)

        # Word count (ideal 400–900 for a 1–2 page resume)
        if 400 <= word_count <= 900:
            score += 30
        elif 300 <= word_count < 400:
            score += 18
            issues.append(f"Resume is short ({word_count} words; ideal 400–900).")
        elif 900 < word_count <= 1200:
            score += 22
            issues.append(f"Resume is slightly long ({word_count} words).")
        elif word_count < 300:
            score += 5
            issues.append(f"Resume is very short ({word_count} words); ATS may not have enough content to evaluate.")
        else:  # > 1200
            score += 12
            issues.append(f"Resume is too long ({word_count} words); ATS parsers prefer ≤ 2 pages.")

        # Contact information
        if has_contact:
            score += 25
        else:
            issues.append("No contact information detected (email / phone).")

        # Professional summary or objective
        if sections.get("summary", "").strip():
            score += 15
        else:
            issues.append("No professional summary or objective found.")

        # Section count
        populated_sections = sum(
            1 for k in ["skills", "education", "experience", "projects", "certifications"]
            if sections.get(k)
        )
        if populated_sections >= 4:
            score += 30
        elif populated_sections == 3:
            score += 22
        elif populated_sections == 2:
            score += 12
        else:
            issues.append("Resume has fewer than 2 recognisable sections.")

        return {
            "score":       round(min(100.0, score), 1),
            "word_count":  word_count,
            "page_count":  page_count,
            "has_contact": has_contact,
            "issues":      issues,
        }

    # ── Factor 5: Skill Match ─────────────────────────────────────────────────

    def _score_skills(self, resume_skills: list, required_skills: list) -> dict:
        """
        Direct match between resume skills and JD required skills.
        Uses case-insensitive word-boundary comparison.
        """
        if not required_skills:
            # Cannot score without JD skills; give neutral score
            return {
                "score":            50.0,
                "present_skills":   list(resume_skills),
                "missing_skills":   [],
                "match_percentage": 50.0,
            }

        skills_blob = " ".join(resume_skills).lower()
        present: list[str] = []
        missing: list[str] = []

        for skill in required_skills:
            if self._skill_present(skill, skills_blob):
                present.append(skill)
            else:
                missing.append(skill)

        match_pct = len(present) / len(required_skills) * 100

        return {
            "score":            round(match_pct, 1),
            "present_skills":   present,
            "missing_skills":   missing,
            "match_percentage": round(match_pct, 1),
        }

    # ── Section-by-Section Scores ─────────────────────────────────────────────

    def _compute_section_scores(self, sections: dict, jd_data: dict) -> dict[str, float]:
        return {
            "skills":         self._score_skills_section(sections.get("skills", []), jd_data),
            "education":      self._score_education_section(sections.get("education", [])),
            "experience":     self._score_experience_section(sections.get("experience", [])),
            "projects":       self._score_projects_section(sections.get("projects", [])),
            "certifications": self._score_certifications_section(
                sections.get("certifications", []), jd_data
            ),
        }

    def _score_skills_section(self, skills: list, jd_data: dict) -> float:
        if not skills:
            return 0.0

        score = 20.0  # section present

        # Quantity score
        count = len(skills)
        if count >= 15:
            score += 30
        elif count >= 10:
            score += 24
        elif count >= 6:
            score += 16
        elif count >= 3:
            score += 8

        # JD skill alignment
        required = jd_data.get("required_skills", [])
        preferred = jd_data.get("preferred_skills", [])
        all_jd_skills = list(dict.fromkeys(required + preferred))

        if all_jd_skills:
            skills_blob = " ".join(skills).lower()
            matched = sum(
                1 for s in all_jd_skills if self._skill_present(s, skills_blob)
            )
            coverage = matched / len(all_jd_skills)
            score += coverage * 50
        else:
            score += 25  # neutral if no JD skills to compare

        return round(min(100.0, score), 1)

    def _score_education_section(self, education: list) -> float:
        if not education:
            return 0.0

        score = 25.0  # section present
        entry = education[0] if education else {}

        if entry.get("degree"):
            score += 25
        if entry.get("institution"):
            score += 25
        if entry.get("year"):
            score += 15
        if entry.get("gpa"):
            score += 10

        return round(min(100.0, score), 1)

    def _score_experience_section(self, experience: list) -> float:
        if not experience:
            return 0.0

        score = 20.0  # section present

        count = len(experience)
        if count >= 3:
            score += 20
        elif count >= 2:
            score += 15
        else:
            score += 8

        # Quality indicators across entries (stop after first pass)
        has_desc = has_dates = has_tech = has_title = has_company = False
        for entry in experience:
            if entry.get("description") and len(entry["description"]) > 30:
                has_desc = True
            if entry.get("start_date") or entry.get("duration"):
                has_dates = True
            if entry.get("technologies"):
                has_tech = True
            if entry.get("title"):
                has_title = True
            if entry.get("company"):
                has_company = True

        if has_desc:    score += 20
        if has_dates:   score += 15
        if has_tech:    score += 10
        if has_title:   score += 10
        if has_company: score += 5

        return round(min(100.0, score), 1)

    def _score_projects_section(self, projects: list) -> float:
        if not projects:
            return 0.0

        score = 20.0  # section present

        count = len(projects)
        if count >= 3:
            score += 25
        elif count >= 2:
            score += 18
        else:
            score += 10

        has_desc = has_tech = has_url = has_name = False
        for proj in projects:
            if proj.get("description") and len(proj["description"]) > 20:
                has_desc = True
            if proj.get("technologies"):
                has_tech = True
            if proj.get("url"):
                has_url = True
            if proj.get("name"):
                has_name = True

        if has_name:  score += 10
        if has_desc:  score += 20
        if has_tech:  score += 15
        if has_url:   score += 10

        return round(min(100.0, score), 1)

    def _score_certifications_section(self, certifications: list, jd_data: dict) -> float:
        if not certifications:
            return 0.0

        score = 40.0  # section present

        count = len(certifications)
        if count >= 3:
            score += 35
        elif count >= 2:
            score += 25
        else:
            score += 15

        # Relevance bonus: check if cert words appear in JD
        jd_text_lower = jd_data.get("text", "").lower()
        for cert in certifications:
            words = [w for w in cert.lower().split() if len(w) > 3]
            if any(w in jd_text_lower for w in words):
                score += 10
                break

        return round(min(100.0, score), 1)

    # ── Keyword Stuffing Detection ────────────────────────────────────────────

    def _detect_keyword_stuffing(self, resume_text: str, jd_data: dict) -> dict:
        """
        Flag keywords that appear more than _STUFFING_COUNT_THRESHOLD times
        or whose density exceeds _STUFFING_DENSITY_THRESHOLD in the resume.
        """
        resume_lower = resume_text.lower()
        words        = re.findall(r"\b\w+\b", resume_lower)
        word_count   = max(1, len(words))
        word_freq    = Counter(words)

        # Combine JD keywords and required skills as the target set
        jd_keywords = list(jd_data.get("keywords", [])) + list(jd_data.get("required_skills", []))
        # Deduplicate case-insensitively
        seen: set[str] = set()
        unique_kws: list[str] = []
        for kw in jd_keywords:
            kl = kw.lower()
            if kl not in seen:
                seen.add(kl)
                unique_kws.append(kl)

        stuffed_words: list[str]        = []
        penalties: list[dict]           = []
        total_penalty                   = 0.0

        for kw in unique_kws:
            if " " in kw:
                count = len(re.findall(re.escape(kw), resume_lower))
            else:
                count = word_freq.get(kw, 0)

            density = count / word_count
            is_stuffed = (
                count > _STUFFING_COUNT_THRESHOLD
                or density > _STUFFING_DENSITY_THRESHOLD
            )

            if is_stuffed:
                stuffed_words.append(kw)
                excess  = max(0, count - _STUFFING_COUNT_THRESHOLD)
                penalty = min(10.0, excess * _STUFFING_PENALTY_PER_KW)
                total_penalty += penalty
                penalties.append({
                    "keyword": kw,
                    "count":   count,
                    "density": round(density * 100, 2),
                    "penalty": round(penalty, 1),
                    "reason":  (
                        f"'{kw}' appears {count} times "
                        f"({density * 100:.1f}% density) — threshold "
                        f"{_STUFFING_COUNT_THRESHOLD} occurrences / "
                        f"{_STUFFING_DENSITY_THRESHOLD * 100:.0f}% density"
                    ),
                })

        capped_penalty = min(_STUFFING_MAX_PENALTY, total_penalty)

        return {
            "detected":     len(stuffed_words) > 0,
            "stuffed_words": stuffed_words,
            "penalty":      round(capped_penalty, 1),
            "penalties":    penalties,
        }

    # ── Certification Bonus ───────────────────────────────────────────────────

    def _compute_cert_bonus(self, certifications: list, jd_text: str) -> float:
        """Award up to _CERT_BONUS_MAX extra points for having certifications."""
        if not certifications:
            return 0.0
        count = len(certifications)
        bonus = min(_CERT_BONUS_MAX, count * 1.5)
        # Relevance multiplier: full bonus only if any cert aligns with JD
        if jd_text:
            jd_lower = jd_text.lower()
            relevant = any(
                any(w in jd_lower for w in cert.lower().split() if len(w) > 3)
                for cert in certifications
            )
            if not relevant:
                bonus *= 0.5
        return round(bonus, 1)

    # ── Confidence Score ──────────────────────────────────────────────────────

    def _compute_confidence(
        self,
        resume_data: dict,
        keyword_result: dict,
        semantic_result: dict,
    ) -> float:
        """
        How confident are we that the ATS score is accurate?
        Depends on: resume length, model used, keyword coverage.
        """
        score = 0.0

        # Extracted text volume
        wc = resume_data.get("word_count", 0)
        if wc >= 400:
            score += 35
        elif wc >= 200:
            score += 20
        elif wc >= 50:
            score += 8

        # Neural model boosts confidence
        if semantic_result.get("method") == "sentence_transformer":
            score += 30
        elif semantic_result.get("method") == "tfidf_fallback":
            score += 15

        # Keyword coverage
        kw_present = len(keyword_result.get("present_keywords", []))
        kw_total   = kw_present + len(keyword_result.get("missing_keywords", []))
        if kw_total > 0:
            ratio = kw_present / kw_total
            score += ratio * 20

        # Sections found
        sections = resume_data.get("sections", {})
        populated = sum(
            1 for k in ["skills", "education", "experience", "projects"]
            if sections.get(k)
        )
        score += populated * 3.75  # max 15 for all 4

        return round(min(100.0, score), 1)

    # ── Grade ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _compute_grade(score: float) -> str:
        thresholds = [
            (93, "A+"), (87, "A"), (80, "A-"),
            (74, "B+"), (67, "B"), (60, "B-"),
            (54, "C+"), (47, "C"), (40, "C-"),
            (33, "D+"), (25, "D"),
        ]
        for threshold, grade in thresholds:
            if score >= threshold:
                return grade
        return "F"

    # ── Risk Detection ────────────────────────────────────────────────────────

    def _detect_risks(
        self,
        resume_data: dict,
        jd_data: dict,
        keyword_result: dict,
        semantic_result: dict,
        stuffing_result: dict,
        completeness_result: dict,
    ) -> list[dict]:
        """
        Produce a prioritised list of ATS risk items, each with:
          risk, severity (HIGH / MEDIUM / LOW), suggestion
        """
        risks: list[dict] = []
        sections    = resume_data.get("sections", {})
        word_count  = resume_data.get("word_count", 0)
        has_contact = resume_data.get("has_contact_info", False)
        missing_kws = keyword_result.get("missing_keywords", [])
        missing_sec = completeness_result.get("missing_sections", [])

        def _risk(risk: str, severity: str, suggestion: str):
            risks.append({"risk": risk, "severity": severity, "suggestion": suggestion})

        # ── HIGH severity ─────────────────────────────────────────────────────
        if not has_contact:
            _risk(
                "Missing contact information",
                "HIGH",
                "Add your email address, phone number, and LinkedIn profile URL at the top.",
            )
        if "experience" in missing_sec:
            _risk(
                "No work experience section found",
                "HIGH",
                "Add a Work Experience section with job titles, companies, dates, and bullet-point descriptions.",
            )
        if "skills" in missing_sec:
            _risk(
                "No skills section detected",
                "HIGH",
                "Add a dedicated Technical Skills section listing your core competencies.",
            )
        if stuffing_result["detected"]:
            kws = ", ".join(stuffing_result["stuffed_words"][:4])
            _risk(
                f"Keyword stuffing detected ({kws}…)",
                "HIGH",
                "Reduce unnatural repetition of keywords. ATS systems penalise keyword spam.",
            )
        if word_count < 250:
            _risk(
                f"Resume is too short ({word_count} words)",
                "HIGH",
                "Expand your resume to 400–900 words. ATS systems need content to evaluate.",
            )
        if semantic_result["score"] < 40:
            _risk(
                f"Low semantic alignment with job description ({semantic_result['score']:.0f}/100)",
                "HIGH",
                "Align your language and terminology with the job description more closely.",
            )
        if len(missing_kws) > 8:
            top_missing = ", ".join(missing_kws[:6])
            _risk(
                f"{len(missing_kws)} important JD keywords missing",
                "HIGH",
                f"Incorporate these keywords naturally: {top_missing}.",
            )

        # ── MEDIUM severity ───────────────────────────────────────────────────
        if "education" in missing_sec:
            _risk(
                "Education section not found",
                "MEDIUM",
                "Add your academic qualifications, even if they are not directly relevant.",
            )
        if "projects" in missing_sec:
            _risk(
                "No projects section",
                "MEDIUM",
                "Add 2–3 relevant projects with tech stack and links to demonstrate hands-on experience.",
            )
        if not sections.get("summary", "").strip():
            _risk(
                "No professional summary / objective",
                "MEDIUM",
                "Add a 2–3 sentence summary tailored to the target role.",
            )
        if word_count > 1200:
            _risk(
                f"Resume is long ({word_count} words)",
                "MEDIUM",
                "Trim to 2 pages; ATS parsers can struggle with very long documents.",
            )
        if 5 < len(missing_kws) <= 8:
            top_missing = ", ".join(missing_kws[:5])
            _risk(
                f"{len(missing_kws)} JD keywords not found in resume",
                "MEDIUM",
                f"Work in: {top_missing}.",
            )

        # ── LOW severity ──────────────────────────────────────────────────────
        if "certifications" in missing_sec:
            _risk(
                "No certifications listed",
                "LOW",
                "Adding relevant certifications (AWS, Google, Microsoft, etc.) can boost your score.",
            )
        contact = sections.get("contact", {})
        if not contact.get("linkedin"):
            _risk(
                "LinkedIn profile URL not detected",
                "LOW",
                "Add your LinkedIn URL to improve recruiter reachability.",
            )
        if not contact.get("github") and self._is_tech_role(jd_data):
            _risk(
                "GitHub profile not found (tech role)",
                "LOW",
                "Including a GitHub URL demonstrates active coding for technical positions.",
            )

        # Sort: HIGH first, then MEDIUM, then LOW
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        risks.sort(key=lambda r: order.get(r["severity"], 3))
        return risks

    # ── Strength Heatmap ──────────────────────────────────────────────────────

    @staticmethod
    def _compute_strength_heatmap(section_scores: dict[str, float]) -> dict[str, dict]:
        """Map section scores to heatmap levels for frontend visualisation."""
        def _level(score: float) -> str:
            if score >= 80:
                return "excellent"
            if score >= 60:
                return "good"
            if score >= 40:
                return "moderate"
            if score > 0:
                return "weak"
            return "missing"

        return {
            section: {"score": score, "level": _level(score)}
            for section, score in section_scores.items()
        }

    # ── Hiring Probability ────────────────────────────────────────────────────

    @staticmethod
    def _estimate_hiring_probability(
        ats_score: float, semantic_score: float, skill_score: float
    ) -> float:
        """
        Empirical logistic estimate of short-listing probability.
        Weights: ATS score 50%, semantic alignment 30%, skill match 20%.
        """
        composite = (ats_score * 0.50 + semantic_score * 0.30 + skill_score * 0.20)
        # Logistic: centred at composite=65 (strong ATS pass rate ~0.5)
        prob = 100.0 / (1.0 + math.exp(-0.10 * (composite - 65.0)))
        return round(prob, 1)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _load_model(self):
        """Lazy-load the sentence-transformer model (expensive first call)."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self._model_name)
                logger.info("Sentence transformer '%s' loaded.", self._model_name)
            except Exception as exc:
                logger.warning(
                    "Sentence transformer unavailable (%s). Using TF-IDF fallback.", exc
                )
        return self._model

    @staticmethod
    def _skill_present(skill: str, text: str) -> bool:
        """Word-boundary-aware check for a skill in a text blob."""
        escaped = re.escape(skill.lower())
        return bool(re.search(rf"(?<![a-zA-Z0-9]){escaped}(?![a-zA-Z0-9])", text))

    @staticmethod
    def _extract_keywords(text: str, top_n: int = 40) -> list[str]:
        """
        Lightweight keyword extraction via frequency + n-gram filtering.
        Used when JD keywords are not pre-supplied.
        """
        if not text.strip():
            return []
        text_lower = text.lower()

        # Unigrams
        unigrams = re.findall(r"\b[a-zA-Z][a-zA-Z+#\-\.]{1,30}\b", text_lower)
        unigrams = [w for w in unigrams if w not in _STOP_WORDS and len(w) > 2]

        # Adjacent-word bigrams (skip stop-word-heavy combinations)
        words_for_bigrams = re.findall(r"\b[a-zA-Z][a-zA-Z\-\.]*\b", text_lower)
        bigrams = [
            f"{words_for_bigrams[i]} {words_for_bigrams[i+1]}"
            for i in range(len(words_for_bigrams) - 1)
            if words_for_bigrams[i]     not in _STOP_WORDS
            and words_for_bigrams[i+1]  not in _STOP_WORDS
        ]

        freq = Counter(unigrams + bigrams)
        return [kw for kw, _ in freq.most_common(top_n)]

    @staticmethod
    def _is_tech_role(jd_data: dict) -> bool:
        """Heuristic: is this a software / technical role?"""
        indicators = {
            "software", "developer", "engineer", "backend", "frontend",
            "full stack", "data", "devops", "cloud", "python", "java",
            "javascript", "machine learning", "ml",
        }
        text = (jd_data.get("text", "") + " " + jd_data.get("job_title", "")).lower()
        return any(ind in text for ind in indicators)

    def _validate_weights(self) -> None:
        total = sum(self._weights.values())
        if not (0.98 <= total <= 1.02):
            logger.warning(
                "ATS weight sum is %.4f (expected 1.0). Scores may be out of range.", total
            )
