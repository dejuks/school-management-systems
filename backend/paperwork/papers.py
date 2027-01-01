"""The printed documents of a class: rosters, exam sheets, exam timetable, results and timetables."""
import io

from django.utils import timezone
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Spacer, Table, TableStyle

from academics.models import School, TimetableSlot
from accounts.api import fail
from assessment.models import AnnualResult, AnnualSubjectResult, AssessmentType, ExamSlot
from assessment.pdf import GRID, INK, P, RULE, SHADE, WIDTH, _build, facts, heading, number, signatures
from assessment.views import section_matrix
from attendance.views import attendance_counts
from config.ethiopian import format_date
from students.models import Enrollment

WIDE = landscape(A4)
WIDE_WIDTH = WIDE[0] - 32 * mm


def day(date):
    return format_date(date, School.get().calendar)


def students_of(section):
    rows = list(Enrollment.objects.filter(section=section, status__in=["active", "completed"]).select_related("student").prefetch_related("student__guardian_links__guardian", "electives"))
    if not rows:
        fail(f"{section} has no students.")
    return rows


def about(section, *extra):
    teacher = section.homeroom_teacher.display_name if section.homeroom_teacher else ""
    return facts([("Grade and section", str(section), "Academic year", section.year.name), ("Homeroom teacher", teacher, "Printed", day(timezone.localdate())), *extra])


def grid(rows, widths, *style):
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([*GRID, ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3), *style]))
    return table


def book(title, pages, wide=False):
    """pages: one story per sheet of paper or class."""
    story = []
    for i, page in enumerate(pages):
        story += ([PageBreak()] if i else []) + page
    return _build(story, title, WIDE if wide else A4)


def class_list(sections):
    school, pages = School.get(), []
    for section in sections:
        rows = [[P(h, "head") for h in ("No.", "Student number", "Student", "Sex", "Age", "Birth date", "Parent or guardian", "Phone")]]
        students, today = students_of(section), timezone.localdate()
        for i, e in enumerate(students, 1):
            s = e.student
            link = next(iter(s.guardian_links.all()), None)
            age = today.year - s.birth_date.year - ((today.month, today.day) < (s.birth_date.month, s.birth_date.day))
            rows.append([P(i, "num"), P(s.student_no), P(s.full_name), P(s.sex, "num"), P(age, "num"), P(f"{s.birth_date:%d/%m/%Y}"), P(link and link.guardian.full_name), P(link and link.guardian.phone)])
        girls = sum(e.student.sex == "F" for e in students)
        pages.append([*heading(school, "Student roster"), about(section, ("Girls and boys", f"{girls} and {len(students) - girls}", "Students", str(len(students)))), Spacer(1, 6),
                      grid(rows, [WIDTH * w for w in (0.05, 0.12, 0.24, 0.05, 0.06, 0.11, 0.2, 0.17)]), *signatures("Homeroom teacher", "Registrar", "Principal")])
    return book("Student roster", pages)


def _subject_heads(subjects):
    return [P(s.code or s.name[:5], "headc") for s in subjects]


def _key(subjects):
    return P("; ".join(f"{s.code}: {s.name}" for s in subjects if s.code), "small")


def _show(cell, marking):
    if not cell:
        return P("–", "num")
    status, total, letter, passed = cell
    if status == "incomplete":
        return P("INC", "fail")
    if status == "exempt":
        return P("EX", "num")
    return P(letter if marking == "letter" else number(total), "fail" if passed is False else "num")


def exam_result(sections, term):
    school, pages = School.get(), []
    for section in sections:
        sheets, rows = section_matrix(section, term)
        if not sheets:
            fail(f"{section} has no marks in {term.name} yet.")
        subjects, marking = [s.assignment.curriculum.subject for s in sheets], section.grade_level.marking
        table = [[P("No.", "head"), P("Student", "head"), P("Sex", "headc"), *_subject_heads(subjects), *[P(h, "headc") for h in ("Total", "Aver.", "Rank")]]]
        for i, r in enumerate(rows, 1):
            cells = [(c["status"], c["total"], c["letter"], c["passed"]) if (c := r["subjects"].get(s.id)) else None for s in sheets]
            table.append([P(i, "num"), P(r["name"]), P(r["sex"], "num"), *[_show(c, marking) for c in cells], P(number(r["total"]), "numb"), P(number(r["average"]), "numb"), P(r["rank"], "numb")])
        fixed = [10 * mm, 52 * mm, 9 * mm], [16 * mm, 14 * mm, 12 * mm]
        each = (WIDE_WIDTH - sum(map(sum, fixed))) / len(subjects)
        state = "Published" if all(s.state == "published" for s in sheets) else "Not published yet"
        pages.append([*heading(school, f"Exam results, {term.name}", WIDE_WIDTH), about(section, ("Results", state, "Students", str(len(rows)))), Spacer(1, 6),
                      grid(table, [*fixed[0], *[min(each, 22 * mm)] * len(subjects), *fixed[1]]), Spacer(1, 4), _key(subjects), *signatures("Homeroom teacher", "Academic director", "Principal", width=WIDE_WIDTH)])
    return book("Exam results", pages, wide=True)


def mark_roster(sections):
    """The yearly roster: three lines for each student, one per semester and one for the year."""
    school, pages = School.get(), []
    for section in sections:
        students, terms = students_of(section), list(section.year.terms.all())
        subjects = [c.subject for c in _curriculum(section)]
        if not subjects:
            fail(f"{section} has no subjects yet.")
        marking, lines = section.grade_level.marking, {}
        for term in terms:
            sheets, rows = section_matrix(section, term)
            subject_of = {s.id: s.assignment.curriculum.subject_id for s in sheets}
            absent = attendance_counts(Enrollment.objects.filter(section=section), term.start_date, term.end_date)
            for r in rows:
                lines[r["enrollment"], term.id] = ({subject_of[k]: (c["status"], c["total"], c["letter"], c["passed"]) for k, c in r["subjects"].items()}, r, absent.get(r["enrollment"], {}).get("absent", 0))
        yearly = {}
        for a in AnnualSubjectResult.objects.filter(enrollment__in=students).select_related("curriculum"):
            yearly.setdefault(a.enrollment_id, {})[a.curriculum.subject_id] = ("complete" if a.total is not None else "incomplete", a.total, a.letter, a.passed)
        final = {a.enrollment_id: a for a in AnnualResult.objects.filter(enrollment__in=students)}
        heads = [P("No.", "head"), P("Student", "head"), P("Sex", "headc"), P("Age", "headc"), P("Semester", "head"), *_subject_heads(subjects), *[P(h, "headc") for h in ("Total", "Aver.", "Rank", "Abs.", "Cond.")], P("Decision", "head")]
        table, style, step = [heads], [], len(terms) + 1
        for i, e in enumerate(students):
            top, s = 1 + i * step, e.student
            age = section.year.start_date.year - s.birth_date.year
            a = final.get(e.id)
            for n, term in enumerate(terms):
                marks, r, absent = lines.get((e.id, term.id), ({}, None, ""))
                first = [P(i + 1, "num"), [P(s.full_name, "bold"), P(s.student_no, "small")], P(s.sex, "num"), P(age, "num")] if n == 0 else [""] * 4
                table.append([*first, P(term.name, "small"), *[_show(marks.get(x.pk), marking) for x in subjects], P(number(r and r["total"]), "numb"), P(number(r and r["average"]), "numb"), P(r and r["rank"], "numb"),
                              P(absent, "num"), P(r and r["conduct"], "num"), [P(a.get_decision_display(), "bold"), P("" if a.state != "calculated" else "Not approved yet", "small")] if n == 0 and a else ""])
            marks = yearly.get(e.id, {})
            table.append([""] * 4 + [P("Year", "bold"), *[_show(marks.get(x.pk), marking) for x in subjects], P(number(a and a.total), "numb"), P(number(a and a.average), "numb"), P(a and a.rank, "numb"), "", "", ""])
            bottom = top + step - 1
            style += [("SPAN", (c, top), (c, bottom)) for c in (0, 1, 2, 3, len(heads) - 1)] + [("BACKGROUND", (4, bottom), (-2, bottom), SHADE), ("LINEBELOW", (0, bottom), (-1, bottom), 1, INK), ("NOSPLIT", (0, top), (-1, bottom))]
        left, right = [8 * mm, 37 * mm, 8 * mm, 9 * mm, 19 * mm], [13 * mm, 12 * mm, 11 * mm, 10 * mm, 13 * mm, 21 * mm]
        each = (WIDE_WIDTH - sum(left) - sum(right)) / len(subjects)
        girls = sum(e.student.sex == "F" for e in students)
        pages.append([*heading(school, "Grade roster", WIDE_WIDTH), about(section, ("Girls and boys", f"{girls} and {len(students) - girls}", "Students", str(len(students)))), Spacer(1, 6),
                      grid(table, [*left, *[min(each, 20 * mm)] * len(subjects), *right], *style), Spacer(1, 4), _key(subjects), *signatures("Homeroom teacher", "Academic director", "Principal", width=WIDE_WIDTH)])
    return book("Grade roster", pages, wide=True)


def _curriculum(section):
    items = section.year.curriculum.filter(grade_level=section.grade_level).select_related("subject")
    return sorted((c for c in items if c.stream_id in (None, section.stream_id)), key=lambda c: (not c.mandatory, c.subject.name))


def _slots(section, term):
    slots = list(ExamSlot.objects.filter(term=term, assignment__section=section).select_related("assignment__curriculum__subject", "assignment__teacher", "invigilator").order_by("date", "start"))
    if not slots:
        fail(f"{section} has no exams in the exam timetable of {term.name}.")
    return slots


def exam_schedule(sections, term):
    school, pages = School.get(), []
    for section in sections:
        rows = [[P(h, "head") for h in ("Date", "Time", "Subject", "Exam", "Room", "Invigilator")]]
        for x in _slots(section, term):
            rows.append([[P(f"{x.date:%A}", "bold"), P(day(x.date))], P(f"{x.start:%H:%M} to {x.end:%H:%M}"), P(x.assignment.curriculum.subject.name), P(x.name), P(x.room or section.room), P(x.invigilator.display_name if x.invigilator else "")])
        pages.append([*heading(school, f"Exam timetable, {term.name}"), about(section), Spacer(1, 6), grid(rows, [WIDTH * w for w in (0.27, 0.14, 0.2, 0.13, 0.1, 0.16)]), *signatures("Academic director", "Principal")])
    return book("Exam timetable", pages)


def exam_sheet(sections, term):
    """One page per exam: every student signs, and the invigilator counts the papers."""
    school, pages = School.get(), []
    for section in sections:
        students = [e for e in students_of(section) if e.status == "active"]
        for x in _slots(section, term):
            item = x.assignment.curriculum
            chosen = [e for e in students if item.mandatory or item in e.electives.all()]
            rows = [[P(h, "head") for h in ("No.", "Student number", "Student", "Sex", "Signature in", "Signature out", "Mark")]]
            rows += [[P(i, "num"), P(e.student.student_no), P(e.student.full_name), P(e.student.sex, "num"), "", "", ""] for i, e in enumerate(chosen, 1)]
            pages.append([*heading(school, f"Exam sheet: {item.subject.name}"),
                          about(section, ("Exam", f"{x.name}, {term.name}", "Room", x.room or section.room), ("Date", day(x.date), "Time", f"{x.start:%H:%M} to {x.end:%H:%M}")), Spacer(1, 6),
                          grid(rows, [WIDTH * w for w in (0.06, 0.16, 0.32, 0.06, 0.16, 0.16, 0.08)], ("BOTTOMPADDING", (0, 1), (-1, -1), 6), ("TOPPADDING", (0, 1), (-1, -1), 6)), Spacer(1, 8),
                          P(f"Students on the list: {len(chosen)}     Present: ________     Absent: ________     Papers collected: ________"), *signatures(f"Invigilator{': ' + x.invigilator.display_name if x.invigilator else ''}", "Subject teacher", "Academic director")])
    return book("Exam sheets", pages)


def mark_sheet(sections, term):
    """Empty sheets for writing marks by hand, with the columns of the assessment plan."""
    school, pages = School.get(), []
    for section in sections:
        students = [e for e in students_of(section) if e.status == "active"]
        for assignment in section.assignments.select_related("curriculum__subject", "teacher").order_by("curriculum__subject__name"):
            item = assignment.curriculum
            plan = _plan(section, item.subject_id)
            rows = [[P("No.", "head"), P("Student", "head"), *[[P(t.name, "headc"), P(f"of {number(t.max_mark)}", "headc")] for t in plan], P("Total", "headc")]]
            chosen = [e for e in students if item.mandatory or item in e.electives.all()]
            rows += [[P(i, "num"), P(e.student.full_name), *[""] * len(plan), ""] for i, e in enumerate(chosen, 1)]
            each = (WIDTH - 70 * mm) / (len(plan) + 1)
            pages.append([*heading(school, f"Mark sheet: {item.subject.name}"), about(section, ("Subject teacher", assignment.teacher.display_name if assignment.teacher else "", "Semester", term.name)), Spacer(1, 6),
                          grid(rows, [10 * mm, 60 * mm, *[each] * (len(plan) + 1)], ("BOTTOMPADDING", (0, 1), (-1, -1), 5), ("TOPPADDING", (0, 1), (-1, -1), 5)), *signatures("Subject teacher", "Academic director")])
    if not pages:
        fail("No subject has a teacher in this class yet.")
    return book("Mark sheets", pages)


def _plan(section, subject):
    """A plan for the subject wins over a plan for the grade, which wins over the school's plan."""
    plans = AssessmentType.objects.filter(year=section.year)
    for choice in (plans.filter(subject=subject, grade_level=section.grade_level), plans.filter(subject=subject, grade_level=None), plans.filter(subject=None, grade_level=section.grade_level), plans.filter(subject=None, grade_level=None)):
        if rows := list(choice):
            return rows
    return []


def _week(slots, show):
    days = TimetableSlot.DAYS[:6 if any(s.day == 6 for s in slots) else 5]
    last = max(s.period for s in slots)
    rows = [[P("Period", "head"), *[P(name, "headc") for _, name in days]]]
    for period in range(1, last + 1):
        rows.append([P(period, "numb"), *[[x for s in slots if s.day == d and s.period == period for x in show(s)] for d, _ in days]])
    return grid(rows, [18 * mm, *[(WIDE_WIDTH - 18 * mm) / len(days)] * len(days)], ("BOTTOMPADDING", (0, 1), (-1, -1), 6), ("TOPPADDING", (0, 1), (-1, -1), 6))


SLOTS = TimetableSlot.objects.select_related("assignment__curriculum__subject", "assignment__teacher", "assignment__section__grade_level", "assignment__section__stream")


def timetable(sections):
    school, pages = School.get(), []
    for section in sections:
        slots = list(SLOTS.filter(assignment__section=section))
        if not slots:
            fail(f"{section} has no lessons in the timetable yet.")
        show = lambda s: [P(s.assignment.curriculum.subject.name, "numb"), P(s.assignment.teacher.display_name if s.assignment.teacher else "", "sub"), *([P(s.room, "sub")] if s.room else [])]
        pages.append([*heading(school, "Class timetable", WIDE_WIDTH), about(section), Spacer(1, 6), _week(slots, show), *signatures("Academic director", "Principal", width=WIDE_WIDTH)])
    return book("Class timetable", pages, wide=True)


def teacher_timetable(teacher, year):
    slots = list(SLOTS.filter(assignment__teacher=teacher, assignment__section__year=year))
    if not slots:
        fail(f"{teacher.display_name} has no lessons in the timetable yet.")
    show = lambda s: [P(s.assignment.curriculum.subject.name, "numb"), P(str(s.assignment.section), "sub"), *([P(s.room, "sub")] if s.room else [])]
    story = [*heading(School.get(), "Teacher timetable", WIDE_WIDTH), facts([("Teacher", teacher.display_name, "Academic year", year.name), ("Lessons each week", str(len(slots)), "Printed", day(timezone.localdate()))]), Spacer(1, 6),
             _week(slots, show), *signatures("Teacher", "Academic director", width=WIDE_WIDTH)]
    return book("Teacher timetable", [story], wide=True)


def signed(approval, school):
    """The frozen pages with the approval line at the foot of each, and a last page that lists who approved."""
    reader, writer = PdfReader(io.BytesIO(bytes(approval.pdf))), PdfWriter()
    words = f"{school.name}   Document {approval.number}   Approved {timezone.localtime(approval.done_at):%d/%m/%Y}"
    marks = {}
    for page in reader.pages:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        if (w, h) not in marks:
            buffer = io.BytesIO()
            c = canvas.Canvas(buffer, pagesize=(w, h))
            c.setStrokeColor(RULE)
            c.line(16 * mm, 9 * mm, w - 16 * mm, 9 * mm)
            line = P(words, "small")
            line.wrapOn(c, w - 32 * mm, 10 * mm)
            line.drawOn(c, 16 * mm, 5 * mm)
            c.save()
            marks[w, h] = PdfReader(buffer).pages[0]
        page.merge_page(marks[w, h])
        writer.add_page(page)
    rows = [[P(h, "head") for h in ("Step", "Name", "Decision", "Date")]]
    names = dict((s["step"], s["label"]) for s in approval.steps)
    rows.append([P("Sent by"), P(approval.sent_by.display_name), P("Sent"), P(f"{timezone.localtime(approval.sent_at):%d/%m/%Y %H:%M}")])
    for s in approval.signatures.all():
        rows.append([P(names.get(s.step, s.step)), P(s.name), P("Approved"), P(f"{timezone.localtime(s.at):%d/%m/%Y %H:%M}")])
    last = _build([*heading(school, "Approval"), facts([("Document", approval.title, "Number", approval.number)]), Spacer(1, 8), grid(rows, [WIDTH * w for w in (0.25, 0.35, 0.18, 0.22)]), Spacer(1, 10),
                   P("This page was made by the school's system. Each person approved with their own account.", "small")], "Approval")
    for page in PdfReader(io.BytesIO(last)).pages:
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
