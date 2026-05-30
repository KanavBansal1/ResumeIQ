"""
Resume blueprint for ResumeIQ.

Handles all resume lifecycle operations:
  - Upload a PDF and persist its metadata to the database
  - Parse an uploaded PDF to extract structured sections
  - Retrieve a single resume or a paginated list of resumes
  - Delete a resume record and its file from disk
"""

import io
import logging
import os
import uuid
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from models.database import db, Resume
from services.resume_parser import ResumeParser

logger = logging.getLogger(__name__)

resume_bp = Blueprint("resume", __name__, url_prefix="/api/resume")


# ── Error helper ──────────────────────────────────────────────────────────────

def _err(msg, code):
    return jsonify({"error": msg}), code


# ── Routes ────────────────────────────────────────────────────────────────────

@resume_bp.route("/upload", methods=["POST"])
def upload():
    """Upload a PDF resume, save it to disk, and create a database record."""

    # 1. File presence
    if "file" not in request.files:
        return _err("No file provided", 400)

    file = request.files["file"]

    # 2. Non-empty filename
    if file.filename == "" or file.filename is None:
        return _err("No file selected", 400)

    # 3. Extension must be pdf
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext != "pdf":
        return _err("Only PDF files are accepted", 422)

    # 4. File-size check
    file.seek(0, 2)          # seek to end
    size = file.tell()       # size in bytes
    file.seek(0)             # reset to beginning

    max_size = current_app.config.get("MAX_CONTENT_LENGTH", 10 * 1024 * 1024)
    if size > max_size:
        return _err(
            f"File too large. Maximum allowed size is {max_size // (1024 * 1024)} MB.",
            413,
        )

    # 5. Build a collision-safe stored name
    safe_original = secure_filename(file.filename)
    stored_name   = f"{uuid.uuid4().hex}_{safe_original}"

    # 6. Ensure upload directory exists
    upload_folder = Path(current_app.config["UPLOAD_FOLDER"])
    upload_folder.mkdir(parents=True, exist_ok=True)

    file_path = upload_folder / stored_name

    # 7. Save file to disk
    file.save(str(file_path))

    # 8 & 9. Create DB record and commit
    resume = Resume(
        original_name=file.filename,
        stored_name=stored_name,
        file_path=str(file_path),
        file_size_kb=round(size / 1024, 2),
        upload_ip=request.remote_addr,
    )
    db.session.add(resume)
    db.session.commit()

    # 10. Return 201 with the new record's metadata
    return jsonify({
        "resume_id": resume.id,
        "filename":  resume.original_name,
        "size_kb":   resume.file_size_kb,
        "message":   "Resume uploaded successfully",
    }), 201


@resume_bp.route("/<resume_id>/parse", methods=["POST"])
def parse(resume_id):
    """Parse a previously uploaded resume PDF and persist the extracted data."""

    # 1. Lookup resume
    resume = Resume.query.get(resume_id)
    if resume is None:
        return _err("Resume not found", 404)

    # 2. Confirm file exists on disk
    if not Path(resume.file_path).exists():
        return _err("Resume file not found on disk", 404)

    try:
        # 3. Instantiate parser
        spacy_model = current_app.config.get("SPACY_MODEL", "en_core_web_sm")
        parser = ResumeParser(spacy_model=spacy_model)

        # 4. Run parsing pipeline
        parsed = parser.parse(resume.file_path)

        # ── Requirement 1: print extracted text immediately after parsing ──────
        extracted_text = parsed.get("text", "")
        print("=== PARSE ROUTE DEBUG ===")
        print(f"File path:       {resume.file_path}")
        print(f"Extracted chars: {len(extracted_text)}")
        print(f"Extracted words: {len(extracted_text.split())}")
        print(f"EXTRACTED TEXT:  {extracted_text[:500]!r}")

        if not extracted_text or len(extracted_text.split()) < 10:
            logger.error(
                "PDF text extraction failed for resume_id=%s — only %d chars extracted. "
                "Ensure pdfplumber and PyPDF2 are installed: pip install pdfplumber PyPDF2",
                resume_id, len(extracted_text),
            )
            print(f"=== PARSE ERROR: extracted text is too short ({len(extracted_text)} chars) ===")
            return _err(
                "Could not extract text from the PDF. "
                "The file may be image-based (scanned) or password-protected. "
                "Please use a text-based PDF and try again.",
                422,
            )

        # 5. Write results back to the Resume record — always as plain strings ─
        resume.raw_text         = str(extracted_text)   # guarantee plain str, not bytes/dict
        resume.word_count       = int(parsed.get("word_count", 0))
        resume.page_count       = int(parsed.get("page_count", 0))
        resume.has_contact_info = bool(parsed.get("has_contact_info", False))

        sections = parsed.get("sections") or {}
        resume.skills         = sections.get("skills",         []) or []
        resume.education      = sections.get("education",      []) or []
        resume.experience     = sections.get("experience",     []) or []
        resume.projects       = sections.get("projects",       []) or []
        resume.certifications = sections.get("certifications", []) or []
        resume.contact        = sections.get("contact",        {}) or {}

        print(f"Storing to DB:   raw_text={len(resume.raw_text)} chars, "
              f"type={type(resume.raw_text).__name__}")

        # 6. Commit
        db.session.commit()

        # Verify what was actually stored
        db.session.refresh(resume)
        print(f"DB verify:       raw_text length after commit = {len(resume.raw_text or '')}")

    except FileNotFoundError as exc:
        logger.error("Parse failed – file missing: %s", exc)
        return _err("Resume file not found on disk", 404)
    except Exception as exc:
        logger.exception("Unexpected error while parsing resume %s: %s", resume_id, exc)
        return _err(f"Failed to parse resume: {exc}", 500)

    # 7. Return parsed data
    return jsonify({
        "resume_id": resume.id,
        "word_count": resume.word_count,
        "page_count": resume.page_count,
        "text_length": len(resume.raw_text or ""),
        "parsed":    resume.to_dict(),
        "message":   "Resume parsed successfully",
    }), 200


@resume_bp.route("/<resume_id>", methods=["GET"])
def get_resume(resume_id):
    """Return a single resume as JSON."""
    resume = Resume.query.get(resume_id)
    if resume is None:
        return _err("Resume not found", 404)
    return jsonify(resume.to_dict()), 200


@resume_bp.route("/", methods=["GET"])
def list_resumes():
    """Return a paginated list of resumes."""
    page     = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 10, type=int), 50)

    pagination = (
        Resume.query
        .order_by(Resume.created_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )

    return jsonify({
        "resumes":      [r.to_dict() for r in pagination.items],
        "total":        pagination.total,
        "pages":        pagination.pages,
        "current_page": page,
    }), 200


@resume_bp.route("/<resume_id>", methods=["DELETE"])
def delete_resume(resume_id):
    """Delete a resume record and its file from disk."""

    # 1. Lookup resume
    resume = Resume.query.get(resume_id)
    if resume is None:
        return _err("Resume not found", 404)

    # 2. Remove file from disk (missing_ok=True so we never hard-fail here)
    try:
        Path(resume.file_path).unlink(missing_ok=True)
    except Exception as exc:
        logger.warning("Could not delete file %s: %s", resume.file_path, exc)

    # 3. Delete DB record and commit
    db.session.delete(resume)
    db.session.commit()

    return jsonify({"message": "Resume deleted"}), 200
