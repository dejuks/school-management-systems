"""Two checks the system makes by itself: the way of one student from the first grade to graduation, and the steps of a school year."""
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from academics.models import AcademicYear, GradeLevel, School, Section, TeachingAssignment
from accounts.api import OFFICE, require
from accounts.models import Role

from .access import sees_unpublished, visible_students
from .models import Enrollment, RegistrationPeriod

EXAMS = {6, 8, 12}


@api_view(["GET"])
def journey(request, pk):
    """Every grade of the school in order, with what this student did there: class, result, decision, public exam and fees."""
    from assessment.models import AnnualResult
    from finance.models import Invoice
    from finance.views import READ as FINANCE
    from network.models import Candidate

    user = request.user
    student = get_object_or_404(visible_students(user), pk=pk)
    school, all_results = School.get(), sees_unpublished(user)
    money = user.has_role(*FINANCE, Role.REGISTRAR, Role.PARENT, Role.STUDENT)
    results = {a.enrollment_id: a for a in AnnualResult.objects.filter(enrollment__student=student)}
    exams = {c.enrollment_id: c for c in Candidate.objects.filter(student=student).select_related("exam")}
    bills = {}
    if money:
        for i in Invoice.objects.filter(enrollment__student=student, cancelled=False).select_related("plan").order_by("due_date"):
            bills.setdefault(i.enrollment_id, []).append(i)
    rows = {}
    for e in student.enrollments.select_related("year", "grade_level", "section__grade_level", "section__stream", "stream").order_by("year__start_date"):
        a, c, mine = results.get(e.pk), exams.get(e.pk), bills.get(e.pk, [])
        if a and not all_results and a.state == "calculated":
            a = None
        add = lambda items, f: sum((getattr(i, f) for i in items), Decimal(0))
        months = [i for i in mine if i.plan.kind == "monthly"]
        rows.setdefault(e.grade_level_id, []).append({
            "year": e.year.name, "section": e.section and e.section.label, "stream": e.stream and e.stream.name, "status": e.status, "status_label": e.get_status_display(), "entry": e.get_entry_display(),
            "average": a and a.average, "decision": a and a.decision, "decision_label": a and a.get_decision_display(), "approved": bool(a and a.state != "calculated"),
            "exam": c and {"status": c.status, "label": c.get_status_display(), "percent": c.percent, "path": c.get_path_display() if c.path else "", "institution": c.institution},
            "fees": {"billed": add(mine, "balance") + add(mine, "paid"), "paid": add(mine, "paid"), "balance": add(mine, "balance"), "months": len(months), "months_paid": sum(i.balance <= 0 for i in months),
                     "open": [{"name": i.plan.name, "balance": i.balance, "due_date": i.due_date} for i in mine if i.balance > 0]} if money and mine else None,
        })
    levels = [{"id": g.pk, "name": g.name, "marking": g.marking, "exam": g.order in EXAMS, "final": g.is_final, "rows": rows.get(g.pk, [])} for g in GradeLevel.objects.filter(Q(order__gte=school.from_level, order__lte=school.to_level) | Q(pk__in=list(rows)))]
    return Response({"student": {"id": student.pk, "name": student.full_name, "student_no": student.student_no, "status": student.status, "status_label": student.get_status_display()}, "levels": levels,
                     "done": sum(any(r["status"] == "completed" and r["decision"] in ("promoted", "conditional", "graduated") for r in g["rows"]) for g in levels)})


@api_view(["GET"])
def year_steps(request):
    """The school year from planning to closing. Each step says what the records show now, not what somebody ticked."""
    from assessment.models import AnnualResult, AssessmentType, MarkSheet, PromotionRule
    from attendance.models import AttendanceRecord
    from finance.models import FeePlan, Invoice
    from network.models import Candidate, PublicExam

    require(request.user, OFFICE | {Role.ACCOUNTANT})
    school = School.get()
    years = AcademicYear.objects.all()
    year = years.filter(pk=request.query_params["year"]).first() if request.query_params.get("year", "").isdigit() else years.filter(status="active").first() or years.exclude(status="closed").order_by("start_date").first() or years.first()
    if not year:
        return Response({"year": None, "groups": [{"title": "Plan the year", "steps": [{"title": "Create the school year", "who": "Principal or director", "state": "todo", "now": "There is no school year yet.", "link": "/setup?tab=years"}]}]})
    today, closed = timezone.localdate(), year.status == "closed"
    steps, groups = [], []

    def group(title):
        nonlocal steps
        steps = []
        groups.append({"title": title, "steps": steps})

    def step(title, who, done, now, link, started=False):
        steps.append({"title": title, "who": who, "state": "done" if done else "part" if started else "todo", "now": now, "link": link})

    terms = list(year.terms.order_by("sequence"))
    grades = list(GradeLevel.objects.filter(order__gte=school.from_level, order__lte=school.to_level))
    sections = Section.objects.filter(year=year)
    with_section = set(sections.values_list("grade_level_id", flat=True))
    people = Enrollment.objects.filter(year=year).exclude(status__in=["withdrawn", "transferred"])
    share = sum(t.weight for t in terms)

    group("1. Plan the year")
    step("School year and semesters", "Principal or director", bool(terms) and share == 100, f"{year.name}, {len(terms)} semesters, together {share:g}%", "/setup?tab=years", bool(terms))
    missing = [g.name for g in grades if g.pk not in with_section]
    step("Sections for every grade", "Principal or director", not missing, f"{sections.count()} sections." + (f" Without a section: {', '.join(missing)}." if missing else ""), "/setup?tab=sections", bool(with_section))
    lessons = TeachingAssignment.objects.filter(section__year=year)
    empty = sections.exclude(assignments__isnull=False).count()
    no_teacher = lessons.filter(teacher=None).count()
    step("Subjects and teachers of each section", "Director", lessons.exists() and not empty and not no_teacher, f"{lessons.count()} subjects in {sections.count()} sections. {empty} sections without subjects, {no_teacher} subjects without a teacher.", "/setup?tab=teachers", lessons.exists())
    step("Assessment plan and promotion rules", "Director", AssessmentType.objects.filter(year=year).exists() and PromotionRule.objects.filter(year=year).exists(), "Tests, exams and their share, and the rule for the next grade.", "/setup?tab=plan")
    period = RegistrationPeriod.objects.filter(year=year).annotate(n=Count("duties")).order_by("-closes").first()
    step("Registration period and its teachers", "Administrator", bool(period and period.n), f"{period.opens:%d/%m/%Y} to {period.closes:%d/%m/%Y}, {period.n} teachers" if period else "Not set. The registrar and the principal can register without it.", "/registration", bool(period))
    plans = FeePlan.objects.filter(year=year)
    step("Registration fee", "Accountant", plans.filter(kind="registration").exists(), "Billed by itself when a student is registered." if plans.filter(kind="registration").exists() else "No registration fee yet. Skip this if the school takes none.", "/fees?tab=plans")
    if school.ownership != "government":
        months = plans.filter(kind="monthly").values("last_day").distinct().count()
        step("Monthly fee", "Accountant", months >= 10, f"{months} months planned.", "/fees/monthly", months > 0)

    group("2. Register students")
    total, unplaced = people.count(), people.filter(section=None, status="active").count()
    step("Students registered", "Registrar or teachers on duty", total > 0, f"{total} students", "/students/new")
    step("Every student has a section", "Registrar", total > 0 and not unplaced, f"{unplaced} without a section", "/students?unplaced=1", total > unplaced)
    step("The year is started", "Principal", year.status != "planned", year.get_status_display(), "/setup?tab=years")

    busy = sections.filter(enrollments__in=people).distinct()
    expected = lessons.filter(section__in=busy).count()
    group("3. Teach, mark and collect fees")
    days = AttendanceRecord.objects.filter(enrollment__year=year).values("date").distinct().count()
    step("Daily attendance", "Teachers", days > 0, f"Marked on {days} days", "/attendance")
    for t in terms:
        sheets = MarkSheet.objects.filter(term=t, assignment__section__in=busy)
        count, out = sheets.count(), sheets.filter(state="published").count()
        step(f"{t.name}: marks, review and results", "Teachers, director, principal", expected > 0 and out >= expected, f"{count} of {expected} mark sheets prepared, {out} published", "/marks", count > 0)
    bills = Invoice.objects.filter(plan__year=year, cancelled=False)
    if school.ownership != "government":
        due = plans.filter(kind="monthly", bill_on__lte=today)
        billed = due.filter(invoices__isnull=False).distinct().count()
        step("Monthly fees billed so far", "By itself, through the messenger program", due.exists() and billed == due.count(), f"{billed} of {due.count()} monthly fees that have started", "/fees?tab=plans", billed > 0)
    late = bills.filter(balance__gt=0, due_date__lt=today)
    owed = late.aggregate(s=Sum("balance"))["s"] or 0
    step("Fees paid in time", "Accountant", bills.exists() and not late.exists(), f"{late.count()} invoices are late, {owed:,.2f} Birr", "/fees?tab=invoices&state=overdue", bills.exists())

    for order in sorted(EXAMS & {g.order for g in grades}):
        takers = people.filter(grade_level__order=order)
        if not takers.exists():
            continue
        if len(groups) < 4:
            group("4. Public exams")
        known = Candidate.objects.filter(enrollment__in=takers)
        ready, n = known.exclude(status="registered").count(), takers.count()
        offered = PublicExam.objects.filter(grade=order).exists()
        step(f"Grade {order} exam", "Registrar", ready >= n, f"{known.count()} of {n} students registered, {ready} results entered" if offered else "The platform administrator has not set this exam yet.", "/public-exams", known.exists())

    group(f"{len(groups) + 1}. Finish the year")
    results = AnnualResult.objects.filter(enrollment__in=people)
    decided, moved = results.filter(state__in=["approved", "applied"]).count(), results.filter(state="applied").count()
    step("Yearly result calculated", "Director", total > 0 and results.count() >= total, f"{results.count()} of {total} students", "/promotion", results.exists())
    step("Decisions approved", "Principal", total > 0 and decided >= total, f"{decided} of {total} students", "/promotion", decided > 0)
    coming = years.filter(start_date__gt=year.start_date).order_by("start_date").first()
    step("Next school year created", "Principal", bool(coming), coming.name if coming else "Copy this year: sections, subjects, rules and fees come along.", "/setup?tab=years")
    last = results.filter(decision="graduated", state="applied").count()
    step("Students moved to the next grade", "Principal", total > 0 and moved >= total, f"{moved} of {total} moved" + (f", {last} of them graduated" if last else ""), "/promotion", moved > 0)
    step("Year closed", "Principal", closed, "Closed" if closed else "Close it when every student is moved. Then start the next year.", "/setup?tab=years")
    flat = [s for g in groups for s in g["steps"]]
    first = next((s for s in flat if s["state"] != "done"), None)
    if first:
        first["next"] = True
    return Response({"year": {"id": year.pk, "name": year.name, "status": year.status}, "years": [{"id": y.pk, "name": y.name} for y in years], "done": sum(s["state"] == "done" for s in flat), "total": len(flat), "groups": groups})
