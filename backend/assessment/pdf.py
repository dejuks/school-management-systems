"""Report cards and transcripts. Amharic names print with the bundled Noto Ethiopic font."""
import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from academics.models import School
from attendance.views import attendance_counts
from config.ethiopian import format_date

from .engine import band_for, scale_for
from .models import AnnualResult

INK, RULE, SHADE, RED = colors.HexColor("#1C3F73"), colors.HexColor("#B9C8DB"), colors.HexColor("#EEF3F9"), colors.HexColor("#B3261E")
WIDTH = A4[0] - 32 * mm
_ETHIOPIC = re.compile(r"[\u1200-\u139F\u2D80-\u2DDF\uAB00-\uAB2F]+(?:\s+[\u1200-\u139F\u2D80-\u2DDF\uAB00-\uAB2F]+)*")

_assets = Path(settings.BASE_DIR) / "assets"
pdfmetrics.registerFont(TTFont("Ethiopic", str(_assets / "NotoSansEthiopic-Regular.ttf")))
pdfmetrics.registerFont(TTFont("Ethiopic-Bold", str(_assets / "NotoSansEthiopic-Bold.ttf")))

STYLES = {
    "school": ParagraphStyle("school", fontName="Helvetica-Bold", fontSize=16, leading=20, alignment=TA_CENTER, textColor=INK),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=9, leading=12, alignment=TA_CENTER),
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=12, leading=16, alignment=TA_CENTER, spaceBefore=6, spaceAfter=6),
    "head": ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=colors.white),
    "headc": ParagraphStyle("headc", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=colors.white, alignment=TA_CENTER),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=9, leading=11),
    "bold": ParagraphStyle("bold", fontName="Helvetica-Bold", fontSize=9, leading=11),
    "num": ParagraphStyle("num", fontName="Helvetica", fontSize=9, leading=11, alignment=TA_CENTER),
    "numb": ParagraphStyle("numb", fontName="Helvetica-Bold", fontSize=9, leading=11, alignment=TA_CENTER),
    "fail": ParagraphStyle("fail", fontName="Helvetica-Bold", fontSize=9, leading=11, alignment=TA_CENTER, textColor=RED),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10, textColor=colors.HexColor("#445266")),
}


def P(text, style="cell"):
    text = "" if text is None else str(text)
    font = "Ethiopic-Bold" if "Bold" in STYLES[style].fontName else "Ethiopic"
    # Fonts built into PDF have no Ethiopic letters, so switch font for those words only.
    out, last = "", 0
    for m in _ETHIOPIC.finditer(text):
        out += escape(text[last:m.start()]) + f'<font name="{font}">{escape(m.group())}</font>'
        last = m.end()
    return Paragraph(out + escape(text[last:]), STYLES[style])


def number(value):
    return "" if value is None else f"{value:.2f}".rstrip("0").rstrip(".")


def score_cell(status, total, passed):
    if status == "incomplete":
        return P("INC", "fail")
    if status == "exempt":
        return P("EX", "num")
    return P(number(total), "fail" if passed is False else "num") if total is not None else P("–", "num")


def logo_bytes(school):
    """The logo as a file object, or None when there is none or it cannot be read."""
    if not school.logo:
        return None
    try:
        with school.logo.open("rb") as f:
            data = io.BytesIO(f.read())
        ImageReader(data).getSize()
        data.seek(0)
        return data
    except Exception:  # a missing or damaged picture must not stop a report card
        return None


def logo_image(school, size):
    data = logo_bytes(school)
    return Image(data, width=size, height=size, kind="proportional") if data else None


def heading(school, title, width=WIDTH):
    place = ", ".join(p for p in (school.kebele, school.woreda, school.zone, school.region) if p)
    contact = ", ".join(p for p in (school.phone, school.email) if p)
    items = [P(school.name, "school")]
    items += [P(line, "sub") for line in (school.motto, place, contact) if line]
    logo = logo_image(school, 20 * mm)
    if logo:
        table = Table([[logo, items, ""]], colWidths=[24 * mm, width - 48 * mm, 24 * mm])
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        items = [table]
    return [*items, Spacer(1, 4), HRFlowable(width="100%", color=INK, thickness=1.2), P(title, "title")]


def facts(rows):
    table = Table([[P(a, "small"), P(b, "bold"), P(c, "small"), P(d, "bold")] for a, b, c, d in rows],
                  colWidths=[WIDTH * w for w in (0.16, 0.40, 0.16, 0.28)])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    return table


GRID = [("BACKGROUND", (0, 0), (-1, 0), INK), ("GRID", (0, 0), (-1, -1), 0.5, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2)]


def signatures(*names, width=WIDTH):
    table = Table([[P("_" * 28, "sub") for _ in names], [P(n, "sub") for n in names]], colWidths=[width / len(names)] * len(names))
    return [Spacer(1, 26), table]


def _card(e, school):
    year, student = e.year, e.student
    terms = list(year.terms.all())
    term_results = {t.term_id: t for t in e.term_results.filter(published=True)}
    subjects = {}
    for r in e.subject_results.filter(sheet__state="published").select_related("sheet__assignment__curriculum__subject"):
        subjects.setdefault(r.sheet.assignment.curriculum_id, {"name": r.sheet.assignment.curriculum.subject.name})[r.sheet.term_id] = r
    annual = AnnualResult.objects.filter(enrollment=e, state__in=["approved", "applied"]).first()
    yearly = {a.curriculum_id: a for a in e.annual_subjects.all()} if annual else {}

    story = heading(school, "Student report card")
    story.append(facts([
        ("Student", student.full_name, "Student number", student.student_no),
        ("Grade and section", str(e.section), "Academic year", year.name),
        ("Sex", student.get_sex_display(), "Birth date", format_date(student.birth_date, school.calendar)),
        ("Homeroom teacher", e.section.homeroom_teacher.display_name if e.section.homeroom_teacher else "", "Printed", format_date(timezone.localdate(), school.calendar)),
    ]))
    story.append(Spacer(1, 6))
    marking, scale = e.grade_level.marking, scale_for(e.grade_level, year)
    k = 2 if marking == "both" else 1  # columns per term

    def cells(status, total, passed, letter):
        score = score_cell(status, total, passed)
        if marking == "number" or (marking == "letter" and total is None):
            return [score]
        return [P(letter, "num")] if marking == "letter" else [score, P(letter, "num")]

    def mean(value):
        if value is None or marking != "letter":
            return number(value)
        band = band_for(scale, value)
        return band.letter if band else number(value)

    blank = [P("", "num")] * k
    head = [P("Subject", "head")]
    for name in [*[t.name for t in terms], "Year"]:
        head += [P(name, "headc")] + ([P("Grade", "headc")] if k == 2 else [])
    rows = [head]
    for key, item in sorted(subjects.items(), key=lambda kv: kv[1]["name"]):
        row = [P(item["name"])]
        for t in terms:
            r = item.get(t.id)
            row += cells(r.status, r.total, r.passed, r.letter) if r else [P("–", "num"), P("", "num")][:k]
        y = yearly.get(key)
        rows.append(row + (cells("complete", y.total, y.passed, y.letter) if y else blank))
    marks_end = len(rows)

    def line(label, term_value, year_value):
        row = [P(label, "bold")]
        for t in terms:
            row += [P(term_value(t) if t.id in term_results else "", "numb"), ""][:k]
        return row + [P(year_value if annual else "", "numb"), ""][:k]

    if marking != "letter":
        rows.append(line("Total", lambda t: number(term_results[t.id].total), number(annual.total) if annual else ""))
    rows.append(line("Average", lambda t: mean(term_results[t.id].average) or "INC", mean(annual.average) if annual else ""))
    if school.show_rank and marking != "letter":
        rank = lambda r: f"{r.rank} of {r.ranked_of}" if r and r.rank else ""
        rows.append(line("Rank in section", lambda t: rank(term_results[t.id]), rank(annual)))
    attendance = {t.id: attendance_counts([e.id], t.start_date, t.end_date).get(e.id, {}) for t in terms}
    percent = lambda v: f"{number(v)}%" if v is not None else ""
    rows.append(line("Attendance", lambda t: percent(attendance[t.id].get("percent")), percent(annual.attendance) if annual else ""))
    rows.append(line("Days absent", lambda t: str(attendance[t.id].get("absent", 0)) if attendance[t.id] else "", ""))
    rows.append(line("Conduct", lambda t: term_results[t.id].conduct, ""))
    unit = 0.64 / (k * (len(terms) + 1))
    table = Table(rows, colWidths=[WIDTH * 0.36] + [WIDTH * unit * w for _ in range(len(terms) + 1) for w in ((1.15, 0.85) if k == 2 else (1,))], repeatRows=1)
    style = list(GRID)
    for r in range(marks_end, len(rows)):
        style.append(("BACKGROUND", (0, r), (-1, r), SHADE))
        style += [("SPAN", (c, r), (c + 1, r)) for c in range(1, len(rows[0]), 2)] if k == 2 else []
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 6)]
    for t in terms:
        if t.id in term_results and term_results[t.id].comment:
            story.append(P(f"{t.name} comment: {term_results[t.id].comment}"))
    if annual:
        following = e.grade_level.next
        text = {"promoted": f"Promoted to {following}", "conditional": f"Promoted to {following} on condition",
                "repeat": f"Repeats {e.grade_level}", "graduated": f"Completed {e.grade_level}" + (" and graduated" if e.grade_level.order == 12 else "")}[annual.decision]
        box = Table([[P("Decision", "small"), P(text, "bold")]], colWidths=[WIDTH * 0.16, WIDTH * 0.84])
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, INK), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        story += [Spacer(1, 4), box]
    story.append(Spacer(1, 6))
    story.append(P(scale_key(scale, marking), "small"))
    story += signatures("Homeroom teacher", school.principal_name or "Principal", "Parent / guardian")
    return story


def scale_key(scale, marking="both"):
    if marking == "number":
        return f"Marks are out of 100. Pass mark: {number(scale.pass_mark)}. INC = incomplete, EX = exempt."
    bands = list(scale.bands.all())
    if marking == "letter":
        return "; ".join(f"{b.letter}: {b.remark}" for b in bands) + ". INC = incomplete, EX = exempt."
    parts = [f"{b.letter}: {number(b.min_score)} and above" for b in bands]
    return f"Grades: {'; '.join(parts)}. Pass mark: {number(scale.pass_mark)}. INC = incomplete, EX = exempt."


def _build(story, title, pagesize=A4):
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=pagesize, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=12 * mm, bottomMargin=12 * mm, title=title).build(story)
    return buffer.getvalue()


def report_cards(enrollments):
    school, story = School.get(), []
    for i, e in enumerate(enrollments):
        story += ([PageBreak()] if i else []) + _card(e, school)
    return _build(story, "Report card")


def public_exams(student):
    """Results of the Grade 6, 8 and 12 exams, for the transcript."""
    rows = [[P(h, "head") for h in ("Public exam", "Registration number", "Total", "Percent", "Result")]]
    for c in student.public_exams.select_related("exam").order_by("exam__grade", "exam__ec_year"):
        if c.percent is not None:
            rows.append([P(f"{c.exam.name}, {c.exam.ec_year} E.C."), P(c.registration_no), P(f"{number(c.total)} of {number(c.out_of)}"), P(f"{number(c.percent)}%"), P(c.get_status_display())])
    if len(rows) == 1:
        return []
    table = Table(rows, colWidths=[WIDTH * w for w in (0.34, 0.2, 0.17, 0.11, 0.18)], repeatRows=1)
    table.setStyle(TableStyle(GRID))
    return [Spacer(1, 10), table]


def transcript(student):
    school = School.get()
    story = heading(school, "Student transcript")
    story.append(facts([
        ("Student", student.full_name, "Student number", student.student_no),
        ("Sex", student.get_sex_display(), "Birth date", format_date(student.birth_date, school.calendar)),
        ("Status", student.get_status_display(), "Printed", format_date(timezone.localdate(), school.calendar)),
    ]))
    keys = []
    for e in student.enrollments.order_by("year__start_date").select_related("year__grading_scale", "grade_level"):
        annual = AnnualResult.objects.filter(enrollment=e, state__in=["approved", "applied"]).first()
        if not annual:
            continue
        scale, marking = scale_for(e.grade_level, e.year), e.grade_level.marking
        keys.append(scale_key(scale, marking))
        heads = {"number": ["Mark"], "letter": ["Grade"], "both": ["Mark", "Grade"]}[marking]
        rows = [[P(f"{e.grade_level}, {e.year}", "head"), *[P(h, "headc") for h in heads]]]
        for s in e.annual_subjects.select_related("curriculum__subject"):
            values = {"Mark": score_cell("complete", s.total, s.passed), "Grade": P(s.letter, "num")}
            rows.append([P(s.curriculum.subject.name), *[values[h] for h in heads]])
        band = band_for(scale, annual.average) if marking == "letter" and annual.average is not None else None
        rows.append([P(f"Average {band.letter if band else number(annual.average)}. {annual.get_decision_display()}.", "bold"), *[""] * len(heads)])
        table = Table(rows, colWidths=[WIDTH * (1 - 0.18 * len(heads))] + [WIDTH * 0.18] * len(heads), repeatRows=1)
        table.setStyle(TableStyle([*GRID, ("SPAN", (0, -1), (-1, -1)), ("BACKGROUND", (0, -1), (-1, -1), SHADE)]))
        story += [Spacer(1, 10), table]
    story += public_exams(student)
    for key in dict.fromkeys(keys):
        story += [Spacer(1, 6), P(key, "small")]
    story += signatures("Registrar", school.principal_name or "Principal", "School stamp")
    return _build(story, "Transcript")
