"""
test_basic.py — ResumeIQ basic test suite.

Covers:
  - TestConfig
  - TestResumeParserSections
  - TestResumeParserExtraction
  - TestKeywordAnalyzer
  - TestSkillAnalyzer
  - TestATSScorer
  - TestInterviewEngine
  - TestFlaskRoutes
"""

import sys
import os
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# =============================================================================
# TestConfig
# =============================================================================

class TestConfig(unittest.TestCase):

    def setUp(self):
        from config import get_config, DevelopmentConfig, TestingConfig, Config
        self.get_config = get_config
        self.DevelopmentConfig = DevelopmentConfig
        self.TestingConfig = TestingConfig
        self.Config = Config

    def test_development_config_loads(self):
        cfg = self.get_config('development')
        self.assertIs(cfg, self.DevelopmentConfig)

    def test_testing_config_uses_memory_db(self):
        cfg = self.TestingConfig
        self.assertIn(':memory:', cfg.SQLALCHEMY_DATABASE_URI)

    def test_upload_folder_defined(self):
        self.assertIsNotNone(self.Config.UPLOAD_FOLDER)

    def test_ats_weights_sum_to_one(self):
        total = sum(self.Config.ATS_WEIGHTS.values())
        self.assertAlmostEqual(total, 1.0, places=5)

    def test_allowed_extensions(self):
        self.assertIn('pdf', self.Config.ALLOWED_EXTENSIONS)


# =============================================================================
# TestResumeParserSections
# =============================================================================

class TestResumeParserSections(unittest.TestCase):

    def setUp(self):
        from services.resume_parser import ResumeParser
        # ResumeParser handles missing spaCy internally — no mocking needed
        self.parser = ResumeParser()

    def test_detect_section_header_skills(self):
        result = self.parser._detect_section_header("SKILLS")
        self.assertEqual(result, "skills")

    def test_detect_section_header_experience(self):
        result = self.parser._detect_section_header("WORK EXPERIENCE")
        self.assertEqual(result, "experience")

    def test_detect_section_header_none(self):
        result = self.parser._detect_section_header(
            "Just some random text that is very long and should not match any header"
        )
        self.assertIsNone(result)

    def test_split_sections_finds_skills(self):
        text = "SKILLS\nPython, Flask\n\nEDUCATION\nB.S. MIT"
        result = self.parser._split_into_sections(text)
        self.assertIn("skills", result)

    def test_normalise_text_collapses_blank_lines(self):
        result = self.parser._normalise_text("A\n\n\n\nB")
        self.assertNotIn("\n\n\n", result)


# =============================================================================
# TestResumeParserExtraction
# =============================================================================

class TestResumeParserExtraction(unittest.TestCase):

    def setUp(self):
        from services.resume_parser import ResumeParser
        self.parser = ResumeParser()

    def test_extract_skills_from_text(self):
        result = self.parser._extract_skills("Python Flask Docker", "Python, Flask, Docker")
        self.assertIn("Python", result)

    def test_extract_contact_email(self):
        contact = self.parser._extract_contact(
            "John Doe\njohn@example.com\n555-1234", None
        )
        self.assertEqual(contact["email"], "john@example.com")

    def test_extract_contact_phone(self):
        contact = self.parser._extract_contact(
            "John Doe\njohn@example.com\n(415) 555-1234", None
        )
        self.assertTrue(len(contact["phone"]) > 0)

    def test_extract_certifications_basic(self):
        result = self.parser._extract_certifications(
            "AWS Certified Solutions Architect\nGoogle Professional Cloud Developer"
        )
        self.assertTrue(len(result) > 0)

    def test_find_skills_in_text(self):
        result = self.parser._find_skills_in_text("I use Python and Flask for my projects")
        self.assertIn("Python", result)


# =============================================================================
# TestKeywordAnalyzer
# =============================================================================

class TestKeywordAnalyzer(unittest.TestCase):

    def setUp(self):
        from services.keyword_analyzer import KeywordAnalyzer
        self.analyzer = KeywordAnalyzer()

    def test_extract_keywords_returns_list(self):
        result = self.analyzer.extract_keywords(
            "Python developer with Flask and Docker experience"
        )
        self.assertIsInstance(result, list)

    def test_extract_keywords_finds_tech(self):
        result = self.analyzer.extract_keywords(
            "Python developer with Flask and Docker experience"
        )
        self.assertTrue(len(result) > 0)

    def test_detect_stuffing_flags_repetition(self):
        text = " ".join(["python"] * 8 + ["developer"] * 3)
        result = self.analyzer.detect_stuffing(text, ["python"])
        self.assertTrue(result["detected"])

    def test_detect_no_stuffing_normal(self):
        # Need enough words so that a single occurrence of "python" stays well
        # below the 2.5% density threshold (i.e. text must have > 40 words).
        long_text = (
            "We are looking for an experienced backend software engineer who has "
            "worked with multiple programming languages. The ideal candidate has "
            "strong fundamentals in computer science, including data structures, "
            "algorithms, and system design. You will collaborate with cross-functional "
            "teams, write clean maintainable code, participate in code reviews, and "
            "contribute to architectural decisions. We value communication skills, "
            "continuous learning, and a growth mindset. Prior experience with "
            "cloud platforms such as AWS, Azure, or GCP is a plus. The role also "
            "involves working with Python occasionally on internal tooling."
        )
        result = self.analyzer.detect_stuffing(long_text, ["python"])
        self.assertFalse(result["detected"])

    def test_analyze_returns_required_keys(self):
        result = self.analyzer.analyze(
            "Python Flask Docker",
            "Need Python developer with Flask"
        )
        for key in (
            "present_keywords",
            "missing_keywords",
            "keyword_score",
            "stuffing_detected",
            "keyword_density",
        ):
            self.assertIn(key, result)


# =============================================================================
# TestSkillAnalyzer
# =============================================================================

class TestSkillAnalyzer(unittest.TestCase):

    def setUp(self):
        from services.skill_analyzer import SkillAnalyzer
        self.analyzer = SkillAnalyzer()

    def _base_jd(self):
        return {
            "required_skills": [],
            "preferred_skills": [],
            "text": "",
            "keywords": [],
        }

    def test_classify_industry_returns_structure(self):
        result = self.analyzer.analyze(
            ["Python", "Flask", "Docker"],
            self._base_jd(),
            "",
        )
        self.assertIn("industry_result", result)
        self.assertIn("primary", result["industry_result"])

    def test_classify_data_science(self):
        jd = {
            "required_skills": [],
            "preferred_skills": [],
            "text": "data scientist role",
            "keywords": [],
        }
        result = self.analyzer.analyze(
            ["Python", "Pandas", "TensorFlow", "Machine Learning", "SQL"],
            jd,
            "data science machine learning pandas",
        )
        self.assertEqual(result["industry_result"]["primary"], "Data Science")

    def test_missing_skills_computed(self):
        jd = {
            "required_skills": ["Python", "Flask", "Kubernetes"],
            "preferred_skills": [],
            "text": "",
            "keywords": [],
        }
        result = self.analyzer.analyze(["Python", "Flask"], jd, "Python Flask")
        self.assertIn("Kubernetes", result["missing_skills"])

    def test_present_skills_computed(self):
        jd = {
            "required_skills": ["Python", "Flask", "Kubernetes"],
            "preferred_skills": [],
            "text": "",
            "keywords": [],
        }
        result = self.analyzer.analyze(["Python", "Flask"], jd, "Python Flask")
        self.assertIn("Python", result["present_skills"])


# =============================================================================
# TestATSScorer
# =============================================================================

class TestATSScorer(unittest.TestCase):

    def setUp(self):
        from services.ats_scorer import ATSScorer
        # ATSScorer will fall back to TF-IDF automatically if sentence-transformers
        # is unavailable — no patching needed.
        self.scorer = ATSScorer()

    @staticmethod
    def _make_resume_data():
        return {
            "text": (
                "Python developer with Flask Docker AWS PostgreSQL experience "
                "building REST APIs"
            ),
            "word_count": 150,
            "page_count": 1,
            "has_contact_info": True,
            "sections": {
                "skills": ["Python", "Flask", "Docker", "AWS", "PostgreSQL"],
                "education": [
                    {"degree": "B.S. CS", "institution": "MIT", "year": "2020"}
                ],
                "experience": [
                    {
                        "title": "Engineer",
                        "company": "Corp",
                        "description": "Built APIs with Flask and Docker",
                    }
                ],
                "projects": [
                    {
                        "name": "Project",
                        "technologies": ["Python"],
                        "description": "A project",
                    }
                ],
                "certifications": ["AWS Certified"],
                "contact": {"email": "a@b.com"},
                "summary": "Experienced Python developer",
            },
        }

    @staticmethod
    def _make_jd_data():
        return {
            "text": (
                "Need Python backend developer with Flask Docker PostgreSQL "
                "and AWS experience"
            ),
            "required_skills": ["Python", "Flask", "Docker", "PostgreSQL"],
            "preferred_skills": ["Kubernetes"],
            "keywords": ["python", "flask", "docker", "aws", "postgresql"],
            "job_title": "Backend Developer",
        }

    def test_score_returns_total_score(self):
        result = self.scorer.score(self._make_resume_data(), self._make_jd_data())
        total = result["total_score"]
        self.assertIsInstance(total, float)
        self.assertGreaterEqual(total, 0.0)
        self.assertLessEqual(total, 100.0)

    def test_score_returns_grade(self):
        result = self.scorer.score(self._make_resume_data(), self._make_jd_data())
        grade = result["grade"]
        self.assertIsInstance(grade, str)
        self.assertTrue(len(grade) > 0)

    def test_score_breakdown_has_all_factors(self):
        result = self.scorer.score(self._make_resume_data(), self._make_jd_data())
        breakdown = result["breakdown"]
        for key in (
            "keyword_match_score",
            "semantic_score",
            "section_completeness_score",
            "formatting_score",
            "skill_match_score",
        ):
            self.assertIn(key, breakdown)

    def test_compute_grade_values(self):
        # Thresholds: 93→A+, 87→A, 80→A-, 74→B+, 67→B, 60→B-, 54→C+,
        #             47→C, 40→C-, 33→D+, 25→D, else F
        self.assertEqual(self.scorer._compute_grade(95), "A+")
        self.assertEqual(self.scorer._compute_grade(87), "A")
        self.assertEqual(self.scorer._compute_grade(68), "B")
        self.assertEqual(self.scorer._compute_grade(55), "C+")
        self.assertEqual(self.scorer._compute_grade(30), "D")

    def test_completeness_score_full(self):
        sections = {
            "skills": ["Python"],
            "education": [{"degree": "BS"}],
            "experience": [{"title": "Eng"}],
            "projects": [{"name": "P"}],
            "certifications": ["AWS"],
        }
        result = self.scorer._score_section_completeness(sections)
        self.assertEqual(result["score"], 100.0)


# =============================================================================
# TestInterviewEngine
# =============================================================================

class TestInterviewEngine(unittest.TestCase):

    def setUp(self):
        from services.interview_engine import InterviewEngine

        self.resume_data = {
            "text": (
                "Experienced Python backend developer with Flask, Docker, AWS. "
                "Built REST APIs and microservices. AWS Certified."
            ),
            "word_count": 300,
            "page_count": 1,
            "has_contact_info": True,
            "sections": {
                "skills": ["Python", "Flask", "Docker"],
                "experience": [
                    {
                        "title": "Software Engineer",
                        "company": "TechCorp",
                        "description": (
                            "Designed and built RESTful APIs using Flask and Python. "
                            "Deployed services on AWS using Docker containers."
                        ),
                        "technologies": ["Python", "Flask", "Docker"],
                    }
                ],
                "projects": [
                    {
                        "name": "ResumeIQ",
                        "technologies": ["Python", "Flask"],
                        "description": "AI-powered resume analysis platform",
                    }
                ],
                "education": [
                    {
                        "degree": "B.S. Computer Science",
                        "institution": "MIT",
                        "year": "2020",
                    }
                ],
                "certifications": ["AWS Certified"],
                "contact": {
                    "name": "Jane Doe",
                    "email": "jane@example.com",
                },
            },
        }

        self.jd_data = {
            "text": (
                "Backend Engineer role requiring Python Flask Docker Kubernetes. "
                "You will build scalable APIs and deploy on cloud infrastructure."
            ),
            "required_skills": ["Python", "Flask", "Docker", "Kubernetes"],
            "preferred_skills": [],
            "keywords": ["python", "flask", "docker", "kubernetes"],
            "job_title": "Backend Engineer",
        }

        self.engine = InterviewEngine(self.resume_data, self.jd_data)

    def test_generate_technical_questions_is_list(self):
        result = self.engine.generate_technical_questions()
        self.assertIsInstance(result, list)

    def test_generate_hr_questions_is_list(self):
        result = self.engine.generate_hr_questions()
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)

    def test_generate_mock_test_has_tiers(self):
        mock = self.engine.generate_mock_test()
        self.assertIn("easy", mock)
        self.assertIn("medium", mock)
        self.assertIn("hard", mock)

    def test_study_plan_7_correct_length(self):
        plan = self.engine.generate_study_plan(7)
        self.assertIsInstance(plan, list)
        self.assertLessEqual(len(plan), 7)

    def test_readiness_score_in_range(self):
        result = self.engine.calculate_interview_readiness_score()
        score = result["readiness_score"]
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)

    def test_detect_role_returns_valid_role(self):
        role = self.engine._detect_role()
        valid_roles = {
            "software_engineer",
            "backend_developer",
            "data_scientist",
            "devops",
        }
        self.assertIn(role, valid_roles)


# =============================================================================
# TestFlaskRoutes
# =============================================================================

class TestFlaskRoutes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from app import create_app
        except ImportError as exc:
            raise unittest.SkipTest(f"Could not import create_app: {exc}")

        app = create_app("testing")
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        cls.client = app.test_client()
        cls.app = app

    def test_index_returns_200(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

    def test_dashboard_returns_200(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)

    def test_health_returns_ok(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "ok")

    def test_stats_returns_json(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("total_analyses", data)

    def test_resume_upload_no_file_returns_400(self):
        response = self.client.post("/api/resume/upload")
        self.assertEqual(response.status_code, 400)

    def test_resume_not_found_returns_404(self):
        response = self.client.get("/api/resume/nonexistent000")
        self.assertEqual(response.status_code, 404)

    def test_analysis_run_empty_body_returns_error(self):
        response = self.client.post(
            "/api/analysis/run",
            json={},
            content_type="application/json",
        )
        self.assertIn(response.status_code, [400, 422])

    def test_interview_list_returns_200(self):
        response = self.client.get("/api/interview/list")
        self.assertEqual(response.status_code, 200)


# =============================================================================
# Entry point
# =============================================================================

if __name__ == "__main__":
    unittest.main(verbosity=2)
