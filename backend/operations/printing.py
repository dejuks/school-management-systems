"""Certificates, ID cards with QR codes, and exam admit cards."""
import io

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Spacer, Table, TableStyle

from academics.models import School
from accounts.api import fail
from assessment.pdf import GRID, INK, STYLES, WIDTH, P, _build, facts, heading, logo_bytes, signatures
from config.ethiopian import format_date
from students.models import Document

STYLES["cert"] = ParagraphStyle("cert", fontName="Helvetica", fontSize=15, leading=25, alignment=TA_CENTER)
STYLES["certtitle"] = ParagraphStyle("certtitle", fontName="Helvetica-Bold", fontSize=30, leading=36, alignment=TA_CENTER, textColor=INK)
STYLES["certname"] = ParagraphStyle("certname", fontName="Helvetica-Bold", fontSize=18, leading=24, alignment=TA_CENTER)
STYLES["cardname"] = ParagraphStyle("cardname", fontName="Helvetica-Bold", fontSize=10, leading=11.5)
STYLES["card"] = ParagraphStyle("card", fontName="Helvetica", fontSize=7.5, leading=9.6)
STYLES["cardhead"] = ParagraphStyle("cardhead", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=colors.white)


def draw(c, item, x, top, width):
    """Draw a paragraph with its top edge at `top`; gives back the new top."""
    _, height = item.wrap(width, 1000)
    item.drawOn(c, x, top - height)
    return top - height


def certificate(row):
    school, buffer = School.get(), io.BytesIO()
    width, height = landscape(A4)
    c = canvas.Canvas(buffer, pagesize=(width, height))
    c.setTitle(row.number)
    c.setStrokeColor(INK)
    c.setLineWidth(3)
    c.rect(11 * mm, 11 * mm, width - 22 * mm, height - 22 * mm)
    c.setLineWidth(0.8)
    c.rect(14 * mm, 14 * mm, width - 28 * mm, height - 28 * mm)
    logo = logo_bytes(school)
    if logo:
        c.drawImage(ImageReader(logo), 20 * mm, height - 48 * mm, 28 * mm, 28 * mm, preserveAspectRatio=True, mask="auto")
    top = draw(c, P(school.name, "certname"), 30 * mm, height - 26 * mm, width - 60 * mm)
    top = draw(c, P(row.template.title, "certtitle"), 30 * mm, top - 9 * mm, width - 60 * mm) - 9 * mm
    for block in row.text.split("\n"):
        top = draw(c, P(block or " ", "cert"), 34 * mm, top, width - 68 * mm)
    for name, x in ((row.template.signature_left, 50 * mm), (row.template.signature_right, width - 110 * mm)):
        c.setLineWidth(0.6)
        c.line(x, 36 * mm, x + 60 * mm, 36 * mm)
        draw(c, P(name, "sub"), x, 34 * mm, 60 * mm)
    draw(c, P(f"{row.number}, {format_date(row.issued_on, school.calendar)}", "sub"), 30 * mm, 24 * mm, width - 60 * mm)
    c.save()
    return buffer.getvalue()


def qr(c, text, x, y, size):
    widget = QrCodeWidget(text)
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, c, x, y)


def student_card(e):
    photo = Document.objects.filter(student=e.student, type="photo").order_by("-id").first()
    link = e.student.guardian_links.select_related("guardian").first()
    school = School.get()
    return {
        "title": "Student", "name": e.student.full_name, "code": e.student.student_no, "photo": photo and photo.file,
        "lines": [e.student.student_no, str(e.section or e.grade_level), str(e.year), f"Born {format_date(e.student.birth_date, 'gregorian')}", f"Guardian {link.guardian.phone}" if link else ""],
    }


def staff_card(user):
    profile = getattr(user, "staff_profile", None)
    return {"title": "Staff", "name": user.display_name, "code": user.staff_no or user.username, "photo": None,
            "lines": [user.staff_no or user.username, str(profile.designation or "") if profile else "", str(profile.department or "") if profile else "", user.phone]}


def cards(people):
    """Ten cards of 86 x 54 mm on an A4 page, with cut lines."""
    school, buffer = School.get(), io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle("ID cards")
    logo = logo_bytes(school)
    logo = ImageReader(logo) if logo else None
    w, h = 86 * mm, 54 * mm
    for i, p in enumerate(people):
        if i and i % 10 == 0:
            c.showPage()
        x, y = 15 * mm + (i % 2) * (w + 8 * mm), A4[1] - 13 * mm - h - (i % 10 // 2) * (h + 1 * mm)
        c.setStrokeColor(colors.HexColor("#9AA9BC"))
        c.setLineWidth(0.5)
        c.rect(x, y, w, h)
        c.setFillColor(INK)
        c.rect(x, y + h - 11 * mm, w, 11 * mm, stroke=0, fill=1)
        if logo:
            c.drawImage(logo, x + 2 * mm, y + h - 10 * mm, 9 * mm, 9 * mm, preserveAspectRatio=True, mask="auto")
        draw(c, P(school.name[:44], "cardhead"), x + (13 if logo else 3) * mm, y + h - 3.2 * mm, w - (32 if logo else 22) * mm)
        draw(c, P(p["title"], "cardhead"), x + w - 17 * mm, y + h - 3.2 * mm, 16 * mm)
        box = (x + 3 * mm, y + h - 38 * mm, 20 * mm, 24 * mm)
        drawn = False
        if p["photo"]:
            try:
                with p["photo"].open("rb") as f:
                    c.drawImage(ImageReader(io.BytesIO(f.read())), *box, preserveAspectRatio=True, anchor="c")
                drawn = True
            except Exception:  # a PDF or damaged picture: leave the empty frame
                pass
        if not drawn:
            c.rect(*box)
        top = draw(c, P(p["name"], "cardname"), x + 26 * mm, y + h - 14 * mm, 36 * mm) - 1 * mm
        for line in filter(None, p["lines"]):
            top = draw(c, P(line, "card"), x + 26 * mm, top, 36 * mm)
        qr(c, p["code"], x + w - 24 * mm, y + 3 * mm, 22 * mm)
        if school.phone:
            draw(c, P(school.phone, "card"), x + 3 * mm, y + 7 * mm, 56 * mm)
    c.save()
    return buffer.getvalue()


def admit_cards(section, term):
    from assessment.models import ExamSlot
    from students.models import Enrollment

    exams = list(ExamSlot.objects.filter(term=term, assignment__section=section).select_related("assignment__curriculum__subject"))
    students = list(Enrollment.objects.filter(section=section, status="active").select_related("student"))
    if not exams:
        fail("This section has no exams in the exam timetable for this term.")
    if not students:
        fail("This section has no students.")
    school, story = School.get(), []
    for i, e in enumerate(students):
        story += [PageBreak()] if i else []
        story += heading(school, f"Exam admit card, {term.name}")
        story.append(facts([("Student", e.student.full_name, "Student number", e.student.student_no), ("Section", str(section), "Academic year", str(section.year))]))
        rows = [[P(t, "head") for t in ("Date", "Time", "Subject", "Room")]]
        for x in exams:
            item = x.assignment.curriculum
            if item.mandatory or e.electives.filter(pk=item.pk).exists():
                rows.append([P(format_date(x.date, school.calendar)), P(f"{x.start:%H:%M} to {x.end:%H:%M}"), P(f"{item.subject}, {x.name}"), P(x.room or section.room)])
        table = Table(rows, colWidths=[WIDTH * v for v in (0.36, 0.18, 0.32, 0.14)])
        table.setStyle(TableStyle(GRID))
        story += [Spacer(1, 8), table, Spacer(1, 8), P("Bring this card and your student ID to every exam.", "small"), *signatures("Student", "Principal")]
    return _build(story, "Admit cards")
