"""
skill_analyzer.py
~~~~~~~~~~~~~~~~~
Industry-aware skill analysis service for ResumeIQ.

Called by the analysis route after ResumeParser and ATSScorer have run.
No external dependencies beyond the Python standard library.
"""

import re
import logging
from collections import Counter
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Industry Taxonomy
# ---------------------------------------------------------------------------

INDUSTRY_TAXONOMY: dict[str, dict] = {
    "Software Engineering": {
        "signature_skills": {
            "Python": 3,
            "Java": 3,
            "JavaScript": 3,
            "TypeScript": 2,
            "C++": 2,
            "C#": 2,
            "Go": 2,
            "Data Structures": 3,
            "Algorithms": 3,
            "System Design": 3,
            "OOP": 2,
            "REST": 2,
            "SQL": 2,
            "Docker": 2,
            "CI/CD": 2,
            "Git": 2,
            "Agile": 1,
            "Microservices": 2,
            "TDD": 2,
            "Design Patterns": 2,
        },
        "keywords": [
            "software engineer", "backend", "frontend", "full stack", "fullstack",
            "web development", "api", "restful", "microservice", "unit test",
            "code review", "pull request", "sprint", "scrum", "software development",
            "object oriented", "object-oriented", "data structure", "algorithm",
        ],
        "core_learning": [
            "Data Structures & Algorithms",
            "System Design",
            "REST API Design",
            "SQL & Database Fundamentals",
            "Git & Version Control",
            "Docker Basics",
        ],
        "advanced_learning": [
            "Distributed Systems",
            "Microservices Architecture",
            "Cloud-Native Development",
            "Kubernetes",
            "Design Patterns (GoF)",
            "Performance Engineering",
        ],
    },

    "Data Science": {
        "signature_skills": {
            "Python": 3,
            "R": 2,
            "SQL": 2,
            "Pandas": 3,
            "NumPy": 3,
            "Scikit-learn": 3,
            "Machine Learning": 3,
            "Deep Learning": 3,
            "TensorFlow": 2,
            "PyTorch": 2,
            "Statistics": 3,
            "Data Visualization": 2,
            "Feature Engineering": 3,
            "Apache Spark": 2,
            "A/B Testing": 2,
            "MLflow": 2,
            "NLP": 2,
        },
        "keywords": [
            "data scientist", "data analyst", "machine learning", "deep learning",
            "neural network", "model training", "feature engineering", "data pipeline",
            "exploratory data analysis", "eda", "hypothesis testing", "regression",
            "classification", "clustering", "nlp", "computer vision", "big data",
            "business intelligence", "bi", "tableau", "power bi",
        ],
        "core_learning": [
            "Python for Data Science (Pandas, NumPy)",
            "Statistics & Probability",
            "Machine Learning with Scikit-learn",
            "SQL for Analytics",
            "Data Visualization (Matplotlib / Seaborn)",
        ],
        "advanced_learning": [
            "Deep Learning with PyTorch / TensorFlow",
            "MLOps & MLflow",
            "Apache Spark for Big Data",
            "Natural Language Processing",
            "A/B Testing & Experimentation",
            "Feature Stores & Model Serving",
        ],
    },

    "DevOps": {
        "signature_skills": {
            "Docker": 3,
            "Kubernetes": 3,
            "Terraform": 3,
            "Ansible": 2,
            "CI/CD": 3,
            "Jenkins": 2,
            "GitHub Actions": 2,
            "AWS": 2,
            "Azure": 2,
            "GCP": 2,
            "Linux": 3,
            "Bash": 2,
            "Prometheus": 2,
            "Grafana": 2,
            "Helm": 2,
            "GitOps": 2,
            "ArgoCD": 2,
            "Nginx": 2,
        },
        "keywords": [
            "devops", "site reliability", "sre", "infrastructure as code", "iac",
            "continuous integration", "continuous deployment", "continuous delivery",
            "cloud infrastructure", "container orchestration", "helm chart",
            "observability", "monitoring", "alerting", "on-call", "incident",
            "pipeline", "deployment", "release engineering",
        ],
        "core_learning": [
            "Linux & Bash Scripting",
            "Docker & Containerisation",
            "CI/CD Fundamentals (GitHub Actions / Jenkins)",
            "Cloud Fundamentals (AWS / Azure / GCP)",
            "Infrastructure as Code with Terraform",
        ],
        "advanced_learning": [
            "Kubernetes & Helm",
            "GitOps with ArgoCD",
            "Observability (Prometheus + Grafana)",
            "Service Mesh (Istio)",
            "Security in DevOps (DevSecOps)",
            "Cost Optimisation on Cloud",
        ],
    },

    "Cybersecurity": {
        "signature_skills": {
            "Penetration Testing": 3,
            "OWASP": 3,
            "Network Security": 3,
            "Kali Linux": 2,
            "Burp Suite": 2,
            "Metasploit": 2,
            "SIEM": 2,
            "Incident Response": 3,
            "Cryptography": 2,
            "ISO 27001": 2,
            "SOC": 2,
            "Vulnerability Assessment": 3,
            "IDS/IPS": 2,
            "Zero Trust": 2,
        },
        "keywords": [
            "cybersecurity", "information security", "infosec", "penetration test",
            "pentest", "ethical hack", "vulnerability", "threat", "malware",
            "forensics", "soc analyst", "security operations", "compliance",
            "gdpr", "hipaa", "pci dss", "risk assessment", "firewall", "vpn",
            "endpoint security", "phishing", "social engineering",
        ],
        "core_learning": [
            "Networking Fundamentals (TCP/IP, DNS, HTTP)",
            "Linux Security Basics",
            "OWASP Top 10",
            "Vulnerability Assessment with Nessus / OpenVAS",
            "Security Compliance (ISO 27001 / GDPR)",
        ],
        "advanced_learning": [
            "Advanced Penetration Testing",
            "Malware Analysis & Reverse Engineering",
            "SIEM & Threat Hunting",
            "Red Team / Blue Team Exercises",
            "Zero Trust Architecture",
            "Cloud Security (AWS / Azure)",
        ],
    },

    "Marketing": {
        "signature_skills": {
            "Digital Marketing": 3,
            "SEO": 3,
            "SEM": 2,
            "Google Analytics": 3,
            "Content Marketing": 3,
            "Social Media Marketing": 2,
            "Email Marketing": 2,
            "HubSpot": 2,
            "PPC": 2,
            "A/B Testing": 2,
            "CRM": 2,
            "Copywriting": 2,
            "Brand Management": 2,
            "Marketing Automation": 2,
        },
        "keywords": [
            "marketing", "campaign", "brand", "seo", "sem", "paid ads", "ad spend",
            "roas", "cpc", "ctr", "conversion rate", "lead generation", "demand gen",
            "content strategy", "editorial calendar", "social media", "influencer",
            "email campaign", "crm", "funnel", "analytics", "google ads",
            "facebook ads", "meta ads", "linkedin ads",
        ],
        "core_learning": [
            "Google Analytics & GA4",
            "SEO Fundamentals (Moz / Ahrefs)",
            "Content Marketing Strategy",
            "Email Marketing with Mailchimp / HubSpot",
            "Social Media Marketing Basics",
        ],
        "advanced_learning": [
            "Performance Marketing & PPC",
            "Marketing Automation (HubSpot / Marketo)",
            "Advanced A/B Testing & CRO",
            "Brand Strategy & Positioning",
            "Account-Based Marketing (ABM)",
            "Data-Driven Marketing & Attribution Modelling",
        ],
    },

    "Product Management": {
        "signature_skills": {
            "Product Strategy": 3,
            "Roadmapping": 3,
            "Agile": 2,
            "Scrum": 2,
            "Jira": 2,
            "User Research": 3,
            "A/B Testing": 2,
            "SQL": 2,
            "Product Analytics": 3,
            "Figma": 2,
            "Stakeholder Management": 3,
            "OKRs": 2,
            "PRD": 3,
            "Customer Discovery": 3,
            "Go-to-Market": 2,
        },
        "keywords": [
            "product manager", "product owner", "product management", "roadmap",
            "user story", "backlog", "sprint planning", "okr", "kpi", "prd",
            "product requirement", "customer interview", "usability", "ux",
            "go-to-market", "gtm", "launch", "mvp", "minimum viable product",
            "north star metric", "product led growth", "plg",
        ],
        "core_learning": [
            "Product Discovery & Customer Interviews",
            "Agile & Scrum Fundamentals",
            "Writing Product Requirement Documents (PRDs)",
            "SQL for Product Analytics",
            "Wireframing with Figma",
        ],
        "advanced_learning": [
            "OKR Framework & Metrics",
            "Go-to-Market Strategy",
            "Advanced Product Analytics (Amplitude / Mixpanel)",
            "A/B Testing & Experimentation",
            "Stakeholder Management & Executive Communication",
            "Platform & API Product Management",
        ],
    },
}

# ---------------------------------------------------------------------------
# Skill → Category mapping (ordered; first match wins)
# ---------------------------------------------------------------------------

SKILL_CATEGORIES: dict[str, list[str]] = {
    "Languages": [
        "python", "java", "javascript", "typescript", "c++", "c#", "c", "go",
        "golang", "ruby", "swift", "kotlin", "rust", "scala", "php", "perl",
        "r", "matlab", "bash", "shell", "powershell", "dart",
    ],
    "Web Frameworks": [
        "react", "angular", "vue", "next.js", "nuxt", "svelte", "django",
        "flask", "fastapi", "spring", "spring boot", "express", "node.js",
        "nodejs", "laravel", "rails", "ruby on rails", "asp.net", ".net",
        "nestjs", "nest.js", "gatsby",
    ],
    "Mobile": [
        "react native", "flutter", "swift", "kotlin", "android", "ios",
        "xamarin", "ionic", "cordova",
    ],
    "Databases": [
        "sql", "mysql", "postgresql", "postgres", "sqlite", "oracle",
        "mongodb", "redis", "cassandra", "dynamodb", "elasticsearch",
        "firebase", "supabase", "neo4j", "bigquery", "snowflake",
    ],
    "Cloud & DevOps": [
        "aws", "azure", "gcp", "google cloud", "docker", "kubernetes", "k8s",
        "terraform", "ansible", "jenkins", "github actions", "gitlab ci",
        "circle ci", "argocd", "helm", "prometheus", "grafana", "nginx",
        "linux", "ci/cd", "gitops", "serverless", "lambda", "heroku",
        "digitalocean", "cloudflare",
    ],
    "Data Science & ML": [
        "machine learning", "deep learning", "tensorflow", "pytorch", "keras",
        "scikit-learn", "sklearn", "pandas", "numpy", "scipy", "matplotlib",
        "seaborn", "spark", "apache spark", "hadoop", "mlflow", "airflow",
        "dbt", "nlp", "computer vision", "feature engineering", "a/b testing",
        "statistics", "data visualization", "tableau", "power bi", "looker",
        "xgboost", "lightgbm",
    ],
    "Security": [
        "penetration testing", "owasp", "network security", "kali linux",
        "burp suite", "metasploit", "siem", "incident response", "cryptography",
        "iso 27001", "soc", "vulnerability assessment", "ids/ips", "zero trust",
        "firewalls", "vpn", "ssl", "tls",
    ],
    "Testing": [
        "tdd", "bdd", "unit testing", "integration testing", "selenium",
        "cypress", "jest", "pytest", "junit", "mocha", "chai", "testing",
        "qa", "quality assurance", "test automation", "postman",
    ],
    "Tools & Collaboration": [
        "git", "github", "gitlab", "bitbucket", "jira", "confluence",
        "figma", "adobe xd", "sketch", "notion", "slack", "hubspot",
        "google analytics", "mixpanel", "amplitude", "segment",
    ],
    "Methodologies": [
        "agile", "scrum", "kanban", "waterfall", "devops", "sre",
        "microservices", "rest", "graphql", "soap", "design patterns",
        "oop", "functional programming", "tdd", "bdd",
    ],
}

# ---------------------------------------------------------------------------
# Learning resource hints keyed by lowercase skill fragment
# ---------------------------------------------------------------------------

LEARNING_RESOURCES: dict[str, str] = {
    "machine learning": "Coursera Machine Learning Specialisation (Andrew Ng)",
    "deep learning": "fast.ai Practical Deep Learning Course",
    "tensorflow": "TensorFlow Developer Certificate — Coursera",
    "pytorch": "PyTorch Official Tutorials + fast.ai",
    "python": "Python.org official tutorial + Real Python",
    "sql": "Mode Analytics SQL Tutorial / LeetCode SQL track",
    "pandas": "Kaggle Pandas Course (free)",
    "docker": "Docker Official Get Started + KodeKloud Docker course",
    "kubernetes": "Kubernetes.io interactive tutorial + CKA prep (KodeKloud)",
    "terraform": "HashiCorp Learn — Terraform Getting Started",
    "aws": "AWS Skill Builder free courses + AWS Solutions Architect Associate",
    "azure": "Microsoft Learn — Azure Fundamentals (AZ-900)",
    "gcp": "Google Cloud Skills Boost — Cloud Digital Leader",
    "react": "React Official Docs + Scrimba React Course",
    "system design": "Grokking the System Design Interview (Educative)",
    "data structures": "Coursera Data Structures & Algorithms Specialisation",
    "algorithms": "Coursera Data Structures & Algorithms Specialisation",
    "seo": "Moz Beginner's Guide to SEO + Google Search Central",
    "google analytics": "Google Analytics Academy (free)",
    "penetration testing": "TryHackMe / HackTheBox learning paths",
    "owasp": "OWASP WebGoat + PortSwigger Web Security Academy (free)",
    "product strategy": "Reforge Product Strategy course",
    "user research": "Nielsen Norman Group UX Research courses",
    "figma": "Figma Official Learn Design course (free)",
    "agile": "Scrum.org free learning paths + PSM I preparation",
    "scrum": "Scrum.org free learning paths + PSM I preparation",
    "jira": "Atlassian University — Jira Fundamentals (free)",
    "okrs": "What Matters OKR Crash Course + Perdoo OKR University",
    "git": "Pro Git book (free at git-scm.com)",
    "linux": "Linux Foundation Introduction to Linux (edX, free audit)",
    "nlp": "Hugging Face NLP Course (free)",
    "spark": "Databricks Academy — Apache Spark Fundamentals",
    "statistics": "Khan Academy Statistics & Probability (free)",
    "ci/cd": "GitHub Actions Official Docs + GitHub Skills (free)",
    "ansible": "Red Hat Ansible Automation — Ansible Basics course",
}

_DEFAULT_RESOURCE = "Search Coursera, Udemy, or official documentation for a structured course"


# ---------------------------------------------------------------------------
# SkillAnalyzer
# ---------------------------------------------------------------------------


class SkillAnalyzer:
    """
    Analyses resume skills against a job description and the detected industry.

    Usage
    -----
    analyzer = SkillAnalyzer()
    result = analyzer.analyze(resume_skills, jd_data, resume_text)
    """

    def analyze(
        self,
        resume_skills: list[str],
        jd_data: dict,
        resume_text: str = "",
    ) -> dict:
        """
        Parameters
        ----------
        resume_skills : list[str]
            Skills extracted by ResumeParser.
        jd_data : dict
            Output from ATSScorer / JD parser. Expected keys:
            ``required_skills``   list[str]
            ``preferred_skills``  list[str]  (optional)
        resume_text : str
            Raw resume text — used for keyword scoring in industry detection.

        Returns
        -------
        dict  — full analysis result (schema documented in module docstring).
        """
        logger.debug("SkillAnalyzer.analyze called with %d resume skills", len(resume_skills))

        resume_skills_clean = self._clean_list(resume_skills)
        resume_text_lower = resume_text.lower()

        required_skills = self._clean_list(jd_data.get("required_skills", []))
        preferred_skills = self._clean_list(jd_data.get("preferred_skills", []))
        jd_all_skills = list(dict.fromkeys(required_skills + preferred_skills))  # dedup, ordered

        # --- Basic matching ---------------------------------------------------
        present_skills = self._intersect(resume_skills_clean, jd_all_skills)
        missing_skills = self._difference(jd_all_skills, resume_skills_clean)

        # --- Industry detection -----------------------------------------------
        industry_result = self._detect_industry(resume_skills_clean, resume_text_lower)
        primary_industry = industry_result["primary"]

        # --- Skill categorisation --------------------------------------------
        skill_categories = self._categorise_skills(resume_skills_clean)

        # --- Strong skills ----------------------------------------------------
        strong_skills = self._get_strong_skills(resume_skills_clean, primary_industry)

        # --- Weak areas -------------------------------------------------------
        weak_areas = self._get_weak_areas(skill_categories)

        # --- Match percentage ------------------------------------------------
        match_percentage = self._calculate_match(present_skills, jd_all_skills, required_skills)

        # --- Recommended skills ----------------------------------------------
        recommended_skills = self._build_recommendations(
            resume_skills_clean,
            required_skills,
            preferred_skills,
            primary_industry,
        )

        return {
            "present_skills": present_skills,
            "missing_skills": missing_skills,
            "all_resume_skills": resume_skills_clean,
            "recommended_skills": recommended_skills,
            "match_percentage": round(match_percentage, 1),
            "skill_categories": skill_categories,
            "strong_skills": strong_skills,
            "weak_areas": weak_areas,
            "industry_result": industry_result,
        }

    # ------------------------------------------------------------------
    # Industry detection
    # ------------------------------------------------------------------

    def _detect_industry(
        self,
        resume_skills: list[str],
        resume_text_lower: str,
    ) -> dict:
        scores: dict[str, float] = {}

        for industry, data in INDUSTRY_TAXONOMY.items():
            sig_skills: dict[str, int] = data["signature_skills"]
            keywords: list[str] = data["keywords"]

            raw_score = 0.0

            # Signature skill scoring
            for skill, weight in sig_skills.items():
                if self._skill_in_list(skill, resume_skills):
                    raw_score += weight * 2
                elif skill.lower() in resume_text_lower:
                    raw_score += weight * 1

            # Keyword scoring (capped at 20)
            keyword_score = 0.0
            for kw in keywords:
                if kw.lower() in resume_text_lower:
                    keyword_score += 1.0
                    if keyword_score >= 20:
                        break
            raw_score += keyword_score

            scores[industry] = raw_score

        # Normalise
        max_possible = self._max_possible_score()
        normalised: dict[str, float] = {
            ind: round(min((s / max_possible) * 100, 100), 1) if max_possible > 0 else 0.0
            for ind, s in scores.items()
        }

        sorted_industries = sorted(normalised.items(), key=lambda x: x[1], reverse=True)

        primary = sorted_industries[0][0] if sorted_industries else "Software Engineering"
        primary_confidence = sorted_industries[0][1] if sorted_industries else 0.0

        alternatives = [
            {"industry": ind, "confidence": conf}
            for ind, conf in sorted_industries[1:]
        ]

        return {
            "primary": primary,
            "confidence": primary_confidence,
            "alternatives": alternatives,
            "all_scores": dict(sorted_industries),
        }

    def _max_possible_score(self) -> float:
        """
        Theoretical max: every signature skill found in both resume skills and text
        (weight * 2 each) + keyword cap of 20.
        """
        max_score = 0.0
        for data in INDUSTRY_TAXONOMY.values():
            sig_total = sum(w * 2 for w in data["signature_skills"].values())
            candidate = sig_total + 20
            if candidate > max_score:
                max_score = candidate
        return max_score

    # ------------------------------------------------------------------
    # Recommended skills
    # ------------------------------------------------------------------

    def _build_recommendations(
        self,
        resume_skills: list[str],
        required_skills: list[str],
        preferred_skills: list[str],
        primary_industry: str,
    ) -> list[dict]:
        industry_data = INDUSTRY_TAXONOMY.get(primary_industry, {})
        sig_skills = industry_data.get("signature_skills", {})
        core_skills = industry_data.get("core_learning", [])
        advanced_skills = industry_data.get("advanced_learning", [])

        # Missing from JD
        missing_required = set(self._normalise(s) for s in required_skills) - set(self._normalise(s) for s in resume_skills)
        missing_preferred = set(self._normalise(s) for s in preferred_skills) - set(self._normalise(s) for s in resume_skills)

        # Industry core/advanced not in resume
        missing_core_industry = set(
            self._normalise(s) for s in sig_skills
            if not self._skill_in_list(s, resume_skills)
        )

        # Build candidate pool with original casing preference
        original_case: dict[str, str] = {}
        for s in required_skills + preferred_skills + list(sig_skills.keys()) + core_skills + advanced_skills:
            original_case[self._normalise(s)] = s

        candidate_keys: set[str] = missing_required | missing_preferred | missing_core_industry

        recommendations: list[dict] = []
        seen: set[str] = set()

        for norm_key in candidate_keys:
            if norm_key in seen:
                continue
            seen.add(norm_key)

            original_name = original_case.get(norm_key, norm_key.title())
            in_required = norm_key in missing_required
            in_core_industry = norm_key in missing_core_industry

            # Priority logic
            if in_required and in_core_industry:
                priority = 3
                reason = f"Required by the job description and a core skill for {primary_industry} professionals."
            elif in_required:
                priority = 3
                reason = "Explicitly required by the job description."
            elif in_core_industry and norm_key not in missing_preferred:
                priority = 2
                reason = f"A foundational skill for {primary_industry} that strengthens your profile."
            elif norm_key in missing_preferred:
                priority = 2
                reason = "Listed as a preferred / nice-to-have skill in the job description."
            else:
                priority = 1
                reason = f"An advanced skill that would differentiate you in {primary_industry} roles."

            # Determine category
            category = self._get_skill_category(original_name)

            # Learning resource
            learning_resource = self._get_learning_resource(norm_key)

            recommendations.append({
                "skill": original_name,
                "priority": priority,
                "reason": reason,
                "category": category,
                "learning_resource": learning_resource,
            })

        # Sort: priority desc, then alphabetically
        recommendations.sort(key=lambda x: (-x["priority"], x["skill"].lower()))
        return recommendations

    # ------------------------------------------------------------------
    # Skill categorisation
    # ------------------------------------------------------------------

    def _categorise_skills(self, resume_skills: list[str]) -> dict[str, list[str]]:
        categories: dict[str, list[str]] = {cat: [] for cat in SKILL_CATEGORIES}
        categories["Other"] = []

        for skill in resume_skills:
            assigned = False
            skill_lower = skill.lower()
            for category, keywords in SKILL_CATEGORIES.items():
                for kw in keywords:
                    if kw == skill_lower or re.search(r'\b' + re.escape(kw) + r'\b', skill_lower):
                        categories[category].append(skill)
                        assigned = True
                        break
                if assigned:
                    break
            if not assigned:
                categories["Other"].append(skill)

        # Remove empty categories to keep output clean
        return {cat: skills for cat, skills in categories.items() if skills}

    def _get_skill_category(self, skill: str) -> str:
        skill_lower = skill.lower()
        for category, keywords in SKILL_CATEGORIES.items():
            for kw in keywords:
                if kw == skill_lower or re.search(r'\b' + re.escape(kw) + r'\b', skill_lower):
                    return category
        return "Other"

    # ------------------------------------------------------------------
    # Strong skills & weak areas
    # ------------------------------------------------------------------

    def _get_strong_skills(self, resume_skills: list[str], primary_industry: str) -> list[str]:
        industry_data = INDUSTRY_TAXONOMY.get(primary_industry, {})
        sig_skills = industry_data.get("signature_skills", {})

        strong: list[str] = []
        for skill in resume_skills:
            for sig_name, weight in sig_skills.items():
                if self._normalise(skill) == self._normalise(sig_name) and weight >= 2:
                    strong.append(skill)
                    break
        return strong

    def _get_weak_areas(self, skill_categories: dict[str, list[str]]) -> list[str]:
        all_defined_categories = list(SKILL_CATEGORIES.keys()) + ["Other"]
        weak: list[str] = []
        for cat in all_defined_categories:
            if not skill_categories.get(cat):  # absent or empty
                weak.append(cat)
        return weak

    # ------------------------------------------------------------------
    # Match percentage
    # ------------------------------------------------------------------

    def _calculate_match(
        self,
        present_skills: list[str],
        jd_all_skills: list[str],
        required_skills: list[str],
    ) -> float:
        if not jd_all_skills:
            return 0.0

        # Weight required skills double
        required_norm = set(self._normalise(s) for s in required_skills)
        present_norm = set(self._normalise(s) for s in present_skills)

        weighted_present = 0.0
        weighted_total = 0.0

        for skill in jd_all_skills:
            norm = self._normalise(skill)
            weight = 2.0 if norm in required_norm else 1.0
            weighted_total += weight
            if norm in present_norm:
                weighted_present += weight

        if weighted_total == 0:
            return 0.0
        return (weighted_present / weighted_total) * 100

    # ------------------------------------------------------------------
    # Helper utilities
    # ------------------------------------------------------------------

    def _normalise(self, skill: str) -> str:
        """Lowercase, strip, collapse whitespace."""
        return re.sub(r'\s+', ' ', skill.strip().lower())

    def _clean_list(self, skills: list) -> list[str]:
        """Deduplicate and strip a list of skill strings."""
        seen: dict[str, str] = {}
        for s in skills:
            if isinstance(s, str) and s.strip():
                norm = self._normalise(s)
                if norm not in seen:
                    seen[norm] = s.strip()
        return list(seen.values())

    def _skill_in_list(self, skill: str, skill_list: list[str]) -> bool:
        """Case-insensitive membership check."""
        norm = self._normalise(skill)
        return any(self._normalise(s) == norm for s in skill_list)

    def _intersect(self, list_a: list[str], list_b: list[str]) -> list[str]:
        """Return elements of list_b that appear in list_a (case-insensitive), preserving list_b order."""
        norm_a = set(self._normalise(s) for s in list_a)
        result: list[str] = []
        seen: set[str] = set()
        for s in list_b:
            norm = self._normalise(s)
            if norm in norm_a and norm not in seen:
                result.append(s)
                seen.add(norm)
        return result

    def _difference(self, list_a: list[str], list_b: list[str]) -> list[str]:
        """Return elements of list_a NOT in list_b (case-insensitive)."""
        norm_b = set(self._normalise(s) for s in list_b)
        result: list[str] = []
        seen: set[str] = set()
        for s in list_a:
            norm = self._normalise(s)
            if norm not in norm_b and norm not in seen:
                result.append(s)
                seen.add(norm)
        return result

    def _get_learning_resource(self, norm_skill: str) -> str:
        """Return a specific learning resource hint or a sensible default."""
        for fragment, resource in LEARNING_RESOURCES.items():
            if fragment in norm_skill or norm_skill in fragment:
                return resource
        return _DEFAULT_RESOURCE
