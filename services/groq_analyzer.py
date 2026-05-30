"""
GroqAnalyzer — AI-powered resume analysis via the Groq API.

Replaces all local ML scoring (ATSScorer, SkillAnalyzer, KeywordAnalyzer,
RecommendationEngine) with a single structured Groq inference call.

Public API
----------
    analyzer = GroqAnalyzer()
    result   = analyzer.analyze(resume_text, jd_text)

The returned dict always has every required key (never raises on callers).
If the API call fails, a safe fallback dict is returned and the error is logged.
"""

import json
import logging
import os
import re

import requests

logger = logging.getLogger(__name__)

GROQ_API_KEY = os.environ.get(
    "GROQ_API_KEY",
    "your-groq-api-key-here",
).strip()                          # strip whitespace/newlines that break the header
GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL    = "llama-3.3-70b-versatile"
TIMEOUT_SECS  = 30                 # explicit 30-second timeout as required

_SYSTEM_PROMPT = """
You are an expert ATS (Applicant Tracking System) and Resume Analyst.
You will receive a resume and a job description.
Analyze them thoroughly and return ONLY a valid JSON object with
no extra text, no markdown, no explanation.
"""


class GroqAnalyzer:
    """
    Sends resume + JD to Groq and returns a fully-structured analysis dict.
    """

    # ── Public ────────────────────────────────────────────────────────────────

    def get_fallback_response(self) -> dict:
        """Public alias for _fallback — used by callers that catch exceptions."""
        return self._fallback("Analysis service temporarily unavailable. Please try again.")

    def analyze(self, resume_text, jd_text: str) -> dict:
        """
        Analyse resume_text against jd_text via Groq.

        resume_text may arrive as a str or (defensively) a dict — both are
        handled.  On any failure the error is fully printed and a safe
        fallback dict is returned so the caller never crashes.
        """
        # ── Requirement 5: guards at the very start of analyze() ─────────────

        # Coerce resume_text to a plain string (handles dict, bytes, None)
        if isinstance(resume_text, dict):
            resume_text = (
                resume_text.get("raw_text")
                or resume_text.get("text")
                or ""
            )
        elif isinstance(resume_text, bytes):
            resume_text = resume_text.decode("utf-8", errors="replace")

        resume_text = str(resume_text or "").strip()

        # Requirement 5a: check resume_text early
        if not resume_text or len(resume_text.strip()) < 50:
            print(
                f"ERROR: resume_text is empty or too short "
                f"({len(resume_text)} chars) — returning fallback"
            )
            logger.error(
                "GroqAnalyzer.analyze: resume_text is empty or < 50 chars (%d chars). "
                "The PDF was not parsed correctly.",
                len(resume_text),
            )
            return self._fallback(
                "Resume text is empty. Please upload a text-based PDF and parse it first."
            )

        # Coerce jd_text to a plain string
        jd_text = str(jd_text or "").strip()

        # Requirement 5b: check jd_text early
        if not jd_text or len(jd_text.strip()) < 10:
            print(
                f"ERROR: jd_text is empty or too short "
                f"({len(jd_text)} chars) — returning fallback"
            )
            logger.warning("GroqAnalyzer: jd_text is empty or too short — returning fallback.")
            return self._fallback(
                "Please enter a job description before running the analysis."
            )

        # ── Check 2: MD5 hashes — if same every time, input text is identical ──
        import hashlib as _hashlib
        resume_hash = _hashlib.md5(resume_text.encode("utf-8", errors="replace")).hexdigest()
        jd_hash     = _hashlib.md5(jd_text.encode("utf-8",     errors="replace")).hexdigest()
        print("=== GROQ INPUT FINGERPRINT ===")
        print(f"RESUME HASH: {resume_hash}  (length={len(resume_text)})")
        print(f"JD HASH:     {jd_hash}  (length={len(jd_text)})")
        print(f"resume_text FIRST 200: {resume_text[:200]!r}")
        print(f"resume_text LAST  100: {resume_text[-100:]!r}")
        print(f"jd_text     FIRST 200: {jd_text[:200]!r}")

        # ── Truncate to safe token budget ─────────────────────────────────────
        resume_text = resume_text[:3000]
        jd_text     = jd_text[:2000]

        # ── Strip non-ASCII (prevents HTTP 400 from malformed PDF chars) ─────
        resume_text = re.sub(r"[^\x00-\x7F]+", " ", resume_text)
        jd_text     = re.sub(r"[^\x00-\x7F]+", " ", jd_text)
        resume_text = resume_text.replace('"', "'").replace("\\", " ")
        jd_text     = jd_text.replace('"', "'").replace("\\", " ")
        resume_text = re.sub(r" {3,}", "  ", resume_text).strip()
        jd_text     = re.sub(r" {3,}", "  ", jd_text).strip()

        # Print post-sanitize hashes to confirm they still differ
        rs_hash = _hashlib.md5(resume_text.encode("utf-8", errors="replace")).hexdigest()
        jd_hash2 = _hashlib.md5(jd_text.encode("utf-8", errors="replace")).hexdigest()
        print(f"POST-SANITIZE resume hash: {rs_hash}  jd hash: {jd_hash2}")

        # ── Build user prompt ──────────────────────────────────────────────────
        user_prompt = (
            "Resume Text:\n"
            + resume_text
            + "\n\nJob Description:\n"
            + jd_text
            + """

Return ONLY this exact JSON structure with real computed values — no extra text:
{
  "ats_score": <integer 0-100>,
  "confidence_score": <integer 0-100>,
  "industry": "<detected industry>",
  "section_scores": {
    "skills": <0-100>,
    "education": <0-100>,
    "experience": <0-100>,
    "projects": <0-100>,
    "certifications": <0-100>
  },
  "present_keywords": ["keyword1", "keyword2"],
  "missing_keywords": ["keyword3", "keyword4"],
  "present_skills": ["skill1", "skill2"],
  "missing_skills": ["skill3", "skill4"],
  "keyword_match_percentage": <integer 0-100>,
  "skill_match_percentage": <integer 0-100>,
  "strengths": ["strength1", "strength2", "strength3"],
  "weaknesses": ["weakness1", "weakness2"],
  "ats_risks": ["risk1", "risk2"],
  "recruiter_feedback": "<2-3 sentences>",
  "top_recommendations": ["rec1", "rec2", "rec3", "rec4", "rec5"],
  "readability_score": <integer 0-100>,
  "completeness_score": <integer 0-100>,
  "keyword_stuffing_detected": false,
  "interview_readiness_score": <integer 0-100>,
  "hiring_probability": "Low"
}"""
        )

        # ── Fix 4: build payload with explicit timeout=30 ─────────────────────
        headers = {
            "Authorization": "Bearer " + GROQ_API_KEY,   # GROQ_API_KEY already stripped
            "Content-Type": "application/json",
        }
        # temperature=0.7 gives meaningful variation between different inputs.
        # 0.3 was too low — near-deterministic outputs masked input differences.
        payload = {
            "model":       GROQ_MODEL,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT.strip()},
                {"role": "user",   "content": user_prompt},
            ],
            "temperature": 0.7,
            "max_tokens":  2000,
        }

        print(f"API key last 6:      ...{GROQ_API_KEY[-6:]}")
        print(f"Model:               {GROQ_MODEL}")
        print(f"Payload chars:       {len(str(payload))}")

        # ── Fix 2: explicit error logging for every failure branch ────────────
        content = ""
        try:
            response = requests.post(
                GROQ_ENDPOINT,
                headers=headers,
                json=payload,
                timeout=30,          # Fix 4: explicit 30-second timeout
            )

            print(f"Groq status code:    {response.status_code}")
            print(f"Groq raw response:   {response.text[:500]}")

            if response.status_code != 200:
                print(
                    f"=== GROQ API ERROR ===\n"
                    f"Status:  {response.status_code}\n"
                    f"Body:    {response.text[:600]}"
                )
                logger.error(
                    "Groq API Error %s: %s",
                    response.status_code,
                    response.text[:500],
                )
                raise RuntimeError(
                    f"Groq API returned {response.status_code}: {response.text[:200]}"
                )

            resp_json = response.json()
            content   = resp_json["choices"][0]["message"]["content"]
            print(f"Groq content (raw):  {content[:400]!r}")

            # ── Clean markdown fences the model may add despite instructions ───
            content = content.strip()
            if "```" in content:
                parts = content.split("```")
                inner = parts[1] if len(parts) >= 2 else content
                if inner.lower().startswith("json"):
                    inner = inner[4:]
                content = inner.strip()

            # Skip any preamble before the first '{'
            brace = content.find("{")
            if brace > 0:
                content = content[brace:]

            # ── Fix 8: parse + full sanitization ──────────────────────────────
            parsed = json.loads(content)
            print(f"Groq parsed keys:    {list(parsed.keys())}")
            parsed = self.sanitize_groq_response(parsed)   # convert string nums → int
            result = self._normalize(parsed)
            print(f"Final ats_score:     {result.get('ats_score')}")
            return result

        except json.JSONDecodeError as exc:
            print(f"=== GROQ JSON PARSE ERROR: {exc}")
            print(f"Raw content was:     {content[:600]!r}")
            logger.error("GroqAnalyzer JSON parse error — %s — raw: %s", exc, content[:400])
            return self.get_fallback_response()

        except requests.exceptions.Timeout:
            print("=== GROQ TIMEOUT (30s exceeded) ===")
            logger.error("GroqAnalyzer: timed out after 30s")
            return self._fallback("Analysis timed out after 30 seconds. Please try again.")

        except requests.exceptions.ConnectionError as exc:
            print(f"=== GROQ CONNECTION ERROR: {exc}")
            logger.error("GroqAnalyzer connection error: %s", exc)
            return self._fallback("Cannot reach Groq API. Check your network connection.")

        except RuntimeError:
            # Already logged and printed above — just return fallback
            return self.get_fallback_response()

        except Exception as exc:
            print(f"=== GROQ UNEXPECTED ERROR: {type(exc).__name__}: {exc}")
            logger.error("GroqAnalyzer unexpected error: %s", exc, exc_info=True)
            return self.get_fallback_response()

    # ── Sanitization ──────────────────────────────────────────────────────────

    def sanitize_groq_response(self, data: dict) -> dict:
        """Convert all numeric fields from string to int/float safely."""

        numeric_fields = [
            "ats_score", "confidence_score", "keyword_match_percentage",
            "skill_match_percentage", "readability_score", "completeness_score",
            "interview_readiness_score",
        ]
        section_score_fields = [
            "skills", "education", "experience", "projects", "certifications",
        ]
        list_fields = [
            "present_keywords", "missing_keywords", "present_skills",
            "missing_skills", "strengths", "weaknesses", "ats_risks",
            "top_recommendations",
        ]
        string_fields = ["industry", "recruiter_feedback", "hiring_probability"]

        # Top-level numeric fields — accept "85", 85, 85.0 equally
        for field in numeric_fields:
            if field in data:
                try:
                    data[field] = int(float(str(data[field])))
                except (ValueError, TypeError):
                    data[field] = 0

        # section_scores sub-dict
        if "section_scores" in data and isinstance(data["section_scores"], dict):
            for field in section_score_fields:
                if field in data["section_scores"]:
                    try:
                        data["section_scores"][field] = int(float(str(data["section_scores"][field])))
                    except (ValueError, TypeError):
                        data["section_scores"][field] = 0

        # List fields — a single string becomes a one-element list; anything
        # else that isn't already a list becomes an empty list.
        for field in list_fields:
            if field in data:
                if isinstance(data[field], str):
                    data[field] = [data[field]] if data[field].strip() else []
                elif not isinstance(data[field], list):
                    data[field] = []

        # Boolean field
        if "keyword_stuffing_detected" in data:
            val = data["keyword_stuffing_detected"]
            if isinstance(val, str):
                data["keyword_stuffing_detected"] = val.strip().lower() == "true"
            else:
                data["keyword_stuffing_detected"] = bool(val)

        # String fields — coerce to str if the model returned a non-string
        for field in string_fields:
            if field in data and not isinstance(data[field], str):
                data[field] = str(data[field]) if data[field] is not None else ""

        return data

    def _normalize(self, data: dict) -> dict:
        """Coerce types, fill missing keys, clamp numeric ranges."""
        fallback = self._fallback()

        # Fill any missing key with the fallback value
        for key, default in fallback.items():
            if key not in data:
                data[key] = default

        # Integer scalars, clamped 0-100
        for key in (
            "ats_score", "confidence_score", "keyword_match_percentage",
            "skill_match_percentage", "readability_score", "completeness_score",
            "interview_readiness_score",
        ):
            try:
                data[key] = max(0, min(100, int(float(data[key]))))
            except (TypeError, ValueError):
                data[key] = 0

        # Lists
        for key in (
            "present_keywords", "missing_keywords", "present_skills",
            "missing_skills", "strengths", "weaknesses", "ats_risks",
            "top_recommendations",
        ):
            if not isinstance(data.get(key), list):
                data[key] = []

        # section_scores sub-dict
        if not isinstance(data.get("section_scores"), dict):
            data["section_scores"] = fallback["section_scores"]
        else:
            for sec in ("skills", "education", "experience", "projects", "certifications"):
                try:
                    data["section_scores"][sec] = max(0, min(100, int(float(data["section_scores"].get(sec, 0)))))
                except (TypeError, ValueError):
                    data["section_scores"][sec] = 0

        # Boolean
        data["keyword_stuffing_detected"] = bool(data.get("keyword_stuffing_detected", False))

        # String: industry
        if not isinstance(data.get("industry"), str) or not data["industry"].strip():
            data["industry"] = "Technology"

        # String: recruiter_feedback
        if not isinstance(data.get("recruiter_feedback"), str):
            data["recruiter_feedback"] = str(data.get("recruiter_feedback", ""))

        # String: hiring_probability — normalise to Low/Medium/High
        hp = str(data.get("hiring_probability", "Low")).strip().lower()
        if "high" in hp:
            data["hiring_probability"] = "High"
        elif "medium" in hp or "moderate" in hp or "mid" in hp:
            data["hiring_probability"] = "Medium"
        else:
            data["hiring_probability"] = "Low"

        return data

    # ── Fallback ──────────────────────────────────────────────────────────────

    @staticmethod
    def _fallback(message: str = "Analysis service temporarily unavailable. Please try again.") -> dict:
        """Return a safe all-zeros dict with every required key."""
        return {
            "ats_score":                 0,
            "confidence_score":          0,
            "industry":                  "Unknown",
            "section_scores": {
                "skills":         0,
                "education":      0,
                "experience":     0,
                "projects":       0,
                "certifications": 0,
            },
            "present_keywords":          [],
            "missing_keywords":          [],
            "present_skills":            [],
            "missing_skills":            [],
            "keyword_match_percentage":  0,
            "skill_match_percentage":    0,
            "strengths":                 [],
            "weaknesses":                [],
            "ats_risks":                 [message],
            "recruiter_feedback":        message,
            "top_recommendations":       ["Please retry the analysis."],
            "readability_score":         0,
            "completeness_score":        0,
            "keyword_stuffing_detected": False,
            "interview_readiness_score": 0,
            "hiring_probability":        "Low",
        }
