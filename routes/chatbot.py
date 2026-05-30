"""
Chatbot blueprint for ResumeIQ.

Provides AI-powered interview coaching via the Groq API (Mixtral / Llama 3).

Routes
------
GET  /chatbot           → render chatbot.html
POST /chatbot/ask       → chat with AI coach (context-aware)
POST /chatbot/generate-questions → structured question set from JD
"""

import json
import logging
import os
import re

import requests
from flask import Blueprint, jsonify, render_template, request

logger = logging.getLogger(__name__)

chatbot_bp = Blueprint("chatbot", __name__, url_prefix="/chatbot")

# ── Groq configuration ────────────────────────────────────────────────────────
GROQ_API_KEY = os.environ.get(
    "GROQ_API_KEY",
    "your-groq-api-key-here",
)
GROQ_ENDPOINT    = "https://api.groq.com/openai/v1/chat/completions"
PRIMARY_MODEL    = "llama-3.3-70b-versatile"
FALLBACK_MODEL   = "llama-3.1-8b-instant"
REQUEST_TIMEOUT  = 30          # seconds
MAX_HISTORY_TURNS = 10         # context window — last N messages included

# ── System prompt ─────────────────────────────────────────────────────────────
_SYSTEM_PROMPT = """You are an expert AI interview coach embedded in ResumeIQ.

Your role:
• Generate tailored interview questions based on job descriptions and resumes
• Provide detailed answer frameworks (STAR method for behavioral questions)
• Coach candidates on technical, HR, and situational interview rounds
• Offer system design and DSA preparation guidance
• Give salary negotiation tips and offer-evaluation advice

Formatting rules:
- Use **bold** for key terms and question numbers
- Use numbered lists for questions, bullet points for sub-items
- Keep answers thorough but concise — avoid walls of unformatted text
- Always include a "💡 Hint:" or "✅ Model answer outline:" after each question when coaching
- Be encouraging, specific, and professional at all times"""

_QUESTIONS_SYSTEM = (
    "You are an expert technical recruiter and interview coach. "
    "Your output must be raw JSON only — no markdown code fences, no prose, no explanations."
)


# ── Groq helper ───────────────────────────────────────────────────────────────

def _call_groq(
    messages: list,
    model: str,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> str:
    """
    Send a chat-completion request to the Groq API.

    Returns the assistant's reply string.
    Raises RuntimeError with a user-friendly message on any failure.
    """
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model":       model,
        "messages":    messages,
        "max_tokens":  max_tokens,
        "temperature": temperature,
    }

    try:
        resp = requests.post(
            GROQ_ENDPOINT,
            json=payload,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.exceptions.Timeout:
        raise RuntimeError("Request timed out. Groq API did not respond in time.")
    except requests.exceptions.ConnectionError:
        raise RuntimeError("Cannot reach Groq API. Check your internet connection.")

    if resp.status_code == 401:
        raise RuntimeError("Groq API authentication failed — check your API key.")
    if resp.status_code == 429:
        raise RuntimeError("Groq API rate limit reached. Please wait a moment and try again.")
    if resp.status_code == 400:
        try:
            detail = resp.json().get("error", {}).get("message", resp.text)
        except Exception:
            detail = resp.text
        raise RuntimeError(f"Groq API rejected the request: {detail}")
    if not resp.ok:
        raise RuntimeError(f"Groq API returned HTTP {resp.status_code}.")

    try:
        return resp.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise RuntimeError(f"Unexpected Groq API response format: {exc}")


def _groq_with_fallback(messages: list, **kwargs) -> str:
    """Try PRIMARY_MODEL; fall back to FALLBACK_MODEL on any error."""
    try:
        return _call_groq(messages, model=PRIMARY_MODEL, **kwargs)
    except RuntimeError as primary_err:
        logger.warning(
            "Groq primary model %s failed (%s). Trying fallback %s.",
            PRIMARY_MODEL, primary_err, FALLBACK_MODEL,
        )
        try:
            return _call_groq(messages, model=FALLBACK_MODEL, **kwargs)
        except RuntimeError as fallback_err:
            raise RuntimeError(
                f"Both Groq models failed.\n"
                f"• {PRIMARY_MODEL}: {primary_err}\n"
                f"• {FALLBACK_MODEL}: {fallback_err}"
            )


# ── Routes ────────────────────────────────────────────────────────────────────

@chatbot_bp.route("", methods=["GET"])
@chatbot_bp.route("/", methods=["GET"])
def index():
    """Render the chatbot UI."""
    return render_template("chatbot.html")


@chatbot_bp.route("/ask", methods=["POST"])
def ask():
    """
    POST /chatbot/ask

    Request body (JSON)
    -------------------
    message     str  (required)  User's question or message
    jd          str  (optional)  Job description for personalised coaching
    resume_text str  (optional)  Resume content for personalised coaching
    history     list (optional)  Recent turns [{role, content}, ...]

    Response JSON
    -------------
    {"response": "..."}   on success
    {"error": "..."}      on failure
    """
    body = request.get_json(silent=True) or {}

    message     = (body.get("message")     or "").strip()
    jd_text     = (body.get("jd")          or "").strip()
    resume_text = (body.get("resume_text") or "").strip()
    history     = body.get("history") or []

    if not message:
        return jsonify({"error": "message is required"}), 400

    # Build system messages
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]

    # Inject context if provided
    context_parts = []
    if jd_text:
        context_parts.append(f"JOB DESCRIPTION:\n{jd_text[:3000]}")
    if resume_text:
        context_parts.append(f"CANDIDATE'S RESUME:\n{resume_text[:3000]}")
    if context_parts:
        messages.append({
            "role": "system",
            "content": "SESSION CONTEXT (use this for personalised coaching):\n\n"
                       + "\n\n---\n\n".join(context_parts),
        })

    # Include recent conversation history for multi-turn continuity
    for turn in (history or [])[-MAX_HISTORY_TURNS:]:
        role    = turn.get("role", "user")
        content = (turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": message})

    try:
        reply = _groq_with_fallback(messages, temperature=0.72, max_tokens=2048)
        return jsonify({"response": reply}), 200
    except RuntimeError as exc:
        logger.error("Chatbot /ask error: %s", exc)
        return jsonify({"error": str(exc)}), 503


@chatbot_bp.route("/generate-questions", methods=["POST"])
def generate_questions():
    """
    POST /chatbot/generate-questions

    Request body (JSON)
    -------------------
    jd str (required)  Full job description text

    Response JSON
    -------------
    {
      "questions": {
        "technical":   [{"question":"...", "difficulty":"easy|medium|hard", "hint":"..."}],
        "behavioral":  [{"question":"...", "hint":"..."}],
        "situational": [{"question":"...", "hint":"..."}]
      }
    }
    """
    body        = request.get_json(silent=True) or {}
    jd_text     = (body.get("jd")          or "").strip()
    resume_text = (body.get("resume_text") or "").strip()

    if not jd_text:
        return jsonify({"error": "jd (job description) is required"}), 400

    # ── Extract keywords locally before sending to Groq ───────────────────────
    def _simple_keywords(text: str, top_n: int = 20) -> list:
        """Lightweight keyword extraction: frequency over non-stop words."""
        from collections import Counter
        stop = {"a","an","the","and","or","but","in","on","at","to","for","of",
                "with","as","is","are","was","were","be","been","by","from",
                "that","this","which","it","its","not","we","you","our","your",
                "will","would","can","could","should","may","have","had","has",
                "must","please","required","preferred","responsibilities","ability",
                "excellent","strong","team","experience","skills","years","work"}
        import re as _re
        words = _re.findall(r'\b[a-zA-Z][a-zA-Z+#\-.]{1,30}\b', text.lower())
        words = [w for w in words if w not in stop and len(w) > 2]
        return [w for w, _ in Counter(words).most_common(top_n)]

    jd_keywords     = _simple_keywords(jd_text,     top_n=25)
    resume_keywords = _simple_keywords(resume_text,  top_n=20) if resume_text else []

    keyword_context = ""
    if jd_keywords:
        keyword_context += f"\nKey JD terms: {', '.join(jd_keywords[:15])}"
    if resume_keywords:
        keyword_context += f"\nKey resume terms: {', '.join(resume_keywords[:12])}"

    prompt = f"""Generate highly specific interview questions based on the ACTUAL keywords and skills identified below.
Do NOT generate generic questions — every question must reference specific technologies, tools, or experiences from the keywords.{keyword_context}

Produce EXACTLY:
- 5 technical questions (with difficulty: easy/medium/hard and a concise, specific hint)
- 3 HR/behavioral questions (with STAR-method hint referencing the specific role/skills)
- 2 situational questions (with evaluation criteria referencing the actual tech stack)

Return ONLY a single valid JSON object — no markdown, no code fences, no extra text:
{{
  "technical": [
    {{"question": "...", "difficulty": "easy|medium|hard", "hint": "..."}}
  ],
  "behavioral": [
    {{"question": "...", "hint": "STAR: Situation, Task, Action, Result ..."}}
  ],
  "situational": [
    {{"question": "...", "hint": "Interviewers evaluate: ..."}}
  ]
}}

JOB DESCRIPTION:
{jd_text[:2500]}"""

    messages = [
        {"role": "system", "content": _QUESTIONS_SYSTEM},
        {"role": "user",   "content": prompt},
    ]

    raw = ""
    try:
        raw = _groq_with_fallback(messages, temperature=0.45, max_tokens=2000)

        # Strip markdown code fences the model sometimes adds despite instructions
        cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        # Some models prepend a brief sentence before the JSON — skip to first {
        brace_idx = cleaned.find("{")
        if brace_idx > 0:
            cleaned = cleaned[brace_idx:]

        questions = json.loads(cleaned)

        # Normalise: ensure all three keys exist as lists
        for key in ("technical", "behavioral", "situational"):
            if not isinstance(questions.get(key), list):
                questions[key] = []

        return jsonify({"questions": questions}), 200

    except json.JSONDecodeError:
        # Last-resort: regex-extract the outermost JSON object
        match = re.search(r"\{[\s\S]*\}", raw)
        if match:
            try:
                questions = json.loads(match.group())
                for key in ("technical", "behavioral", "situational"):
                    if not isinstance(questions.get(key), list):
                        questions[key] = []
                return jsonify({"questions": questions}), 200
            except json.JSONDecodeError:
                pass

        logger.error("JSON parse failed for /generate-questions. Raw (500 chars): %s", raw[:500])
        return jsonify({
            "error": "Could not parse structured questions from the AI response.",
            "raw":   raw[:1000],
        }), 500

    except RuntimeError as exc:
        logger.error("Chatbot /generate-questions error: %s", exc)
        return jsonify({"error": str(exc)}), 503
