"""The printed registration form."""
from reportlab.platypus import Spacer, Table, TableStyle

from academics.models import School
from assessment.pdf import GRID, WIDTH, P, _build, facts, heading, signatures
from config.ethiopian import format_date


def registration_form(student):
    school = School.get()
    day = lambda value: format_date(value, school.calendar) if value else ""
    e = student.enrollments.select_related("year", "grade_level", "section__grade_level", "section__stream", "stream").order_by("id").first()
    first = student.events.filter(kind="enrolled").select_related("by").order_by("id").first()
    by = first and first.by
    story = [*heading(school, "Student registration form"), facts([
        ("Student", student.full_name, "Student number", student.student_no),
        ("Sex", student.get_sex_display(), "Birth date", day(student.birth_date)),
        ("Birth place", student.birth_place or "-", "Nationality", student.nationality),
        ("Mother", student.mother_name or "-", "National ID", student.national_id or "-"),
        ("Address", student.address or "-", "Previous school", student.previous_school or "-"),
        ("Grade", f"{e.section or e.grade_level}" if e else "-", "Academic year", str(e.year) if e else "-"),
        ("Registered by", by.display_name if by else "-", "Registered on", day(student.created_at.date())),
    ]), Spacer(1, 10)]
    rows = [[P(h, "head") for h in ("Parent or guardian", "Relationship", "Phone", "Email")]]
    for link in student.guardian_links.select_related("guardian"):
        g = link.guardian
        rows.append([P(g.full_name + (" (main contact)" if link.is_primary else "")), P(link.get_relationship_display()), P(g.phone), P(g.email)])
    table = Table(rows, colWidths=[WIDTH * w for w in (0.38, 0.18, 0.2, 0.24)])
    table.setStyle(TableStyle(GRID))
    papers = ", ".join(d.get_type_display() for d in student.documents.all()) or "none yet"
    story += [table, Spacer(1, 10), P(f"Documents received: {papers}."), Spacer(1, 6), P("I confirm that the information on this form is correct."), *signatures("Parent or guardian", "Registrar", "School stamp")]
    return _build(story, "Student registration form")
