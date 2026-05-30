# 🎯 ResumeIQ — AI-Powered Resume Analysis & Career Coach

> Know exactly where your resume stands — and what to do about it.

![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=flat-square&logo=python)
![Flask](https://img.shields.io/badge/Flask-3.x-black?style=flat-square&logo=flask)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)
![Status](https://img.shields.io/badge/Status-Active-brightgreen?style=flat-square)

---

## Overview

ResumeIQ is an end-to-end resume intelligence platform that analyses your resume
against a target job description and gives you a detailed, actionable report in
seconds. Unlike traditional ATS checkers that rely on naive keyword matching,
ResumeIQ uses semantic similarity via Sentence Transformers to understand *meaning*,
not just surface-level word overlap — so you get honest, context-aware scoring.
The platform covers the full pre-interview workflow: from diagnosing skill gaps and
ATS risks to generating role-specific technical questions, behavioural questions,
mock tests, and personalised 7/15/30-day study plans. Whether you are a fresh
graduate or a senior engineer targeting FAANG, ResumeIQ gives you the clarity and
confidence to walk into any interview fully prepared.

---

## Features

| Feature | Description |
|---|---|
| ATS Scoring Engine | Multi-factor scoring — semantic match, keywords, structure, readability |
| Semantic Similarity | Sentence Transformers (all-MiniLM-L6-v2) for meaning-aware matching |
| Skill Gap Analysis | Identifies missing skills ranked by job-requirement priority |
| Keyword Analysis & Stuffing Detection | Finds missing keywords and flags suspicious over-stuffing |
| Industry Classification | Auto-detects one of 6 industry verticals from resume content |
| Section-by-Section Scoring | Granular scores for Summary, Skills, Experience, Projects, Education |
| Resume Readability Analysis | Checks sentence length, passive voice, action verb usage, and clarity |
| ATS Risk Detection | Flags tables, columns, headers/footers, graphics, and non-standard fonts |
| Recruiter Simulation Feedback | Simulates a 10-second recruiter scan and highlights weak spots |
| AI Recommendation Engine | Prioritised, specific suggestions with a clear WHY explanation |
| Resume Strength Heatmap | Colour-coded visual showing strongest and weakest resume sections |
| Confidence Score | Overall confidence percentage based on match depth and completeness |
| Interview Prep Engine | Full interview readiness pipeline driven by resume + JD analysis |
| Technical Question Generator | Generates role-specific technical questions per detected skill |
| HR & Behavioral Questions | Curated STAR-format behavioural questions based on your experience |
| Project Viva Deep Dive | Anticipates deep-dive questions about each listed project |
| Mock Tests | Adaptive quizzes at Easy / Medium / Hard difficulty levels |
| Personalised Study Plans | Structured 7-day, 15-day, and 30-day preparation roadmaps |
| Interview Readiness Score | Composite score across technical, behavioural, and project dimensions |
| Coding Questions by Role | DSA, SQL, and System Design questions matched to your target role |
| Downloadable PDF Report | One-click export of the full analysis as a formatted PDF |
| Dark / Light Mode | Fully responsive UI with user-selectable theme |

---

## Architecture

```
[Browser] → [Flask App] → [Routes] → [Services] → [Models/DB]
                                          ↓
                         [ResumeParser → ATSScorer → SkillAnalyzer]
                         [KeywordAnalyzer → RecommendationEngine]
                         [InterviewEngine → ReportGenerator]
```

ResumeIQ follows a clean layered architecture. The Flask application factory in
`app.py` registers route blueprints, each of which delegates business logic
entirely to the `services/` layer — keeping routes thin and testable. The service
layer implements a sequential analysis pipeline: `ResumeParser` extracts
structured data from raw text, `ATSScorer` and `SkillAnalyzer` compute match
scores, `KeywordAnalyzer` handles keyword intelligence, and `RecommendationEngine`
synthesises all signals into prioritised suggestions. The `InterviewEngine` and
`ReportGenerator` utilities consume the scored output to produce interview content
and exportable PDF reports. SQLite (via `models/database.py`) persists analysis
sessions for history and comparison features.

---

## Tech Stack

| Category | Technology | Purpose |
|---|---|---|
| Language | Python 3.11+ | Core application language |
| Web Framework | Flask 3.x | HTTP routing, templating, request handling |
| NLP | spaCy (en_core_web_sm) | Named entity recognition, tokenisation, POS tagging |
| Semantic AI | Sentence Transformers | Semantic similarity scoring (all-MiniLM-L6-v2) |
| ML Utilities | Scikit-learn | TF-IDF vectorisation, cosine similarity |
| Numerics | NumPy, Pandas | Array operations and data wrangling |
| PDF Generation | ReportLab / WeasyPrint | Downloadable PDF report export |
| Database | SQLite | Lightweight persistent storage for sessions |
| ORM | SQLAlchemy | Database abstraction and query building |
| Frontend | Jinja2 + HTML5/CSS3 | Server-side templating |
| Styling | Custom CSS + CSS Variables | Responsive design, dark/light theme |
| JavaScript | Vanilla JS (dashboard.js) | Chart rendering, async form submission |
| File Parsing | PyPDF2, python-docx | Extracting text from PDF and DOCX uploads |
| Testing | PyTest + pytest-cov | Unit tests and coverage reporting |
| Dev Tooling | python-dotenv | Environment variable management |

---

## Project Structure

```
ResumeIQ/
├── app.py                        # Flask app factory and entry point
├── config.py                     # Environment-based configuration classes
├── requirements.txt              # Python dependencies
├── README.md                     # Project documentation (this file)
├── resumeiq.log                  # Application log output
│
├── routes/                       # Flask route blueprints
│   ├── __init__.py
│   ├── main.py                   # Home, upload, and landing routes
│   ├── resume.py                 # Resume upload and parsing endpoints
│   ├── analysis.py               # ATS scoring and analysis endpoints
│   └── interview.py              # Interview prep and mock test endpoints
│
├── services/                     # Core business logic layer
│   ├── __init__.py
│   ├── resume_parser.py          # Extracts structured data from resume text
│   ├── ats_scorer.py             # Multi-factor ATS scoring engine
│   ├── skill_analyzer.py         # Skill gap detection and priority ranking
│   ├── keyword_analyzer.py       # Keyword extraction and stuffing detection
│   ├── recommendation_engine.py  # Synthesises signals into recommendations
│   └── interview_engine.py       # Interview question and study plan generator
│
├── models/                       # Database models and session management
│   ├── __init__.py
│   └── database.py               # SQLAlchemy models and DB initialisation
│
├── utils/                        # Utility helpers
│   ├── __init__.py
│   └── report_generator.py       # PDF report generation logic
│
├── templates/                    # Jinja2 HTML templates
│   ├── base.html                 # Base layout with nav, theme toggle
│   ├── index.html                # Landing / home page
│   ├── upload.html               # Resume + JD upload form
│   ├── dashboard.html            # Main analysis results dashboard
│   └── interview.html            # Interview prep and mock test UI
│
├── static/                       # Static assets
│   ├── css/
│   │   └── main.css              # Global styles and theme variables
│   ├── js/
│   │   └── dashboard.js          # Chart rendering and async interactions
│   └── uploads/                  # Temporary uploaded file storage
│
├── sample_data/                  # Sample files for testing and demos
│   ├── sample_resume.txt         # Example resume (Arjun Sharma)
│   └── sample_jd.txt             # Example job description (TechNova Inc)
│
└── tests/                        # Test suite
    ├── __init__.py
    ├── test_basic.py             # Unit tests for core services
    └── uploads/                  # Test fixture files
```

---

## Prerequisites

- **Python 3.11+** — [Download](https://www.python.org/downloads/)
- **pip** — comes bundled with Python 3.11+
- **(Optional) virtualenv or venv** — strongly recommended to isolate dependencies
- **(Optional) Git** — for cloning the repository

---

## Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/arjunsharma/resumeiq.git
   cd resumeiq
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   # macOS / Linux
   source venv/bin/activate
   # Windows
   venv\Scripts\activate
   ```

3. **Install Python dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Download the spaCy language model**
   ```bash
   python -m spacy download en_core_web_sm
   ```

5. **Start the development server**
   ```bash
   python app.py
   ```

6. **Open the app in your browser**
   ```
   http://localhost:5000
   ```

---

## Quick Start

Once the server is running, the full analysis flow takes three steps:

```
Step 1 — Upload
   Navigate to http://localhost:5000/upload
   Paste or upload your resume (TXT, PDF, or DOCX)
   Paste the target job description

Step 2 — Analyse
   Click "Analyse Resume"
   ResumeIQ parses both inputs, runs the ATS scoring pipeline,
   and generates all recommendations in under 5 seconds.

Step 3 — Review Results
   The dashboard displays your ATS score, skill gaps, keyword
   analysis, recruiter feedback, and interview prep content.
   Click "Download PDF Report" to export everything.
```

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Landing / home page |
| GET | `/upload` | Resume + JD upload form |
| POST | `/resume/parse` | Parse and extract resume structure from uploaded file |
| POST | `/analysis/score` | Run full ATS scoring pipeline against a JD |
| GET | `/analysis/results/<session_id>` | Retrieve stored analysis results by session |
| GET | `/analysis/skills/<session_id>` | Get skill gap report for a session |
| GET | `/analysis/keywords/<session_id>` | Get keyword analysis and stuffing flags |
| GET | `/analysis/recommendations/<session_id>` | Get prioritised recommendations |
| GET | `/analysis/report/<session_id>` | Download PDF report for a session |
| GET | `/interview/questions/<session_id>` | Get full interview question set |
| POST | `/interview/mock-test` | Submit mock test answers and get score |
| GET | `/interview/study-plan/<session_id>` | Get personalised 7/15/30-day study plan |
| GET | `/interview/readiness/<session_id>` | Get interview readiness score breakdown |
| GET | `/analysis/history` | List all past analysis sessions |
| DELETE | `/analysis/session/<session_id>` | Delete a stored session |

---

## Configuration

ResumeIQ is configured via environment variables. Copy `.env.example` to `.env`
and override values as needed.

| Variable | Default | Description |
|---|---|---|
| `FLASK_ENV` | `development` | Flask environment (`development` / `production`) |
| `FLASK_DEBUG` | `True` | Enable Flask debug mode and auto-reloader |
| `SECRET_KEY` | `dev-secret-key` | Flask session secret — **change in production** |
| `DATABASE_URL` | `sqlite:///resumeiq.db` | SQLAlchemy database URI |
| `UPLOAD_FOLDER` | `static/uploads` | Directory for temporary file uploads |
| `MAX_CONTENT_LENGTH` | `16777216` | Max upload size in bytes (default: 16 MB) |
| `SENTENCE_MODEL` | `all-MiniLM-L6-v2` | Sentence Transformers model name |
| `SPACY_MODEL` | `en_core_web_sm` | spaCy language model to load |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `REPORT_OUTPUT_DIR` | `reports/` | Directory for generated PDF reports |

---

## Screenshots

| Home / Upload | Dashboard | ATS Analysis |
|---|---|---|
| *Coming soon* | *Coming soon* | *Coming soon* |

---

## Testing

```bash
# Run all tests with verbose output
python -m pytest tests/ -v

# Run tests with coverage reporting
pip install pytest-cov
python -m pytest tests/ --cov=. --cov-report=html

# Open the HTML coverage report
open htmlcov/index.html       # macOS
xdg-open htmlcov/index.html   # Linux
```

---

## Future Scope

- **Claude / GPT integration** — connect to a large language model for richer,
  more nuanced resume suggestions and rewrite assistance.
- **LinkedIn profile import** — analyse directly from a LinkedIn URL without
  manual copy-paste.
- **ATS simulation against 10+ real ATS systems** — model-specific scoring for
  Greenhouse, Workday, Lever, Taleo, iCIMS, and more.
- **AI-assisted resume builder** — guided resume construction with real-time
  scoring feedback as you write.
- **Peer comparison and anonymised benchmarking** — see how your resume stacks up
  against anonymised peers applying for the same role type.
- **Chrome extension for one-click JD analysis** — highlight any job posting on
  LinkedIn or Indeed and trigger an instant ResumeIQ analysis.
- **Multi-language resume support** — extend parsing and scoring to resumes in
  Spanish, French, German, Hindi, and Mandarin.
- **Team / recruiter dashboard for bulk analysis** — allow recruiting teams to
  batch-score hundreds of applicant resumes against a single JD with ranked output.

---

## Contributing

Contributions are welcome. To get started:

1. **Fork** the repository and create a feature branch:
   `git checkout -b feature/your-feature-name`
2. **Make your changes** — follow the existing code style; add tests for new
   functionality; ensure `python -m pytest tests/ -v` passes cleanly.
3. **Open a Pull Request** against the `main` branch with a clear description of
   what you changed and why.

Please open an issue first for substantial changes so we can discuss the approach
before you invest time in implementation.

---

## License

This project is licensed under the **MIT License**.

```
MIT License

Copyright (c) 2024 Arjun Sharma

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
