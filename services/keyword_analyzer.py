"""
keyword_analyzer.py — ResumeIQ keyword extraction, comparison, and stuffing detection service.
"""

import re
import logging
from collections import Counter

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Stop-word set
# ---------------------------------------------------------------------------

STOP_WORDS = {
    # Standard English stop words
    "a", "an", "the", "and", "or", "but", "if", "in", "on", "at", "to",
    "for", "of", "with", "by", "from", "as", "is", "was", "are", "were",
    "be", "been", "being", "have", "has", "had", "do", "does", "did",
    "will", "would", "could", "should", "may", "might", "shall", "can",
    "not", "no", "nor", "so", "yet", "both", "either", "neither",
    "each", "few", "more", "most", "other", "some", "such", "than",
    "too", "very", "just", "because", "as", "until", "while", "of",
    "through", "during", "before", "after", "above", "below", "between",
    "out", "off", "over", "under", "again", "further", "then", "once",
    "here", "there", "when", "where", "why", "how", "all", "both",
    "any", "same", "own", "into", "about", "up", "down", "i", "me",
    "my", "myself", "we", "our", "ours", "ourselves", "you", "your",
    "yours", "yourself", "yourselves", "he", "him", "his", "himself",
    "she", "her", "hers", "herself", "it", "its", "itself", "they",
    "them", "their", "theirs", "themselves", "what", "which", "who",
    "whom", "this", "that", "these", "those", "am", "s", "t", "d",
    "ll", "m", "re", "ve", "ain", "aren", "couldn", "didn", "doesn",
    "hadn", "hasn", "haven", "isn", "mightn", "mustn", "needn",
    "shan", "shouldn", "wasn", "weren", "won", "wouldn",
    "also", "within", "without", "across", "along", "following",
    "since", "however", "whether", "although", "though", "despite",
    "upon", "per", "etc", "ie", "eg", "vs", "via", "well", "get",
    "use", "used", "using", "new", "one", "two", "three", "four",
    "five", "six", "seven", "eight", "nine", "ten", "many", "much",
    "every", "even", "make", "made", "like", "need", "help",
    "provide", "including", "based", "ensure", "manage", "support",
    # Domain-specific stop words
    "experience", "years", "team", "strong", "excellent", "required",
    "responsibilities", "ability", "knowledge", "develop", "must",
    "looking", "ideal", "working", "candidate", "skills", "position",
    "role", "company", "please", "apply", "opportunity", "environment",
    "fast", "paced", "benefit", "salary", "bonus", "work", "job",
    "tasks", "duties",
}


class KeywordAnalyzer:
    """
    Extracts and compares keywords between a job description and a resume.
    Detects keyword stuffing and computes density metrics.
    """

    # Regex for valid tokens: letters, digits, +, #, -, .
    _TOKEN_RE = re.compile(r'[a-zA-Z][a-zA-Z0-9+#\-\.]{1,30}')
    # Allows version-suffixed tokens like Python3, ES6
    _TOKEN_WITH_VERSION_RE = re.compile(r'[a-zA-Z][a-zA-Z+#\-\.]*[0-9]*')

    # Stuffing thresholds
    _STUFF_COUNT_THRESHOLD = 5
    _STUFF_DENSITY_THRESHOLD = 0.025  # 2.5%
    _MAX_TOTAL_PENALTY = 25.0

    def analyze(
        self,
        resume_text: str,
        jd_text: str,
        existing_jd_keywords: list = None,
    ) -> dict:
        """
        Full keyword analysis comparing a resume against a job description.

        Args:
            resume_text: Plain text of the resume.
            jd_text: Plain text of the job description.
            existing_jd_keywords: Pre-extracted JD keywords (optional). When
                supplied the JD extraction step is skipped.

        Returns:
            Dictionary with keyword comparison results, density, stuffing info,
            top resume keywords, and word-cloud data.
        """
        if existing_jd_keywords:
            jd_keywords = existing_jd_keywords
        else:
            jd_keywords = self.extract_keywords(jd_text, top_n=40, include_bigrams=True)

        resume_keywords = self.extract_keywords(resume_text, top_n=40, include_bigrams=True)

        # Case-insensitive matching; preserve JD keyword casing in output
        resume_lower = resume_text.lower()
        present_keywords = []
        missing_keywords = []
        for kw in jd_keywords:
            pattern = self._boundary_pattern(kw)
            if re.search(pattern, resume_lower):
                present_keywords.append(kw)
            else:
                missing_keywords.append(kw)

        keyword_density = self.calculate_density(resume_text, jd_keywords)

        keyword_score = round(
            len(present_keywords) / max(1, len(jd_keywords)) * 100, 1
        )

        stuffing_result = self.detect_stuffing(resume_text, jd_keywords)

        top_resume_keywords = self._top_resume_keywords(resume_text, top_n=20)
        keyword_cloud_data = [
            {"text": item["keyword"], "value": item["count"]}
            for item in top_resume_keywords
        ]

        return {
            "jd_keywords": jd_keywords,
            "resume_keywords": resume_keywords,
            "present_keywords": present_keywords,
            "missing_keywords": missing_keywords,
            "keyword_density": keyword_density,
            "keyword_score": keyword_score,
            "stuffing_detected": stuffing_result["detected"],
            "stuffing_words": stuffing_result["stuffed_words"],
            "stuffing_penalty": stuffing_result["penalty"],
            "stuffing_details": stuffing_result["details"],
            "top_resume_keywords": top_resume_keywords,
            "keyword_cloud_data": keyword_cloud_data,
        }

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def extract_keywords(
        self,
        text: str,
        top_n: int = 40,
        include_bigrams: bool = True,
    ) -> list:
        """
        Extract the top-N keywords from *text* using frequency + position weighting.

        Algorithm:
        1. Tokenise with a permissive regex (allows +, #, -, .).
        2. Remove stop words.
        3. Compute weighted frequency with 1.5x boost for tokens in the first
           30% of the document.
        4. Optionally add high-frequency bigrams (≥ 2 occurrences).
        5. Return top-N tokens preserving the most-common original casing.
        """
        if not text:
            return []

        # All raw token matches with their start positions
        raw_matches = list(self._TOKEN_RE.finditer(text))
        total_chars = len(text)
        cutoff = int(total_chars * 0.30)

        # Build frequency map (lowercased) and casing tracker
        freq: dict[str, float] = {}
        casing_counter: dict[str, Counter] = {}

        for m in raw_matches:
            token_lower = m.group().lower()
            if token_lower in STOP_WORDS or len(token_lower) < 2:
                continue
            weight = 1.5 if m.start() <= cutoff else 1.0
            freq[token_lower] = freq.get(token_lower, 0.0) + weight
            if token_lower not in casing_counter:
                casing_counter[token_lower] = Counter()
            casing_counter[token_lower][m.group()] += 1

        # Bigrams
        bigram_freq: dict[str, int] = {}
        if include_bigrams:
            filtered_tokens = [
                m.group() for m in raw_matches
                if m.group().lower() not in STOP_WORDS and len(m.group()) >= 2
            ]
            for i in range(len(filtered_tokens) - 1):
                w1 = filtered_tokens[i].lower()
                w2 = filtered_tokens[i + 1].lower()
                if w1 not in STOP_WORDS and w2 not in STOP_WORDS:
                    bigram = f"{w1} {w2}"
                    bigram_freq[bigram] = bigram_freq.get(bigram, 0) + 1

            for bigram, count in bigram_freq.items():
                if count >= 2:
                    freq[bigram] = freq.get(bigram, 0.0) + float(count)

        # Sort by weighted frequency, descending
        sorted_tokens = sorted(freq.items(), key=lambda x: x[1], reverse=True)

        results = []
        for token_lower, _ in sorted_tokens[:top_n]:
            if " " in token_lower:
                # Bigram — title-case each word for output
                display = " ".join(w.capitalize() for w in token_lower.split())
            else:
                # Pick the most-common casing seen in the original text
                display = casing_counter[token_lower].most_common(1)[0][0]
            results.append(display)

        return results

    def calculate_density(self, text: str, keywords: list) -> dict:
        """
        Count occurrences of each keyword in *text*.

        Multi-word keywords use plain substring search (case-insensitive).
        Single-word keywords use word-boundary-aware matching.

        Returns:
            {keyword: count} mapping.
        """
        text_lower = text.lower()
        density = {}
        for kw in keywords:
            kw_lower = kw.lower()
            if " " in kw_lower:
                count = len(re.findall(re.escape(kw_lower), text_lower))
            else:
                pattern = rf'(?<![a-zA-Z0-9]){re.escape(kw_lower)}(?![a-zA-Z0-9])'
                count = len(re.findall(pattern, text_lower))
            density[kw] = count
        return density

    def detect_stuffing(self, text: str, keywords: list) -> dict:
        """
        Detect keyword stuffing in *text* for the provided *keywords*.

        Thresholds:
        - count > 5  OR
        - density (count / total_words) > 2.5%

        Penalty per keyword:
        - Count-based trigger: min(8.0, (count - 5) * 2.0)
        - Density-based only:  3.0

        Total penalty capped at 25.

        Returns a dict with detected, stuffed_words, penalty, and details.
        """
        total_words = max(1, len(text.split()))
        density_map = self.calculate_density(text, keywords)

        detected = False
        stuffed_words = []
        total_penalty = 0.0
        details = []

        for kw, count in density_map.items():
            density_pct = count / total_words

            count_trigger = count > self._STUFF_COUNT_THRESHOLD
            density_trigger = density_pct > self._STUFF_DENSITY_THRESHOLD

            if count_trigger or density_trigger:
                detected = True
                stuffed_words.append(kw)

                if count_trigger:
                    penalty = min(8.0, (count - self._STUFF_COUNT_THRESHOLD) * 2.0)
                    reason = f"Count ({count}) exceeds threshold of {self._STUFF_COUNT_THRESHOLD}"
                else:
                    penalty = 3.0
                    reason = (
                        f"Density ({density_pct * 100:.2f}%) exceeds threshold of "
                        f"{self._STUFF_DENSITY_THRESHOLD * 100:.1f}%"
                    )

                total_penalty += penalty
                details.append({
                    "keyword": kw,
                    "count": count,
                    "density_pct": round(density_pct * 100, 3),
                    "reason": reason,
                    "penalty": round(penalty, 2),
                })

        total_penalty = min(total_penalty, self._MAX_TOTAL_PENALTY)

        return {
            "detected": detected,
            "stuffed_words": stuffed_words,
            "penalty": round(total_penalty, 2),
            "details": details,
        }

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _top_resume_keywords(self, text: str, top_n: int = 20) -> list:
        """
        Compute the top-N most-frequent non-stop-word unigrams in *text*.

        Returns a list of dicts: [{keyword, count, density_pct}]
        """
        if not text:
            return []

        total_words = max(1, len(text.split()))
        raw_matches = list(self._TOKEN_RE.finditer(text))

        freq: dict[str, int] = {}
        casing_counter: dict[str, Counter] = {}

        for m in raw_matches:
            token_lower = m.group().lower()
            if token_lower in STOP_WORDS or len(token_lower) < 2:
                continue
            freq[token_lower] = freq.get(token_lower, 0) + 1
            if token_lower not in casing_counter:
                casing_counter[token_lower] = Counter()
            casing_counter[token_lower][m.group()] += 1

        sorted_tokens = sorted(freq.items(), key=lambda x: x[1], reverse=True)

        results = []
        for token_lower, count in sorted_tokens[:top_n]:
            display = casing_counter[token_lower].most_common(1)[0][0]
            results.append({
                "keyword": display,
                "count": count,
                "density_pct": round(count / total_words * 100, 3),
            })

        return results

    @staticmethod
    def _boundary_pattern(keyword: str) -> str:
        """
        Build a case-insensitive word-boundary-aware regex pattern.

        Uses look-around assertions compatible with multi-character keywords
        (including those containing special chars like C++, .NET).
        """
        escaped = re.escape(keyword.lower())
        return rf'(?<![a-zA-Z0-9]){escaped}(?![a-zA-Z0-9])'
