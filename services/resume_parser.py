"""
Resume parser service for ResumeIQ.

Extraction pipeline:
  PDF → text (pdfplumber → PyPDF2 fallback)
      → section segmentation (regex header detection)
      → per-section entity extraction (spaCy NER + regex)
      → structured dict

Public API:
    parser = ResumeParser()
    data   = parser.parse("path/to/resume.pdf")
"""

import re
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Skills database
# ─────────────────────────────────────────────────────────────────────────────

_SKILLS_RAW: list[str] = [
    # ── Languages ─────────────────────────────────────────────────────────────
    "Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go",
    "Golang", "Rust", "Swift", "Kotlin", "Ruby", "PHP", "Scala", "R", "MATLAB",
    "Perl", "Bash", "Shell", "PowerShell", "Dart", "Julia", "Haskell", "Elixir",
    "Erlang", "Clojure", "F#", "COBOL", "Fortran", "Assembly", "Groovy", "Lua",
    "Objective-C", "Visual Basic", "VBA", "SQL", "PL/SQL", "T-SQL",

    # ── Web Frameworks & Libraries ────────────────────────────────────────────
    "React", "React.js", "ReactJS", "Angular", "AngularJS", "Vue", "Vue.js",
    "VueJS", "Next.js", "NextJS", "Nuxt.js", "NuxtJS", "Svelte", "SvelteKit",
    "Gatsby", "Remix", "Express", "Express.js", "Node.js", "NodeJS",
    "Django", "Flask", "FastAPI", "Spring", "Spring Boot", "Spring MVC",
    "Laravel", "CodeIgniter", "Ruby on Rails", "Rails", "Sinatra",
    "ASP.NET", "ASP.NET Core", "Blazor", "Nest.js", "NestJS",
    "Strapi", "Hapi.js", "Koa.js", "Fastify", "Tornado", "Bottle",
    "Pyramid", "Quart", "Starlette", "Litestar",

    # ── Mobile ────────────────────────────────────────────────────────────────
    "React Native", "Flutter", "Android", "iOS", "Xamarin", "Ionic",
    "Cordova", "PhoneGap", "Expo",

    # ── Databases ─────────────────────────────────────────────────────────────
    "MySQL", "PostgreSQL", "MongoDB", "Redis", "SQLite", "Oracle Database",
    "SQL Server", "Microsoft SQL Server", "Cassandra", "DynamoDB",
    "Elasticsearch", "CouchDB", "Neo4j", "InfluxDB", "MariaDB", "Firebase",
    "Firestore", "Supabase", "BigQuery", "Redshift", "Snowflake",
    "Databricks", "PlanetScale", "CockroachDB", "TimescaleDB",

    # ── Cloud Platforms ────────────────────────────────────────────────────────
    "AWS", "Amazon Web Services", "Azure", "Microsoft Azure",
    "Google Cloud", "GCP", "Google Cloud Platform",
    "Heroku", "DigitalOcean", "Vercel", "Netlify", "Cloudflare", "IBM Cloud",
    "Alibaba Cloud", "Oracle Cloud",

    # ── AWS Services ──────────────────────────────────────────────────────────
    "Amazon S3", "Amazon EC2", "AWS Lambda", "Amazon ECS", "Amazon EKS",
    "Amazon RDS", "CloudFront", "API Gateway", "Amazon SQS", "Amazon SNS",
    "CloudWatch", "AWS IAM", "Amazon VPC", "Route 53", "Elastic Beanstalk",
    "AWS Glue", "AWS Step Functions", "Amazon Kinesis",

    # ── DevOps & Infrastructure ───────────────────────────────────────────────
    "Docker", "Kubernetes", "K8s", "Jenkins", "GitLab CI", "GitHub Actions",
    "Travis CI", "CircleCI", "Bamboo", "Terraform", "Ansible", "Chef",
    "Puppet", "Nginx", "Apache HTTP Server", "HAProxy", "Vagrant", "Helm",
    "Istio", "Prometheus", "Grafana", "Datadog", "New Relic", "Splunk",
    "ELK Stack", "Logstash", "Kibana", "Fluentd", "ArgoCD", "FluxCD",
    "Packer", "Pulumi", "Consul", "Vault",

    # ── Data Science / ML / AI ────────────────────────────────────────────────
    "TensorFlow", "PyTorch", "Keras", "Scikit-learn", "Scikit-Learn", "sklearn",
    "Pandas", "NumPy", "Matplotlib", "Seaborn", "Plotly", "Bokeh", "Altair",
    "Jupyter", "Jupyter Notebook", "JupyterLab", "OpenCV", "NLTK", "spaCy",
    "Hugging Face", "Transformers", "XGBoost", "LightGBM", "CatBoost",
    "Apache Spark", "PySpark", "Hadoop", "Hive", "Kafka", "Apache Flink",
    "Airflow", "Apache Airflow", "MLflow", "Kubeflow", "DVC", "Weights & Biases",
    "LangChain", "LlamaIndex", "OpenAI", "GPT", "BERT", "Llama",
    "Sentence Transformers", "Word2Vec", "FastText",
    "Machine Learning", "Deep Learning", "Natural Language Processing", "NLP",
    "Computer Vision", "Data Science", "Data Analysis", "Data Engineering",
    "Feature Engineering", "Neural Networks", "Reinforcement Learning",
    "Transfer Learning", "Time Series Analysis", "A/B Testing",
    "Statistical Analysis", "Statistical Modeling", "Predictive Modeling",
    "Recommendation Systems", "Anomaly Detection",

    # ── Testing ───────────────────────────────────────────────────────────────
    "Jest", "Mocha", "Chai", "Cypress", "Playwright", "Selenium",
    "Puppeteer", "PyTest", "pytest", "unittest", "JUnit", "TestNG",
    "RSpec", "Jasmine", "Karma", "Enzyme", "React Testing Library",
    "Postman", "Insomnia", "SoapUI",

    # ── Version Control & Collaboration ──────────────────────────────────────
    "Git", "GitHub", "GitLab", "Bitbucket", "SVN", "Mercurial",
    "Jira", "Confluence", "Notion", "Asana", "Trello", "Linear",

    # ── APIs & Protocols ──────────────────────────────────────────────────────
    "REST", "RESTful API", "GraphQL", "gRPC", "WebSocket", "WebSockets",
    "OAuth", "OAuth2", "JWT", "OpenAPI", "Swagger", "SOAP", "XML-RPC",
    "Protocol Buffers", "Protobuf", "MQTT", "AMQP", "WebRTC",

    # ── Security ──────────────────────────────────────────────────────────────
    "Cybersecurity", "Penetration Testing", "OWASP", "SSL/TLS", "HTTPS",
    "Cryptography", "PKI", "SIEM", "SOC", "Firewall", "IDS", "IPS",
    "Vulnerability Assessment", "Security Auditing", "GDPR", "SOC 2",
    "ISO 27001", "Zero Trust", "Kali Linux", "Burp Suite", "Metasploit",

    # ── Frontend Tooling ──────────────────────────────────────────────────────
    "HTML", "HTML5", "CSS", "CSS3", "Sass", "SCSS", "Less",
    "Tailwind CSS", "Bootstrap", "Material UI", "MUI", "Ant Design",
    "Chakra UI", "Styled Components", "Emotion", "Storybook",
    "Webpack", "Vite", "Parcel", "Rollup", "Babel", "ESLint", "Prettier",
    "Redux", "Zustand", "MobX", "Recoil", "React Query", "SWR",
    "Three.js", "D3.js", "Chart.js",

    # ── Design ────────────────────────────────────────────────────────────────
    "Figma", "Sketch", "Adobe XD", "InVision", "Zeplin", "Photoshop",
    "Illustrator", "After Effects", "Framer",

    # ── Operating Systems & Environments ─────────────────────────────────────
    "Linux", "Ubuntu", "CentOS", "Debian", "Fedora", "RHEL",
    "Red Hat Enterprise Linux", "Unix", "macOS", "Windows Server",
    "Alpine Linux",

    # ── Methodologies & Practices ────────────────────────────────────────────
    "Agile", "Scrum", "Kanban", "SAFe", "Lean", "XP",
    "CI/CD", "DevOps", "GitOps", "TDD", "BDD", "DDD",
    "Microservices", "Serverless", "SOA", "Event-Driven Architecture",
    "System Design", "Object-Oriented Programming", "OOP",
    "Functional Programming", "Design Patterns", "SOLID",
    "Clean Architecture", "Domain-Driven Design",

    # ── Soft skills (selective) ───────────────────────────────────────────────
    "Leadership", "Team Management", "Project Management", "Mentoring",
    "Technical Writing", "Problem Solving", "Communication",
]

# Canonical lookup: lowercase → original casing
_SKILL_CANONICAL: dict[str, str] = {s.lower(): s for s in _SKILLS_RAW}

# Sort longest-first so "React Native" matches before "React"
_SKILLS_SORTED: list[str] = sorted(_SKILLS_RAW, key=len, reverse=True)


# ─────────────────────────────────────────────────────────────────────────────
# Section header patterns
# ─────────────────────────────────────────────────────────────────────────────

_SECTION_PATTERNS: dict[str, re.Pattern] = {
    "summary": re.compile(
        r"^(summary|professional\s+summary|career\s+(objective|summary)|"
        r"objective|profile|about\s+me|personal\s+statement|"
        r"executive\s+summary|overview)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "skills": re.compile(
        r"^(technical\s+skills?|skills?|core\s+competenc(y|ies)|"
        r"technologies|expertise|key\s+skills?|proficienc(y|ies)|"
        r"tools?\s*(&|and)?\s*technologies?|programming\s+skills?|"
        r"technical\s+expertise|skill\s+set|competencies)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "education": re.compile(
        r"^(education(al)?(\s+background|\s+qualification|\s+history)?|"
        r"academic(s|\s+background|\s+qualifications?)?|"
        r"qualifications?|degrees?|schooling|academic\s+credentials?)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "experience": re.compile(
        r"^(work\s+experience|professional\s+experience|"
        r"employment(\s+history)?|experience|work\s+history|"
        r"career\s+history|positions?\s+held|professional\s+background|"
        r"relevant\s+experience|industry\s+experience)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "projects": re.compile(
        r"^(projects?|personal\s+projects?|academic\s+projects?|"
        r"key\s+projects?|notable\s+projects?|portfolio|"
        r"open[\s\-]source(\s+projects?)?|side\s+projects?|"
        r"selected\s+projects?)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "certifications": re.compile(
        r"^(certifications?|certificates?|licenses?\s*(&|and)?\s*certifications?|"
        r"professional\s+certifications?|accreditations?|credentials?|"
        r"achievements?\s*(&|and)?\s*certifications?|"
        r"licenses?\s+&\s+certifications?)\s*:?\s*$",
        re.IGNORECASE,
    ),
    "awards": re.compile(
        r"^(awards?(\s*(&|and)?\s*honors?)?|honors?|achievements?|"
        r"accomplishments?|recognition|prizes?)\s*:?\s*$",
        re.IGNORECASE,
    ),
}


# ─────────────────────────────────────────────────────────────────────────────
# Regex patterns
# ─────────────────────────────────────────────────────────────────────────────

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

_PHONE_RE = re.compile(
    r"(?<!\d)"
    r"(\+?1[\s.\-]?)?"
    r"(\(?\d{3}\)?[\s.\-]?)?"
    r"\d{3}[\s.\-]?\d{4}"
    r"(?!\d)"
)

_LINKEDIN_RE = re.compile(r"linkedin\.com/in/[\w\-]+", re.IGNORECASE)
_GITHUB_RE   = re.compile(r"github\.com/[\w\-]+",    re.IGNORECASE)
_URL_RE      = re.compile(r"https?://[^\s]+|www\.[^\s]+", re.IGNORECASE)

_GPA_RE = re.compile(
    r"\b(?:gpa|cgpa)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:/\s*(\d+(?:\.\d+)?))?\b",
    re.IGNORECASE,
)

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")

_DEGREE_RE = re.compile(
    r"\b("
    r"bachelor(?:'s)?\s+of\s+\w+(\s+\w+)*|"
    r"master(?:'s)?\s+of\s+\w+(\s+\w+)*|"
    r"doctor\s+of\s+philosophy|"
    r"b\.?\s*s(?:c)?\.?|b\.?\s*a\.?|b\.?\s*e\.?|b\.?\s*tech\.?|"
    r"m\.?\s*s(?:c)?\.?|m\.?\s*a\.?|m\.?\s*e\.?|m\.?\s*tech\.?|"
    r"m\.?\s*b\.?\s*a\.?|"
    r"ph\.?\s*d\.?|"
    r"associate(?:'s)?(?:\s+of\s+\w+)?|"
    r"high\s+school\s+diploma|"
    r"diploma|"
    r"bachelor(?:'s)?|master(?:'s)?|doctorate|baccalaureate"
    r")\b",
    re.IGNORECASE,
)

# Month abbreviations used in date ranges
_MONTH_PATTERN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?)"
)
_DATE_SINGLE = rf"(?:{_MONTH_PATTERN}\.?\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
_DATE_RANGE_RE = re.compile(
    rf"({_DATE_SINGLE})\s*[-–—to]+\s*({_DATE_SINGLE}|present|current|now)",
    re.IGNORECASE,
)

# Lines that look like bullet points
_BULLET_RE = re.compile(r"^[\s]*[•\-\*•●◦▪►▪■□◆→]+\s*")


# ─────────────────────────────────────────────────────────────────────────────
# ResumeParser
# ─────────────────────────────────────────────────────────────────────────────

class ResumeParser:
    """
    Converts a PDF resume into a structured Python dict.

    All extraction methods are private; callers only use `.parse()`.
    """

    def __init__(self, spacy_model: str = "en_core_web_sm") -> None:
        self._spacy_model = spacy_model
        self._nlp = None
        self._init_spacy()

    def _init_spacy(self) -> None:
        try:
            import spacy  # noqa: PLC0415
            self._nlp = spacy.load(self._spacy_model)
            logger.info("spaCy model '%s' loaded.", self._spacy_model)
        except Exception as exc:
            logger.warning(
                "spaCy unavailable (%s). Falling back to regex-only extraction.", exc
            )

    # ── Public ────────────────────────────────────────────────────────────────

    def parse(self, file_path) -> dict:
        """
        Parse a PDF resume and return a structured dict:

        {
          "text":             str,
          "word_count":       int,
          "page_count":       int,
          "has_contact_info": bool,
          "sections": {
            "contact":        dict,
            "summary":        str,
            "skills":         list[str],
            "education":      list[dict],
            "experience":     list[dict],
            "projects":       list[dict],
            "certifications": list[str],
          }
        }
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Resume file not found: {path}")

        # Check 3: print extracted raw_text immediately after PDF parsing
        # to confirm it reflects the actual uploaded file and is not stale.
        raw_text, page_count = self._extract_text(path)

        import hashlib as _h
        raw_hash = _h.md5(raw_text.encode("utf-8", errors="replace")).hexdigest()
        print("=== RESUME PARSER DEBUG ===")
        print(f"File:           {path.name}")
        print(f"File size:      {path.stat().st_size} bytes")
        print(f"Extracted:      {len(raw_text)} chars, {len(raw_text.split())} words, "
              f"{page_count} pages")
        print(f"RAW TEXT HASH:  {raw_hash}")
        print(f"RAW TEXT[:500]: {raw_text[:500]!r}")

        if len(raw_text.strip()) < 50:
            logger.warning("Minimal text extracted from %s – PDF may be image-based.", path.name)
            print(f"=== PARSER WARNING: only {len(raw_text)} chars extracted — PDF may be scanned ===")

        # Normalise whitespace without losing line structure
        text = self._normalise_text(raw_text)

        sections_raw = self._split_into_sections(text)

        # Run spaCy on the first 100 k characters to stay within memory limits
        doc = self._nlp(text[:100_000]) if self._nlp else None

        contact        = self._extract_contact(text, doc)
        skills         = self._extract_skills(text, sections_raw.get("skills", ""))
        education      = self._extract_education(sections_raw.get("education", ""))
        experience     = self._extract_experience(sections_raw.get("experience", ""))
        projects       = self._extract_projects(sections_raw.get("projects", ""))
        certifications = self._extract_certifications(sections_raw.get("certifications", ""))
        summary        = sections_raw.get("summary", "").strip()

        has_contact = bool(contact.get("email") or contact.get("phone"))

        return {
            "text":             text,
            "word_count":       len(text.split()),
            "page_count":       page_count,
            "has_contact_info": has_contact,
            "sections": {
                "contact":        contact,
                "summary":        summary,
                "skills":         skills,
                "education":      education,
                "experience":     experience,
                "projects":       projects,
                "certifications": certifications,
            },
        }

    # ── Text Extraction ───────────────────────────────────────────────────────

    def _extract_text(self, path: Path) -> tuple[str, int]:
        """
        Three-stage extraction cascade:
          1. pdfplumber   — best layout preservation
          2. PyPDF2       — reliable fallback
          3. Raw binary   — last resort for non-standard PDFs

        Each stage is tried in order; the first that returns ≥ 30 words wins.
        """
        MIN_WORDS = 30

        # Stage 1 — pdfplumber
        text, pages = self._extract_pdfplumber(path)
        print(f"PDF EXTRACT pdfplumber: {len(text)} chars, {len(text.split())} words, {pages} pages")
        if text and len(text.split()) >= MIN_WORDS:
            print(f"PDF EXTRACT using pdfplumber result: {text[:200]!r}")
            return text, pages

        # Stage 2 — PyPDF2
        logger.info("pdfplumber returned thin text — trying PyPDF2 for %s", path.name)
        text2, pages2 = self._extract_pypdf2(path)
        print(f"PDF EXTRACT PyPDF2: {len(text2)} chars, {len(text2.split())} words")
        if text2 and len(text2.split()) >= MIN_WORDS:
            print(f"PDF EXTRACT using PyPDF2 result: {text2[:200]!r}")
            return text2, pages2

        # Stage 3 — raw binary scan (handles most standard PDFs without libraries)
        logger.info("PyPDF2 also returned thin text — trying raw binary scan for %s", path.name)
        text3, pages3 = self._extract_text_raw(path)
        print(f"PDF EXTRACT raw binary: {len(text3)} chars, {len(text3.split())} words")
        if text3 and len(text3.split()) >= MIN_WORDS:
            print(f"PDF EXTRACT using raw binary result: {text3[:200]!r}")
            return text3, pages3

        # If we reach here, try the non-empty result from the best stage
        for t, p in [(text, pages), (text2, pages2), (text3, pages3)]:
            if t and t.strip():
                logger.warning("All stages returned thin text; using best available for %s", path.name)
                return t, p

        logger.error(
            "All three extraction stages returned empty text for %s. "
            "The PDF may be image-based (scanned). "
            "Ensure pdfplumber and PyPDF2 are installed: pip install pdfplumber PyPDF2",
            path.name,
        )
        print(f"PDF EXTRACT ERROR: all stages returned empty text for {path.name}")
        return "", 0

    def _extract_pdfplumber(self, path: Path) -> tuple[str, int]:
        try:
            import pdfplumber  # noqa: PLC0415
            parts: list[str] = []
            with pdfplumber.open(str(path)) as pdf:
                page_count = len(pdf.pages)
                for page in pdf.pages:
                    # Try with and without tolerances for maximum extraction
                    pt = page.extract_text(x_tolerance=3, y_tolerance=3)
                    if not pt or len(pt.split()) < 5:
                        pt = page.extract_text()   # retry without tolerances
                    if pt:
                        parts.append(pt)
            joined = "\n".join(parts)
            return joined, page_count
        except ImportError:
            logger.warning("pdfplumber not installed — run: pip install pdfplumber")
            return "", 0
        except Exception as exc:
            logger.warning("pdfplumber extraction failed: %s", exc)
            return "", 0

    def _extract_pypdf2(self, path: Path) -> tuple[str, int]:
        try:
            import PyPDF2  # noqa: PLC0415
            parts: list[str] = []
            with open(path, "rb") as fh:
                reader = PyPDF2.PdfReader(fh)
                page_count = len(reader.pages)
                for page in reader.pages:
                    page_text = page.extract_text() or ""
                    if page_text.strip():
                        parts.append(page_text)
            joined = "\n".join(parts)
            return joined, page_count
        except ImportError:
            logger.warning("PyPDF2 not installed — run: pip install PyPDF2")
            return "", 0
        except Exception as exc:
            logger.error("PyPDF2 extraction failed: %s", exc)
            return "", 0

    @staticmethod
    def _extract_text_raw(path: Path) -> tuple[str, int]:
        """
        Raw binary fallback — scans PDF bytes for text streams.
        Works for most standard PDFs even without pdfplumber or PyPDF2.
        Handles both Tj (single string) and TJ (array) operators.
        """
        try:
            import re as _re

            raw = path.read_bytes()
            # Decode using latin-1 so every byte maps to a character
            content = raw.decode("latin-1", errors="replace")

            collected: list[str] = []

            # Extract strings from Tj operator:  (text) Tj
            for m in _re.finditer(r'\(([^)\\]*(?:\\.[^)\\]*)*)\)\s*Tj', content):
                s = m.group(1)
                # Unescape PDF octal sequences like \123
                s = _re.sub(r'\\(\d{3})', lambda x: chr(int(x.group(1), 8)), s)
                s = (s.replace("\\n", "\n").replace("\\r", "\n")
                       .replace("\\t", " ").replace("\\(", "(").replace("\\)", ")")
                       .replace("\\\\", "\\"))
                collected.append(s)

            # Extract strings from TJ operator:  [(text) n (text)] TJ
            for m in _re.finditer(r'\[([^\]]*)\]\s*TJ', content):
                inner = m.group(1)
                for sub in _re.finditer(r'\(([^)\\]*(?:\\.[^)\\]*)*)\)', inner):
                    s = sub.group(1)
                    s = _re.sub(r'\\(\d{3})', lambda x: chr(int(x.group(1), 8)), s)
                    s = s.replace("\\n", "\n").replace("\\\\", "\\")
                    collected.append(s)

            text = " ".join(collected)
            # Remove non-printable characters that crept in
            text = _re.sub(r"[^\x20-\x7E\n\t]", " ", text)
            text = _re.sub(r" {3,}", " ", text).strip()

            # Approximate page count
            page_count = max(1, len(_re.findall(r'/Type\s*/Page\b', content)))

            return text, page_count

        except Exception as exc:
            logger.error("Raw binary PDF extraction failed: %s", exc)
            return "", 0

    @staticmethod
    def _normalise_text(text: str) -> str:
        """Collapse excessive blank lines; keep single blank lines as paragraph separators."""
        # Replace Windows line endings
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        # Collapse 3+ blank lines into exactly 2
        text = re.sub(r"\n{3,}", "\n\n", text)
        # Remove non-printable characters except newline and tab
        text = re.sub(r"[^\S\n\t ]+", " ", text)
        return text.strip()

    # ── Section Segmentation ──────────────────────────────────────────────────

    def _split_into_sections(self, text: str) -> dict[str, str]:
        """
        Walk the text line-by-line assigning each line to a section bucket.
        Returns {section_name: section_text}.
        """
        lines = text.splitlines()
        current_section = "_header"
        buckets: dict[str, list[str]] = {current_section: []}

        for line in lines:
            detected = self._detect_section_header(line.strip())
            if detected:
                current_section = detected
                buckets.setdefault(current_section, [])
            else:
                buckets.setdefault(current_section, []).append(line)

        return {k: "\n".join(v).strip() for k, v in buckets.items()}

    def _detect_section_header(self, line: str) -> Optional[str]:
        """Return section key if line is a section header, else None."""
        if not line or len(line) > 65:
            return None

        # Strip decorative characters (===, ---, ***, etc.)
        clean = re.sub(r"[=\-_|*•·▪►◆■□◇~]+", "", line).strip()
        if not clean:
            return None

        for section_key, pattern in _SECTION_PATTERNS.items():
            if pattern.fullmatch(clean):
                return section_key

        # ALL-CAPS short lines are often section headers in real resumes
        if (
            clean.isupper()
            and 4 <= len(clean) <= 40
            and not re.search(r"\d", clean)
        ):
            clean_title = clean.title()
            for section_key, pattern in _SECTION_PATTERNS.items():
                if pattern.fullmatch(clean_title):
                    return section_key

        return None

    # ── Contact Info ──────────────────────────────────────────────────────────

    def _extract_contact(self, text: str, doc) -> dict:
        contact = {
            "name":     "",
            "email":    "",
            "phone":    "",
            "linkedin": "",
            "github":   "",
            "website":  "",
            "location": "",
        }

        # Email — take first match
        emails = _EMAIL_RE.findall(text)
        if emails:
            contact["email"] = emails[0]

        # Phone — take first clean match from the first 1000 chars where it's
        # most likely to appear (header of resume)
        phone_matches = _PHONE_RE.findall(text[:1500])
        if phone_matches:
            raw_phone = "".join(phone_matches[0]) if isinstance(phone_matches[0], tuple) else phone_matches[0]
            contact["phone"] = re.sub(r"[^\d+\-() ]", "", raw_phone).strip()

        # LinkedIn
        li_matches = _LINKEDIN_RE.findall(text)
        if li_matches:
            contact["linkedin"] = "https://" + li_matches[0]

        # GitHub
        gh_matches = _GITHUB_RE.findall(text)
        if gh_matches:
            contact["github"] = "https://" + gh_matches[0]

        # Personal website (any URL that isn't LinkedIn/GitHub)
        for url in _URL_RE.findall(text):
            if "linkedin" not in url.lower() and "github" not in url.lower():
                contact["website"] = url
                break

        # Name — prefer spaCy PERSON entity in first 500 chars, else first
        # short non-email line (typically the very top of a resume)
        if doc:
            for ent in doc.ents:
                if ent.label_ == "PERSON" and ent.start_char < 500 and len(ent.text.split()) >= 2:
                    contact["name"] = ent.text.strip()
                    break

        if not contact["name"]:
            for line in text.splitlines()[:10]:
                stripped = line.strip()
                if (
                    stripped
                    and len(stripped.split()) <= 6
                    and not _EMAIL_RE.search(stripped)
                    and not _PHONE_RE.search(stripped)
                    and not any(
                        kw in stripped.lower()
                        for kw in ("resume", "curriculum", "vitae", "cv", "portfolio")
                    )
                ):
                    contact["name"] = stripped
                    break

        # Location — GPE/LOC spaCy entity in first 600 chars, or City, ST pattern
        if doc:
            for ent in doc.ents:
                if ent.label_ in ("GPE", "LOC") and ent.start_char < 600:
                    contact["location"] = ent.text.strip()
                    break

        if not contact["location"]:
            loc_m = re.search(
                r"\b([A-Z][a-zA-Z\s]{1,25},\s*[A-Z]{2}(?:\s+\d{5})?)\b",
                text[:800],
            )
            if loc_m:
                contact["location"] = loc_m.group(1).strip()

        return contact

    # ── Skills ────────────────────────────────────────────────────────────────

    def _extract_skills(self, full_text: str, skills_section_text: str) -> list[str]:
        """
        Match known skills against both the dedicated skills section and the
        full resume text.  Skills section is searched first so canonical casing
        from that section takes precedence.
        """
        found: dict[str, str] = {}  # lower_key → canonical label

        for source in (skills_section_text, full_text):
            if not source:
                continue
            src_lower = source.lower()
            for skill in _SKILLS_SORTED:
                key = skill.lower()
                if key in found:
                    continue
                # Word-boundary pattern (handles dots in "React.js", "C++", etc.)
                escaped = re.escape(key)
                pattern = rf"(?<![a-zA-Z0-9]){escaped}(?![a-zA-Z0-9])"
                if re.search(pattern, src_lower):
                    found[key] = skill

        # Also tokenise comma/pipe/bullet-delimited items inside the skills section
        if skills_section_text:
            for token in re.split(r"[,|;•\n\r·▪■□►◆→\t]+", skills_section_text):
                token = token.strip()
                # Clean leading bullets/numbers
                token = _BULLET_RE.sub("", token).strip()
                if 2 <= len(token) <= 45:
                    key = token.lower()
                    if key not in found and not re.fullmatch(
                        r"(and|or|the|in|of|to|for|with|a|an|is|are|was|were|be)", key
                    ):
                        found[key] = token  # keep as-is if not in canonical DB

        # Return sorted alphabetically, deduplicated
        return sorted(set(found.values()), key=lambda s: s.lower())

    # ── Education ─────────────────────────────────────────────────────────────

    def _extract_education(self, text: str) -> list[dict]:
        if not text.strip():
            return []

        entries: list[dict] = []

        # Split on double blank lines first; if that gives only one block,
        # try splitting on lines that contain degree keywords.
        raw_blocks = re.split(r"\n{2,}", text.strip())
        if len(raw_blocks) <= 1:
            raw_blocks = self._split_on_degree_lines(text)

        for block in raw_blocks:
            block = block.strip()
            if not block:
                continue
            entry = self._parse_education_block(block)
            if entry.get("degree") or entry.get("institution"):
                entries.append(entry)

        return entries

    def _split_on_degree_lines(self, text: str) -> list[str]:
        lines = text.splitlines()
        blocks: list[str] = []
        current: list[str] = []
        for line in lines:
            if _DEGREE_RE.search(line) and current:
                blocks.append("\n".join(current))
                current = [line]
            else:
                current.append(line)
        if current:
            blocks.append("\n".join(current))
        return blocks

    def _parse_education_block(self, block: str) -> dict:
        entry = {
            "degree":      "",
            "field":       "",
            "institution": "",
            "year":        "",
            "gpa":         "",
            "location":    "",
        }
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]

        # Degree — first line that matches the degree regex
        for line in lines:
            if _DEGREE_RE.search(line):
                entry["degree"] = line.strip()
                # Try to pull out the field of study ("in Computer Science")
                field_m = re.search(
                    r"\bin\s+([\w\s&]+?)(?:\s*[,(|]|$)", line, re.IGNORECASE
                )
                if field_m:
                    entry["field"] = field_m.group(1).strip()
                break

        # Year — prefer the last year in the block (graduation year)
        years = _YEAR_RE.findall(block)
        if years:
            entry["year"] = years[-1]

        # GPA
        gpa_m = _GPA_RE.search(block)
        if gpa_m:
            gpa_val = gpa_m.group(1)
            scale   = gpa_m.group(2) or "4.0"
            entry["gpa"] = f"{gpa_val}/{scale}"

        # Institution — line with explicit university/college keyword; otherwise
        # pick the first line that isn't the degree line or a year-only line.
        for line in lines:
            if re.search(
                r"\b(university|college|institute|school|academy|polytechnic|"
                r"iit|nit|iiit|bits)\b",
                line, re.IGNORECASE,
            ):
                entry["institution"] = line.strip()
                break

        if not entry["institution"]:
            for line in lines:
                if not _DEGREE_RE.search(line) and not _YEAR_RE.fullmatch(line.strip()):
                    entry["institution"] = line.strip()
                    break

        return entry

    # ── Experience ────────────────────────────────────────────────────────────

    def _extract_experience(self, text: str) -> list[dict]:
        if not text.strip():
            return []

        entries: list[dict] = []
        date_matches = list(_DATE_RANGE_RE.finditer(text))

        if not date_matches:
            # No date ranges — fall back to blank-line splitting
            for block in re.split(r"\n{2,}", text.strip()):
                entry = self._parse_experience_block_simple(block.strip())
                if entry.get("title") or entry.get("company"):
                    entries.append(entry)
            return entries

        # Each date range marks a job entry.
        # Text BEFORE the date range = header (title + company).
        # Text AFTER the date range up to the next date range = description.
        for idx, match in enumerate(date_matches):
            # Header: text between end of previous date range (or start) and this match
            prev_end = date_matches[idx - 1].end() if idx > 0 else 0
            header_text = text[prev_end:match.start()].strip()

            # Description: text after this date range up to the next date range
            next_start = date_matches[idx + 1].start() if idx + 1 < len(date_matches) else len(text)
            desc_text = text[match.end():next_start].strip()

            entry = self._parse_experience_block(
                header_text, desc_text, match.group(1), match.group(2)
            )
            if entry.get("title") or entry.get("company"):
                entries.append(entry)

        return entries

    def _parse_experience_block(
        self,
        header: str,
        description: str,
        start_date: str,
        end_date: str,
    ) -> dict:
        lines = [ln.strip() for ln in header.splitlines() if ln.strip()]

        title   = ""
        company = ""

        _job_title_re = re.compile(
            r"\b(engineer|developer|manager|analyst|designer|architect|lead|"
            r"intern|consultant|specialist|director|officer|scientist|"
            r"researcher|administrator|coordinator|associate|principal|"
            r"senior|junior|staff|head\s+of|vp|vice\s+president|cto|ceo|"
            r"founder|co-founder|freelance)\b",
            re.IGNORECASE,
        )

        if lines:
            # Heuristic: the line that contains a job-title keyword is the title
            for line in lines:
                if _job_title_re.search(line):
                    title = line
                    break
            if not title:
                title = lines[0]

            # Company: first line that is not the title
            for line in lines:
                if line != title:
                    company = line
                    break

        technologies = self._find_skills_in_text(description)

        return {
            "title":        title,
            "company":      company,
            "start_date":   start_date.strip(),
            "end_date":     end_date.strip(),
            "duration":     f"{start_date.strip()} – {end_date.strip()}" if start_date else "",
            "description":  description[:2000],
            "technologies": technologies,
        }

    def _parse_experience_block_simple(self, block: str) -> dict:
        if not block:
            return {}
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        date_m = _DATE_RANGE_RE.search(block)
        return {
            "title":        lines[0] if lines else "",
            "company":      lines[1] if len(lines) > 1 else "",
            "start_date":   date_m.group(1) if date_m else "",
            "end_date":     date_m.group(2) if date_m else "",
            "duration":     date_m.group(0) if date_m else "",
            "description":  "\n".join(lines[2:])[:2000],
            "technologies": self._find_skills_in_text(block),
        }

    # ── Projects ──────────────────────────────────────────────────────────────

    def _extract_projects(self, text: str) -> list[dict]:
        if not text.strip():
            return []

        entries: list[dict] = []
        raw_blocks = re.split(r"\n{2,}", text.strip())

        # If the whole section is one block, try heuristic splitting
        if len(raw_blocks) <= 1:
            raw_blocks = self._split_project_blocks(text)

        for block in raw_blocks:
            block = block.strip()
            if not block:
                continue
            entry = self._parse_project_block(block)
            if entry.get("name"):
                entries.append(entry)

        return entries

    def _split_project_blocks(self, text: str) -> list[str]:
        """
        Heuristic: a new project starts with a short (≤ 70 char) non-bullet
        line that follows a blank line or is at the very top.
        """
        lines = text.splitlines()
        blocks: list[str] = []
        current: list[str] = []
        prev_blank = True  # treat start-of-section as after a blank

        for line in lines:
            stripped = line.strip()
            is_potential_title = (
                stripped
                and len(stripped) <= 70
                and not _BULLET_RE.match(stripped)
                and prev_blank
            )
            if is_potential_title and current:
                blocks.append("\n".join(current))
                current = [line]
            else:
                current.append(line)
            prev_blank = not stripped

        if current:
            blocks.append("\n".join(current))
        return blocks

    def _parse_project_block(self, block: str) -> dict:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            return {}

        # Project name: first line, clean up bullets/numbering
        name = _BULLET_RE.sub("", lines[0]).strip()
        name = re.sub(r"^[\d]+[.)]\s*", "", name).strip()

        description = " ".join(lines[1:]).strip()

        # Technology extraction: prefer explicit "Tech: ..." spans,
        # then parenthesised stack, then full-block skill scan.
        tech_source = block
        tech_override = re.search(
            r"(?:tech(?:nologies)?|stack|tools?|built\s+with|languages?)\s*[:\-]\s*([^\n.]+)",
            block, re.IGNORECASE,
        )
        if tech_override:
            tech_source = tech_override.group(1)
        else:
            paren_m = re.search(r"\(([^)]{5,})\)", block)
            if paren_m:
                tech_source = paren_m.group(1)

        technologies = self._find_skills_in_text(tech_source)

        url_m = _URL_RE.search(block)
        url   = url_m.group(0) if url_m else ""

        return {
            "name":         name,
            "description":  description[:1500],
            "technologies": technologies,
            "url":          url,
        }

    # ── Certifications ────────────────────────────────────────────────────────

    def _extract_certifications(self, text: str) -> list[str]:
        if not text.strip():
            return []

        _CERT_KW = re.compile(
            r"\b(certified|certification|certificate|aws|azure|google|cisco|"
            r"oracle|pmp|scrum|cka|ckad|comptia|microsoft|professional|"
            r"associate|practitioner|expert|specialty|foundation|"
            r"licensed|accredited|credential)\b",
            re.IGNORECASE,
        )

        certs: list[str] = []
        for line in text.splitlines():
            raw = line.strip()
            if not raw or len(raw) < 5:
                continue
            # Remove leading bullets/numbers
            cleaned = _BULLET_RE.sub("", raw).strip()
            cleaned = re.sub(r"^[\d]+[.)]\s*", "", cleaned).strip()
            if not cleaned or cleaned.endswith(":"):
                continue
            if _CERT_KW.search(cleaned) or (10 <= len(cleaned) <= 150):
                certs.append(cleaned)

        # Deduplicate preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for c in certs:
            key = c.lower()
            if key not in seen:
                seen.add(key)
                unique.append(c)

        return unique

    # ── Helper ────────────────────────────────────────────────────────────────

    def _find_skills_in_text(self, text: str) -> list[str]:
        """Return all known skills found in a text snippet."""
        if not text:
            return []
        found: dict[str, str] = {}
        text_lower = text.lower()
        for skill in _SKILLS_SORTED:
            key = skill.lower()
            if key in found:
                continue
            escaped = re.escape(key)
            if re.search(rf"(?<![a-zA-Z0-9]){escaped}(?![a-zA-Z0-9])", text_lower):
                found[key] = skill
        return list(found.values())
