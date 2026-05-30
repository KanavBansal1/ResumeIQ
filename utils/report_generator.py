"""
PDF Report Generator for ResumeIQ.

Generates a professional 4-page A4 PDF using ReportLab containing:
  Page 1 – Executive summary: ATS gauge, score breakdown bar chart
  Page 2 – Detailed analysis: section scores, skill gap, keyword analysis
  Page 3 – Recommendations: improvements, risks, recruiter feedback
  Page 4 – Career readiness: interview score, strength heatmap, 7-day plan

Public API:
    gen       = ReportGenerator()
    file_path = gen.generate(analysis_data, output_dir="reports/")
"""

import math
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from reportlab.lib import colors
from reportlab.lib.colors import HexColor, Color
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, KeepTogether,
)
from reportlab.platypus.flowables import Flowable
from reportlab.graphics.shapes import Drawing, Rect, String

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Brand colour palette
# ─────────────────────────────────────────────────────────────────────────────
C_PRIMARY    = HexColor('#2563eb')
C_PRIMARY_LT = HexColor('#dbeafe')
C_SUCCESS    = HexColor('#16a34a')
C_SUCCESS_LT = HexColor('#dcfce7')
C_WARNING    = HexColor('#d97706')
C_WARNING_LT = HexColor('#fef3c7')
C_DANGER     = HexColor('#dc2626')
C_DANGER_LT  = HexColor('#fee2e2')
C_DARK       = HexColor('#1e293b')
C_GRAY       = HexColor('#64748b')
C_LIGHT      = HexColor('#f8fafc')
C_BORDER     = HexColor('#e2e8f0')
C_WHITE      = colors.white

# Score → colour gradient used for gauge zones and score badges
_GAUGE_ZONES = [
    (0,   40,  HexColor('#ef4444')),   # Poor
    (40,  60,  HexColor('#f97316')),   # Below average
    (60,  75,  HexColor('#eab308')),   # Average
    (75,  90,  HexColor('#22c55e')),   # Good
    (90,  101, HexColor('#16a34a')),   # Excellent
]

PAGE_W, PAGE_H = A4


# ─────────────────────────────────────────────────────────────────────────────
# Module-level helpers
# ─────────────────────────────────────────────────────────────────────────────

def _score_color(score: float) -> HexColor:
    for lo, hi, col in _GAUGE_ZONES:
        if lo <= score < hi:
            return col
    return HexColor('#16a34a')


def _score_bg(score: float) -> HexColor:
    if score >= 75:
        return C_SUCCESS_LT
    if score >= 60:
        HexColor('#fefce8')
    if score >= 40:
        return C_WARNING_LT
    return C_DANGER_LT


def _make_bar(score: float, width: float = 130, height: float = 10) -> Drawing:
    """Return a Drawing with a coloured progress bar (0–100)."""
    d = Drawing(width, height)
    # Track
    d.add(Rect(0, 0, width, height, fillColor=C_BORDER, strokeColor=None, rx=2, ry=2))
    # Fill
    fill_w = max(2, (score / 100.0) * width)
    d.add(Rect(0, 0, fill_w, height, fillColor=_score_color(score),
               strokeColor=None, rx=2, ry=2))
    return d


def _severity_color(severity: str):
    return {
        'HIGH': C_DANGER, 'MEDIUM': C_WARNING, 'LOW': C_PRIMARY,
    }.get(severity.upper(), C_GRAY)


def _severity_bg(severity: str):
    return {
        'HIGH': C_DANGER_LT, 'MEDIUM': C_WARNING_LT, 'LOW': C_PRIMARY_LT,
    }.get(severity.upper(), C_LIGHT)


# ─────────────────────────────────────────────────────────────────────────────
# Custom Flowables
# ─────────────────────────────────────────────────────────────────────────────

class ATSGauge(Flowable):
    """
    Semicircular gauge drawn directly on the ReportLab canvas.

    Colour zones (score → colour):
      0–40   red  |  40–60 orange  |  60–75 yellow  |  75–90 green  |  90–100 dark green

    The gauge spans 180° (left → right).  Needle and centred score text are
    overlaid after the coloured arcs.
    """

    def __init__(
        self,
        score:  float,
        grade:  str   = '',
        width:  float = 260,
        height: float = 155,
    ) -> None:
        super().__init__()
        self.score  = max(0.0, min(100.0, float(score)))
        self.grade  = grade
        self.width  = width
        self.height = height

    def wrap(self, *_):
        return self.width, self.height

    def draw(self) -> None:
        c     = self.canv
        cx    = self.width / 2
        cy    = 30          # y-coordinate of the gauge centre (base of semicircle)
        r_out = 100         # outer radius
        r_in  = 63          # inner radius (creates the donut ring)

        def _angle(s: float) -> float:
            """Map score 0–100 → angle 180°–0° (left → right)."""
            return 180.0 - (s / 100.0) * 180.0

        # ── Coloured zone arcs ────────────────────────────────────────────────
        for z_lo, z_hi, z_col in _GAUGE_ZONES:
            a_start = _angle(z_hi - 0.01)   # lower angle = rightward = higher score
            a_end   = _angle(z_lo)           # higher angle = leftward = lower score
            extent  = a_end - a_start        # always positive

            if extent <= 0:
                continue

            c.saveState()
            c.setFillColor(z_col)
            c.setStrokeColor(C_WHITE)
            c.setLineWidth(0.8)

            # Path: inner-start → outer-start → outer arc → outer-end →
            #        inner-end → inner arc back → close
            p = c.beginPath()

            rad_start = math.radians(a_start)
            p.moveTo(cx + r_in  * math.cos(rad_start),
                     cy + r_in  * math.sin(rad_start))
            p.lineTo(cx + r_out * math.cos(rad_start),
                     cy + r_out * math.sin(rad_start))

            p.arcTo(cx - r_out, cy - r_out, cx + r_out, cy + r_out,
                    a_start, extent)

            rad_end = math.radians(a_start + extent)
            p.lineTo(cx + r_in * math.cos(rad_end),
                     cy + r_in * math.sin(rad_end))

            p.arcTo(cx - r_in, cy - r_in, cx + r_in, cy + r_in,
                    a_start + extent, -extent)

            p.close()
            c.drawPath(p, fill=1, stroke=1)
            c.restoreState()

        # ── White inner disc (clean background for text) ──────────────────────
        c.saveState()
        c.setFillColor(C_WHITE)
        c.setStrokeColor(C_BORDER)
        c.setLineWidth(0.5)
        c.circle(cx, cy, r_in - 1, fill=1, stroke=1)
        c.restoreState()

        # ── Needle ────────────────────────────────────────────────────────────
        needle_angle = _angle(self.score)
        needle_rad   = math.radians(needle_angle)
        needle_len   = r_in - 10

        c.saveState()
        c.setStrokeColor(C_DARK)
        c.setLineWidth(2.5)
        c.line(cx, cy,
               cx + needle_len * math.cos(needle_rad),
               cy + needle_len * math.sin(needle_rad))
        # Pivot circle
        c.setFillColor(C_DARK)
        c.circle(cx, cy, 5, fill=1, stroke=0)
        c.restoreState()

        # ── Score + grade text ────────────────────────────────────────────────
        score_col = _score_color(self.score)
        c.saveState()

        c.setFont('Helvetica-Bold', 28)
        c.setFillColor(score_col)
        c.drawCentredString(cx, cy + 18, f'{self.score:.0f}')

        c.setFont('Helvetica', 10)
        c.setFillColor(C_GRAY)
        c.drawCentredString(cx, cy + 5, '/ 100')

        if self.grade:
            c.setFont('Helvetica-Bold', 12)
            c.setFillColor(score_col)
            c.drawCentredString(cx, cy - 10, f'Grade  {self.grade}')

        # Zone labels at gauge ends
        c.setFont('Helvetica', 8)
        c.setFillColor(C_GRAY)
        c.drawString(cx - r_out - 2, cy - 12, '0')
        c.drawCentredString(cx, cy + r_out + 8, '50')
        c.drawRightString(cx + r_out + 2, cy - 12, '100')

        c.restoreState()


class _ColoredCell(Flowable):
    """Full-width coloured rectangle with centred white text — used as table cell content."""

    def __init__(self, text: str, bg: Color, width: float = 60, height: float = 16) -> None:
        super().__init__()
        self.text   = text
        self.bg     = bg
        self.width  = width
        self.height = height

    def wrap(self, *_):
        return self.width, self.height

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        c.setFillColor(self.bg)
        c.roundRect(0, 0, self.width, self.height, 3, fill=1, stroke=0)
        c.setFillColor(C_WHITE)
        c.setFont('Helvetica-Bold', 8)
        c.drawCentredString(self.width / 2, 4, self.text)
        c.restoreState()


# ─────────────────────────────────────────────────────────────────────────────
# ReportGenerator
# ─────────────────────────────────────────────────────────────────────────────

class ReportGenerator:
    """
    Generates a professional multi-page ATS analysis PDF.

    Usage
    -----
    gen   = ReportGenerator()
    path  = gen.generate(analysis_data, output_dir="reports/")
    """

    # ── Init ──────────────────────────────────────────────────────────────────

    def __init__(self) -> None:
        self._st = self._build_styles()

    # ── Public API ────────────────────────────────────────────────────────────

    def generate(
        self,
        analysis_data: dict,
        output_dir: Union[str, Path] = "reports",
    ) -> str:
        """
        Build the PDF and save it to *output_dir*.

        Parameters
        ----------
        analysis_data : combined dict produced by the analysis pipeline
                        (accepts either nested format with ats_result/skill_result
                        or flat AnalysisResult.to_dict() output)
        output_dir    : folder where the PDF is saved (created if absent)

        Returns
        -------
        Absolute path of the generated file as str.
        """
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        stamp    = datetime.now().strftime('%Y%m%d_%H%M%S')
        aid      = (analysis_data.get('analysis_id') or analysis_data.get('id') or 'rpt')[:8]
        filename = f'ResumeIQ_Report_{aid}_{stamp}.pdf'
        path     = out / filename

        doc = SimpleDocTemplate(
            str(path),
            pagesize=A4,
            rightMargin=2 * cm,
            leftMargin=2 * cm,
            topMargin=2.8 * cm,
            bottomMargin=2 * cm,
            title='ResumeIQ — ATS Analysis Report',
            author='ResumeIQ',
            subject='Resume & ATS Analysis',
        )

        nd    = self._normalise(analysis_data)
        story = []

        story.extend(self._page_executive_summary(nd))
        story.append(PageBreak())
        story.extend(self._page_detailed_analysis(nd))
        story.append(PageBreak())
        story.extend(self._page_recommendations(nd))
        story.append(PageBreak())
        story.extend(self._page_career_readiness(nd))

        doc.build(
            story,
            onFirstPage=self._draw_page_chrome,
            onLaterPages=self._draw_page_chrome,
        )
        logger.info('PDF report saved: %s', path)
        return str(path)

    # ── Data normalisation ────────────────────────────────────────────────────

    @staticmethod
    def _normalise(raw: dict) -> dict:
        """
        Produce a consistent intermediate dict regardless of whether *raw*
        uses nested keys (ats_result / skill_result / …) or flat keys
        (ats_score / present_skills / …).
        """
        def _nested(key, flat_key=None, default=None):
            return raw.get(key) or (raw.get(flat_key) if flat_key else None) or default

        # ── ATS block ─────────────────────────────────────────────────────────
        ats_raw      = raw.get('ats_result') or {}
        breakdown    = ats_raw.get('breakdown')  or raw.get('ats_breakdown')  or {}
        section_sc   = ats_raw.get('section_scores') or raw.get('section_scores') or {}
        stuffing_raw = ats_raw.get('stuffing_result') or {}
        risks        = ats_raw.get('risks') or raw.get('risks') or []
        penalties    = ats_raw.get('penalties') or raw.get('penalties') or []

        ats_score    = float(ats_raw.get('total_score') or raw.get('ats_score') or 0)
        grade        = ats_raw.get('grade') or raw.get('ats_grade') or 'F'
        sem_score    = float(
            (ats_raw.get('semantic_result') or {}).get('score')
            or raw.get('semantic_score') or 0
        )
        keyword_sc   = float(raw.get('keyword_score') or 0)
        conf_score   = float(
            ats_raw.get('confidence_score') or raw.get('confidence_score') or 0
        )
        hire_prob    = float(
            ats_raw.get('hiring_probability') or raw.get('hiring_probability') or 0
        )
        stuffing = {
            'detected':     stuffing_raw.get('detected') or raw.get('stuffing_detected') or False,
            'penalty':      float(stuffing_raw.get('penalty') or raw.get('stuffing_penalty') or 0),
            'stuffed_words':stuffing_raw.get('stuffed_words') or raw.get('stuffing_words') or [],
        }

        # ── Skill block ───────────────────────────────────────────────────────
        sk_raw       = raw.get('skill_result') or {}
        ind_raw      = sk_raw.get('industry_result') or {}
        present_sk   = sk_raw.get('present_skills')  or raw.get('present_skills')  or []
        missing_sk   = sk_raw.get('missing_skills')  or raw.get('missing_skills')  or []
        rec_sk       = sk_raw.get('recommended_skills') or raw.get('recommended_skills') or []
        skill_match  = float(sk_raw.get('match_percentage') or raw.get('keyword_score') or 0)
        industry     = (ind_raw.get('primary') or raw.get('industry_detected') or '').strip()

        # ── Keyword block ─────────────────────────────────────────────────────
        kw_raw       = raw.get('keyword_result') or {}
        present_kw   = kw_raw.get('present_keywords') or raw.get('present_keywords') or []
        missing_kw   = kw_raw.get('missing_keywords') or raw.get('missing_keywords') or []
        kw_density   = kw_raw.get('keyword_density')  or raw.get('keyword_density')  or {}

        # ── Recommendations block ─────────────────────────────────────────────
        recs         = raw.get('recommendations') or {}
        improvements = (recs.get('improvements') or raw.get('readability_suggestions') or [])
        rec_fb       = (
            raw.get('recruiter_feedback')
            or recs.get('recruiter_feedback')
            or {}
        )
        why_score    = recs.get('why_score') or ''
        quick_wins   = recs.get('quick_wins') or []

        # ── Heatmap ───────────────────────────────────────────────────────────
        heatmap = (
            recs.get('strength_heatmap')
            or raw.get('strength_heatmap')
            or ats_raw.get('strength_heatmap')
            or {}
        )

        # ── Interview / readiness ─────────────────────────────────────────────
        int_data       = raw.get('interview_data') or {}
        readiness_data = int_data.get('readiness') or {}
        readiness_sc   = float(
            readiness_data.get('readiness_score')
            or raw.get('interview_readiness')
            or 0
        )
        study_plan_7 = (
            (int_data.get('study_plans') or {}).get('7_day')
            or int_data.get('study_plan_7')
            or []
        )

        return dict(
            # meta
            resume_filename = raw.get('resume_filename') or 'Resume.pdf',
            jd_title        = raw.get('jd_title') or (raw.get('jd_data') or {}).get('job_title') or '',
            generated_at    = datetime.now().strftime('%B %d, %Y  %H:%M'),
            # ATS
            ats_score    = ats_score,
            grade        = grade,
            sem_score    = sem_score,
            keyword_sc   = keyword_sc,
            conf_score   = conf_score,
            hire_prob    = hire_prob,
            breakdown    = breakdown,
            section_sc   = section_sc,
            stuffing     = stuffing,
            risks        = risks,
            penalties    = penalties,
            # skills
            present_sk   = present_sk,
            missing_sk   = missing_sk,
            rec_sk       = rec_sk,
            skill_match  = skill_match,
            industry     = industry,
            # keywords
            present_kw   = present_kw,
            missing_kw   = missing_kw,
            kw_density   = kw_density,
            # recs
            improvements = improvements,
            rec_fb       = rec_fb,
            why_score    = why_score,
            quick_wins   = quick_wins,
            # heatmap / readiness
            heatmap      = heatmap,
            readiness_sc = readiness_sc,
            study_plan_7 = study_plan_7,
        )

    # ── Page chrome (header + footer) ─────────────────────────────────────────

    def _draw_page_chrome(self, canvas, doc) -> None:
        canvas.saveState()
        # Header bar
        canvas.setFillColor(C_PRIMARY)
        canvas.rect(0, PAGE_H - 1.9 * cm, PAGE_W, 1.9 * cm, fill=1, stroke=0)
        canvas.setFillColor(C_WHITE)
        canvas.setFont('Helvetica-Bold', 13)
        canvas.drawString(2 * cm, PAGE_H - 1.35 * cm, 'ResumeIQ')
        canvas.setFont('Helvetica', 9)
        canvas.drawRightString(PAGE_W - 2 * cm, PAGE_H - 1.35 * cm, 'ATS Analysis Report')
        # Footer rule + text
        canvas.setStrokeColor(C_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(2 * cm, 1.6 * cm, PAGE_W - 2 * cm, 1.6 * cm)
        canvas.setFillColor(C_GRAY)
        canvas.setFont('Helvetica', 7.5)
        canvas.drawString(2 * cm, 1.1 * cm,
                          f'Generated by ResumeIQ  ·  {datetime.now().strftime("%B %d, %Y")}')
        canvas.drawRightString(PAGE_W - 2 * cm, 1.1 * cm, f'Page {doc.page}')
        canvas.restoreState()

    # ── Page 1: Executive Summary ─────────────────────────────────────────────

    def _page_executive_summary(self, d: dict) -> list:
        st    = self._st
        story = []

        # ── Title block ───────────────────────────────────────────────────────
        story.append(Paragraph('ATS Analysis Report', st['title']))
        story.append(Spacer(1, 0.15 * cm))
        story.append(Paragraph(d['resume_filename'], st['subtitle']))
        if d['jd_title']:
            story.append(Paragraph(f'Target Role: {d["jd_title"]}', st['meta']))
        story.append(Paragraph(d['generated_at'], st['meta']))
        story.append(Spacer(1, 0.3 * cm))
        story.append(HRFlowable(width='100%', thickness=1, color=C_BORDER))
        story.append(Spacer(1, 0.3 * cm))

        # ── Gauge + key metrics side-by-side ──────────────────────────────────
        gauge = ATSGauge(d['ats_score'], d['grade'], width=230, height=150)

        def _val_row(label, value, bold=False):
            fn = 'Helvetica-Bold' if bold else 'Helvetica'
            return [
                Paragraph(f'<font name="{fn}" size="9">{label}</font>', st['cell_left']),
                Paragraph(f'<font name="{fn}" size="9">{value}</font>', st['cell_center']),
            ]

        bk = d['breakdown']
        metrics = Table(
            [
                [Paragraph('<b>Metric</b>', st['th']),
                 Paragraph('<b>Score</b>', st['th_c'])],
                _val_row('ATS Score',        f'{d["ats_score"]:.0f} / 100', bold=True),
                _val_row('Grade',            d['grade'],                    bold=True),
                _val_row('Semantic Match',   f'{d["sem_score"]:.0f} / 100'),
                _val_row('Keyword Coverage', f'{bk.get("keyword_match_score",0):.0f} / 100'),
                _val_row('Skill Match',      f'{d["skill_match"]:.0f} %'),
                _val_row('Confidence',       f'{d["conf_score"]:.0f} %'),
                _val_row('Hire Probability', f'{d["hire_prob"]:.0f} %'),
            ],
            colWidths=[4.0 * cm, 2.5 * cm],
        )
        metrics.setStyle(self._base_table_style())
        metrics.setStyle(TableStyle([
            ('BACKGROUND', (0, 1), (-1, 1), _score_bg(d['ats_score'])),
            ('FONTNAME',   (0, 1), (-1, 1), 'Helvetica-Bold'),
        ]))

        layout = Table([[gauge, metrics]], colWidths=[8.5 * cm, 7.5 * cm])
        layout.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN',  (0, 0), (0, 0),  'CENTER'),
            ('LEFTPADDING',  (1, 0), (1, 0), 10),
        ]))
        story.append(layout)
        story.append(Spacer(1, 0.5 * cm))

        # ── Score breakdown bar chart ─────────────────────────────────────────
        story.append(self._h2('Score Breakdown'))
        story.append(Spacer(1, 0.15 * cm))

        factors = [
            ('Semantic Similarity',  bk.get('semantic_score',             0), 30),
            ('Keyword Match',        bk.get('keyword_match_score',        0), 25),
            ('Section Completeness', bk.get('section_completeness_score', 0), 20),
            ('Skill Match',          bk.get('skill_match_score',          0), 15),
            ('Formatting',           bk.get('formatting_score',           0), 10),
        ]

        bar_rows = [[
            Paragraph('<b>Factor</b>',    st['th']),
            Paragraph('<b>Wt.</b>',       st['th_c']),
            Paragraph('<b>Score</b>',     st['th_c']),
            Paragraph('<b>Progress</b>',  st['th']),
        ]]
        for name, score, weight in factors:
            bar_rows.append([
                Paragraph(name, st['cell_left']),
                Paragraph(f'{weight}%', st['cell_center']),
                Paragraph(
                    f'<font color="{_score_color(score).hexval()}">'
                    f'<b>{score:.0f}</b></font>',
                    st['cell_center'],
                ),
                _make_bar(score, width=130, height=9),
            ])

        bar_tbl = Table(bar_rows, colWidths=[5.0 * cm, 1.3 * cm, 1.5 * cm, 4.5 * cm])
        bar_tbl.setStyle(self._base_table_style())
        story.append(bar_tbl)

        # ── Stuffing / penalty alert ───────────────────────────────────────────
        if d['stuffing']['detected']:
            story.append(Spacer(1, 0.35 * cm))
            kws = ', '.join(d['stuffing']['stuffed_words'][:5])
            story.append(Paragraph(
                f'⚠  <b>Keyword stuffing detected</b> — '
                f'"{kws}" repeated excessively.  '
                f'Score deducted: <b>−{d["stuffing"]["penalty"]:.0f} pts</b>.',
                st['alert'],
            ))

        if d['industry']:
            story.append(Spacer(1, 0.2 * cm))
            story.append(Paragraph(
                f'🏭  Detected industry: <b>{d["industry"]}</b>',
                st['info'],
            ))

        return story

    # ── Page 2: Detailed Analysis ─────────────────────────────────────────────

    def _page_detailed_analysis(self, d: dict) -> list:
        st    = self._st
        story = []

        story.append(self._h1('Detailed Analysis'))
        story.append(Spacer(1, 0.2 * cm))

        # ── Section scores table ──────────────────────────────────────────────
        story.append(self._h2('Section Scores'))
        story.append(Spacer(1, 0.1 * cm))

        sec_rows = [[
            Paragraph('<b>Section</b>',  st['th']),
            Paragraph('<b>Score</b>',    st['th_c']),
            Paragraph('<b>Level</b>',    st['th_c']),
            Paragraph('<b>Progress</b>', st['th']),
        ]]
        section_label = {
            'skills': 'Skills', 'education': 'Education',
            'experience': 'Experience', 'projects': 'Projects',
            'certifications': 'Certifications',
        }

        # Also include heatmap extended sections (keywords, formatting, semantic_fit)
        hmap_extra = {
            'keywords':     ('Keyword Coverage', d.get('keyword_sc', 0)),
            'formatting':   ('Formatting',       (d.get('breakdown') or {}).get('formatting_score', 0)),
            'semantic_fit': ('Semantic Fit',     d.get('sem_score', 0)),
        }

        all_sections = {}
        for k, v in (d['section_sc'] or {}).items():
            all_sections[k] = (section_label.get(k, k.title()), float(v) if isinstance(v, (int, float)) else 0)
        for k, (label, score) in hmap_extra.items():
            if k not in all_sections:
                all_sections[k] = (label, float(score))

        for sec_key, (label, score) in all_sections.items():
            level = ('Excellent' if score >= 80 else 'Good' if score >= 60
                     else 'Moderate' if score >= 40 else 'Weak' if score > 0 else 'Missing')
            lvl_color = (_score_color(score) if score > 0 else C_GRAY)
            sec_rows.append([
                Paragraph(label, st['cell_left']),
                Paragraph(
                    f'<font color="{lvl_color.hexval()}"><b>{score:.0f}</b></font>',
                    st['cell_center'],
                ),
                Paragraph(
                    f'<font color="{lvl_color.hexval()}">{level}</font>',
                    st['cell_center'],
                ),
                _make_bar(score, width=130, height=9),
            ])

        if len(sec_rows) == 1:
            sec_rows.append([Paragraph('No section data available.', st['cell_left']),
                              '', '', ''])

        sec_tbl = Table(sec_rows, colWidths=[4.2 * cm, 1.8 * cm, 2.0 * cm, 4.3 * cm])
        sec_tbl.setStyle(self._base_table_style())
        story.append(sec_tbl)
        story.append(Spacer(1, 0.5 * cm))

        # ── Skill gap analysis ────────────────────────────────────────────────
        story.append(self._h2('Skill Gap Analysis'))
        story.append(Spacer(1, 0.1 * cm))

        present_sk = d['present_sk'][:18]
        missing_sk = d['missing_sk'][:18]
        max_rows   = max(len(present_sk), len(missing_sk), 1)

        skill_rows = [[
            Paragraph('✓  Skills Present', st['th_green']),
            Paragraph('✗  Missing Skills', st['th_red']),
        ]]
        for i in range(max_rows):
            left  = Paragraph(f'• {present_sk[i]}', st['cell_good']) if i < len(present_sk) else Paragraph('', st['cell_left'])
            right = Paragraph(f'• {missing_sk[i]}', st['cell_bad'])  if i < len(missing_sk) else Paragraph('', st['cell_left'])
            skill_rows.append([left, right])

        sk_tbl = Table(skill_rows, colWidths=[8.0 * cm, 8.0 * cm])
        sk_tbl.setStyle(TableStyle([
            ('BACKGROUND',   (0, 0), (0, 0), C_SUCCESS),
            ('BACKGROUND',   (1, 0), (1, 0), C_DANGER),
            ('TEXTCOLOR',    (0, 0), (-1, 0), C_WHITE),
            ('FONTNAME',     (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE',     (0, 0), (-1, -1), 9),
            ('ROWBACKGROUNDS',(0, 1), (-1, -1), [C_WHITE, C_LIGHT]),
            ('VALIGN',       (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID',         (0, 0), (-1, -1), 0.5, C_BORDER),
            ('TOPPADDING',   (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING',(0, 0), (-1, -1), 4),
            ('LEFTPADDING',  (0, 0), (-1, -1), 8),
        ]))
        story.append(sk_tbl)
        story.append(Spacer(1, 0.5 * cm))

        # ── Keyword analysis ──────────────────────────────────────────────────
        story.append(self._h2('Keyword Analysis'))
        story.append(Spacer(1, 0.1 * cm))

        pk  = d['present_kw'][:16]
        mk  = d['missing_kw'][:16]
        kwd = d['kw_density']
        mr  = max(len(pk), len(mk), 1)

        kw_rows = [[
            Paragraph('Found in Resume', st['th_green']),
            Paragraph('Frequency',       st['th_c']),
            Paragraph('Missing Keywords',st['th_red']),
        ]]
        for i in range(mr):
            kw_p    = pk[i] if i < len(pk) else ''
            freq    = kwd.get(kw_p, 0) if kw_p else ''
            kw_m    = mk[i] if i < len(mk) else ''
            kw_rows.append([
                Paragraph(f'• {kw_p}', st['cell_good']) if kw_p else Paragraph('', st['cell_left']),
                Paragraph(str(freq), st['cell_center']) if freq else Paragraph('', st['cell_center']),
                Paragraph(f'• {kw_m}', st['cell_bad'])  if kw_m else Paragraph('', st['cell_left']),
            ])

        kw_tbl = Table(kw_rows, colWidths=[5.8 * cm, 2.0 * cm, 5.8 * cm])
        kw_tbl.setStyle(TableStyle([
            ('BACKGROUND',   (0, 0), (0, 0), C_SUCCESS),
            ('BACKGROUND',   (1, 0), (1, 0), C_GRAY),
            ('BACKGROUND',   (2, 0), (2, 0), C_DANGER),
            ('TEXTCOLOR',    (0, 0), (-1, 0), C_WHITE),
            ('FONTNAME',     (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE',     (0, 0), (-1, -1), 9),
            ('ROWBACKGROUNDS',(0, 1), (-1, -1), [C_WHITE, C_LIGHT]),
            ('VALIGN',       (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID',         (0, 0), (-1, -1), 0.5, C_BORDER),
            ('ALIGN',        (1, 0), (1, -1), 'CENTER'),
            ('TOPPADDING',   (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING',(0, 0), (-1, -1), 4),
            ('LEFTPADDING',  (0, 0), (-1, -1), 8),
        ]))
        story.append(kw_tbl)

        return story

    # ── Page 3: Recommendations & Recruiter Feedback ──────────────────────────

    def _page_recommendations(self, d: dict) -> list:
        st    = self._st
        story = []

        story.append(self._h1('Recommendations & Feedback'))
        story.append(Spacer(1, 0.2 * cm))

        # ── Why score ─────────────────────────────────────────────────────────
        if d['why_score']:
            story.append(self._h2('Score Explanation'))
            story.append(Spacer(1, 0.1 * cm))
            story.append(Paragraph(d['why_score'], st['body']))
            story.append(Spacer(1, 0.35 * cm))

        # ── Improvements ──────────────────────────────────────────────────────
        story.append(self._h2('Improvement Recommendations'))
        story.append(Spacer(1, 0.1 * cm))

        improvements = d['improvements']
        if improvements:
            imp_rows = [[
                Paragraph('#',          st['th_c']),
                Paragraph('Action',     st['th']),
                Paragraph('Impact',     st['th_c']),
                Paragraph('Time',       st['th_c']),
            ]]
            priority_bg = {1: C_DANGER_LT, 2: C_WARNING_LT, 3: C_PRIMARY_LT, 4: C_LIGHT}
            for idx, imp in enumerate(improvements[:12], start=1):
                pri = imp.get('priority', 3)
                imp_rows.append([
                    Paragraph(str(idx), st['cell_center']),
                    Paragraph(imp.get('action', ''), st['cell_left']),
                    Paragraph(imp.get('impact', '—'), st['cell_center']),
                    Paragraph(imp.get('estimated_time', '—'), st['cell_center']),
                ])

            imp_tbl = Table(imp_rows, colWidths=[0.8 * cm, 9.0 * cm, 2.0 * cm, 2.5 * cm])
            imp_tbl.setStyle(self._base_table_style())
            # Colour rows by priority
            for idx, imp in enumerate(improvements[:12], start=1):
                pri = imp.get('priority', 3)
                bg  = priority_bg.get(pri, C_LIGHT)
                imp_tbl.setStyle(TableStyle([('BACKGROUND', (0, idx), (-1, idx), bg)]))
            story.append(imp_tbl)
        else:
            story.append(Paragraph('No specific improvements identified.', st['body']))

        story.append(Spacer(1, 0.4 * cm))

        # ── Quick wins ────────────────────────────────────────────────────────
        if d['quick_wins']:
            story.append(self._h2('Quick Wins  (< 15 min each)'))
            story.append(Spacer(1, 0.1 * cm))
            for qw in d['quick_wins'][:6]:
                story.append(Paragraph(f'⚡  {qw}', st['quick_win']))
            story.append(Spacer(1, 0.35 * cm))

        # ── Risks ─────────────────────────────────────────────────────────────
        risks = d['risks']
        if risks:
            story.append(self._h2('ATS Risk Factors'))
            story.append(Spacer(1, 0.1 * cm))
            risk_rows = [[
                Paragraph('Severity', st['th_c']),
                Paragraph('Risk',     st['th']),
                Paragraph('Suggestion', st['th']),
            ]]
            for risk in risks[:10]:
                sev  = risk.get('severity', 'LOW')
                sev_col = _severity_color(sev)
                risk_rows.append([
                    Paragraph(
                        f'<font color="{sev_col.hexval()}"><b>{sev}</b></font>',
                        st['cell_center'],
                    ),
                    Paragraph(risk.get('risk', ''), st['cell_left']),
                    Paragraph(risk.get('suggestion', ''), st['cell_left']),
                ])

            risk_tbl = Table(risk_rows, colWidths=[1.8 * cm, 6.0 * cm, 6.0 * cm])
            risk_tbl.setStyle(self._base_table_style())
            for i, risk in enumerate(risks[:10], start=1):
                sev = risk.get('severity', 'LOW')
                risk_tbl.setStyle(TableStyle([
                    ('BACKGROUND', (0, i), (-1, i), _severity_bg(sev)),
                ]))
            story.append(risk_tbl)
            story.append(Spacer(1, 0.4 * cm))

        # ── Recruiter feedback ────────────────────────────────────────────────
        fb = d['rec_fb']
        if fb:
            story.append(self._h2('Recruiter Simulation Feedback'))
            story.append(Spacer(1, 0.1 * cm))

            if fb.get('overall_impression'):
                story.append(Paragraph(
                    f'<i>"{fb["overall_impression"]}"</i>',
                    st['quote'],
                ))
                story.append(Spacer(1, 0.2 * cm))

            # Strengths + Concerns side-by-side
            strengths = fb.get('strengths', [])[:5]
            concerns  = fb.get('concerns',  [])[:5]
            max_fb    = max(len(strengths), len(concerns), 1)

            fb_rows = [[
                Paragraph('💪  Strengths', st['th_green']),
                Paragraph('⚠  Concerns',  st['th_red']),
            ]]
            for i in range(max_fb):
                l = Paragraph(f'• {strengths[i]}', st['cell_good']) if i < len(strengths) else Paragraph('', st['cell_left'])
                r = Paragraph(f'• {concerns[i]}',  st['cell_bad'])  if i < len(concerns)  else Paragraph('', st['cell_left'])
                fb_rows.append([l, r])

            fb_tbl = Table(fb_rows, colWidths=[8.0 * cm, 8.0 * cm])
            fb_tbl.setStyle(TableStyle([
                ('BACKGROUND',    (0, 0), (0, 0), C_SUCCESS),
                ('BACKGROUND',    (1, 0), (1, 0), C_DANGER),
                ('TEXTCOLOR',     (0, 0), (-1, 0), C_WHITE),
                ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE',      (0, 0), (-1, -1), 9),
                ('ROWBACKGROUNDS',(0, 1), (-1, -1), [C_WHITE, C_LIGHT]),
                ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID',          (0, 0), (-1, -1), 0.5, C_BORDER),
                ('TOPPADDING',    (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ('LEFTPADDING',   (0, 0), (-1, -1), 8),
            ]))
            story.append(fb_tbl)
            story.append(Spacer(1, 0.2 * cm))

            rec    = fb.get('recommendation', '')
            hire_l = fb.get('hire_likelihood', '')
            if rec:
                rec_col = (C_SUCCESS if 'yes' in rec.lower()
                           else C_DANGER if 'no' in rec.lower() else C_WARNING)
                story.append(Paragraph(
                    f'Recruiter recommendation: '
                    f'<font color="{rec_col.hexval()}"><b>{rec}</b></font>'
                    + (f'  ·  {hire_l}' if hire_l else ''),
                    st['body_bold'],
                ))

        return story

    # ── Page 4: Career Readiness ──────────────────────────────────────────────

    def _page_career_readiness(self, d: dict) -> list:
        st    = self._st
        story = []

        story.append(self._h1('Career Readiness'))
        story.append(Spacer(1, 0.2 * cm))

        # ── Readiness score banner ────────────────────────────────────────────
        rs     = d['readiness_sc']
        rs_col = _score_color(rs)
        story.append(KeepTogether([
            Paragraph(
                f'Interview Readiness Score: '
                f'<font color="{rs_col.hexval()}" size="18"><b>{rs:.0f} / 100</b></font>',
                st['readiness_banner'],
            ),
            Spacer(1, 0.1 * cm),
            _make_bar(rs, width=480, height=14),
            Spacer(1, 0.1 * cm),
            Paragraph(
                f'Hiring probability estimate: '
                f'<font color="{_score_color(d["hire_prob"]).hexval()}">'
                f'<b>{d["hire_prob"]:.0f}%</b></font>',
                st['meta'],
            ),
        ]))
        story.append(Spacer(1, 0.45 * cm))

        # ── Strength heatmap ──────────────────────────────────────────────────
        hmap = d['heatmap']
        if hmap:
            story.append(self._h2('Resume Strength Heatmap'))
            story.append(Spacer(1, 0.1 * cm))

            hm_rows = [[
                Paragraph('<b>Dimension</b>', st['th']),
                Paragraph('<b>Score</b>',     st['th_c']),
                Paragraph('<b>Level</b>',     st['th_c']),
                Paragraph('<b>Bar</b>',       st['th']),
            ]]
            for dim, val in hmap.items():
                if isinstance(val, dict):
                    score = float(val.get('score', 0))
                    level = val.get('level', '')
                    label = val.get('label', '')
                else:
                    score = float(val) if isinstance(val, (int, float)) else 0
                    level = ''
                    label = ''

                lvl_col = _score_color(score) if score > 0 else C_GRAY
                hm_rows.append([
                    Paragraph(dim.replace('_', ' ').title(), st['cell_left']),
                    Paragraph(
                        f'<font color="{lvl_col.hexval()}"><b>{score:.0f}</b></font>',
                        st['cell_center'],
                    ),
                    Paragraph(level.title() if level else '—', st['cell_center']),
                    _make_bar(score, width=120, height=9),
                ])

            hm_tbl = Table(hm_rows, colWidths=[3.8 * cm, 1.8 * cm, 2.2 * cm, 4.5 * cm])
            hm_tbl.setStyle(self._base_table_style())
            story.append(hm_tbl)
            story.append(Spacer(1, 0.45 * cm))

        # ── Recommended skills ────────────────────────────────────────────────
        rec_sk = d['rec_sk']
        if rec_sk:
            story.append(self._h2('Recommended Skills to Learn'))
            story.append(Spacer(1, 0.1 * cm))
            rs_rows = [[
                Paragraph('Priority', st['th_c']),
                Paragraph('Skill',    st['th']),
                Paragraph('Reason',   st['th']),
                Paragraph('Resource', st['th']),
            ]]
            pri_label = {3: 'HIGH', 2: 'MEDIUM', 1: 'LOW'}
            for sk in rec_sk[:10]:
                pri = sk.get('priority', 1) if isinstance(sk, dict) else 1
                sn  = sk.get('skill', str(sk)) if isinstance(sk, dict) else str(sk)
                reason  = sk.get('reason', '')   if isinstance(sk, dict) else ''
                resource= sk.get('learning_resource', '') if isinstance(sk, dict) else ''
                p_lbl   = pri_label.get(pri, 'LOW')
                p_col   = _severity_color(
                    'HIGH' if pri == 3 else 'MEDIUM' if pri == 2 else 'LOW'
                )
                rs_rows.append([
                    Paragraph(
                        f'<font color="{p_col.hexval()}"><b>{p_lbl}</b></font>',
                        st['cell_center'],
                    ),
                    Paragraph(sn, st['cell_left']),
                    Paragraph(reason[:60],   st['cell_left']),
                    Paragraph(resource[:50], st['cell_left']),
                ])

            rs_tbl = Table(rs_rows, colWidths=[1.8 * cm, 3.0 * cm, 5.0 * cm, 4.5 * cm])
            rs_tbl.setStyle(self._base_table_style())
            story.append(rs_tbl)
            story.append(Spacer(1, 0.45 * cm))

        # ── 7-day study plan ──────────────────────────────────────────────────
        plan = d['study_plan_7']
        if plan:
            story.append(self._h2('7-Day Personalised Study Plan'))
            story.append(Spacer(1, 0.1 * cm))

            plan_rows = [[
                Paragraph('Day',     st['th_c']),
                Paragraph('Theme',   st['th']),
                Paragraph('Focus',   st['th']),
                Paragraph('Morning Task', st['th']),
                Paragraph('Tip',     st['th']),
            ]]
            for entry in plan[:7]:
                day   = str(entry.get('day', ''))
                theme = entry.get('theme', entry.get('week', ''))
                focus = entry.get('focus_skill', '')
                tasks = entry.get('tasks', [])
                morning_task = tasks[0].get('activity', '') if tasks else entry.get('daily_goal', '')
                tip   = entry.get('tip', '')
                plan_rows.append([
                    Paragraph(day,          st['cell_center']),
                    Paragraph(theme[:35],   st['cell_left']),
                    Paragraph(focus[:25],   st['cell_left']),
                    Paragraph(morning_task[:50], st['cell_left']),
                    Paragraph(tip[:60],     st['cell_left']),
                ])

            plan_tbl = Table(
                plan_rows,
                colWidths=[0.8 * cm, 3.5 * cm, 2.5 * cm, 4.0 * cm, 4.5 * cm],
            )
            plan_tbl.setStyle(self._base_table_style())
            story.append(plan_tbl)
        else:
            story.append(Paragraph(
                'Run the Interview Engine to generate a personalised study plan.',
                st['body'],
            ))

        story.append(Spacer(1, 0.5 * cm))
        story.append(HRFlowable(width='100%', thickness=0.5, color=C_BORDER))
        story.append(Spacer(1, 0.2 * cm))
        story.append(Paragraph(
            'This report was generated automatically by <b>ResumeIQ</b>. '
            'Scores are indicative and should be used alongside human judgement.',
            st['footer_note'],
        ))

        return story

    # ── Style factory ─────────────────────────────────────────────────────────

    def _build_styles(self) -> dict:
        base = getSampleStyleSheet()

        def _ps(name, parent='Normal', **kw) -> ParagraphStyle:
            return ParagraphStyle(name, parent=base[parent], **kw)

        return {
            'title': _ps('riq_title', 'Normal',
                         fontSize=22, fontName='Helvetica-Bold',
                         textColor=C_DARK, spaceAfter=4, leading=26),
            'subtitle': _ps('riq_subtitle', 'Normal',
                            fontSize=13, fontName='Helvetica',
                            textColor=C_GRAY, spaceAfter=2),
            'meta': _ps('riq_meta', 'Normal',
                        fontSize=9, textColor=C_GRAY, spaceAfter=1),
            'h1': _ps('riq_h1', 'Normal',
                      fontSize=15, fontName='Helvetica-Bold',
                      textColor=C_PRIMARY, spaceBefore=6, spaceAfter=4),
            'h2': _ps('riq_h2', 'Normal',
                      fontSize=11, fontName='Helvetica-Bold',
                      textColor=C_DARK, spaceBefore=4, spaceAfter=2),
            'body': _ps('riq_body', 'Normal',
                        fontSize=9, textColor=C_DARK, leading=13, spaceAfter=3),
            'body_bold': _ps('riq_body_bold', 'Normal',
                             fontSize=9, fontName='Helvetica-Bold',
                             textColor=C_DARK, spaceAfter=3),
            'alert': _ps('riq_alert', 'Normal',
                         fontSize=9, textColor=C_DANGER,
                         backColor=C_DANGER_LT, borderPadding=6, spaceAfter=4),
            'info': _ps('riq_info', 'Normal',
                        fontSize=9, textColor=C_PRIMARY,
                        backColor=C_PRIMARY_LT, borderPadding=6, spaceAfter=4),
            'quote': _ps('riq_quote', 'Normal',
                         fontSize=9, textColor=C_GRAY, leftIndent=12, leading=14,
                         borderPadding=(4, 4, 4, 12), spaceAfter=4),
            'quick_win': _ps('riq_qw', 'Normal',
                             fontSize=9, textColor=C_SUCCESS,
                             fontName='Helvetica-Bold', spaceAfter=3),
            'readiness_banner': _ps('riq_rb', 'Normal',
                                    fontSize=12, fontName='Helvetica-Bold',
                                    textColor=C_DARK, spaceAfter=4),
            'footer_note': _ps('riq_fn', 'Normal',
                               fontSize=7.5, textColor=C_GRAY,
                               alignment=TA_CENTER, spaceAfter=4),
            # Table cells
            'th':         _ps('riq_th',  'Normal', fontSize=9, fontName='Helvetica-Bold', textColor=C_WHITE),
            'th_c':       _ps('riq_thc', 'Normal', fontSize=9, fontName='Helvetica-Bold', textColor=C_WHITE, alignment=TA_CENTER),
            'th_green':   _ps('riq_thg', 'Normal', fontSize=9, fontName='Helvetica-Bold', textColor=C_WHITE),
            'th_red':     _ps('riq_thr', 'Normal', fontSize=9, fontName='Helvetica-Bold', textColor=C_WHITE),
            'cell_left':  _ps('riq_cl',  'Normal', fontSize=9, textColor=C_DARK),
            'cell_center':_ps('riq_cc',  'Normal', fontSize=9, textColor=C_DARK, alignment=TA_CENTER),
            'cell_good':  _ps('riq_cg',  'Normal', fontSize=9, textColor=C_SUCCESS),
            'cell_bad':   _ps('riq_cb',  'Normal', fontSize=9, textColor=C_DANGER),
        }

    # ── Table style helper ────────────────────────────────────────────────────

    def _base_table_style(self) -> TableStyle:
        return TableStyle([
            ('BACKGROUND',    (0, 0), (-1, 0), C_PRIMARY),
            ('TEXTCOLOR',     (0, 0), (-1, 0), C_WHITE),
            ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE',      (0, 0), (-1, 0), 9),
            ('FONTNAME',      (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE',      (0, 1), (-1, -1), 9),
            ('ROWBACKGROUNDS',(0, 1), (-1, -1), [C_WHITE, C_LIGHT]),
            ('GRID',          (0, 0), (-1, -1), 0.5, C_BORDER),
            ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING',    (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('LEFTPADDING',   (0, 0), (-1, -1), 8),
            ('RIGHTPADDING',  (0, 0), (-1, -1), 8),
        ])

    # ── Section heading shortcuts ─────────────────────────────────────────────

    def _h1(self, text: str) -> Paragraph:
        return Paragraph(text, self._st['h1'])

    def _h2(self, text: str) -> Paragraph:
        return Paragraph(text, self._st['h2'])
