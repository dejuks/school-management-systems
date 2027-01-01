"""The report centre. Each report gives a title, columns and rows; the page and the CSV use the same data."""
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from academics.models import AcademicYear
from accounts.api import OFFICE, audit, csv_response, fail, require
from accounts.models import LoginEvent, Role, User
from assessment.models import SubjectResult, TermResult
from attendance.models import AttendanceRecord
from campuslife.models import Homework, Loan
from finance.models import Invoice, Payment
from finance.views import READ as MONEY, date_range
from hr.models import StaffAttendance
from learning.models import OnlineExam
from operations.models import Item, Rider, Stay
from operations.views import in_stock
from students.models import Enrollment

ALL = OFFICE
REPORTS = {}


def report(key, title, group, roles=ALL, dates=False):
    def add(function):
        REPORTS[key] = {"title": title, "group": group, "roles": roles, "dates": dates, "run": function}
        return function
    return add


def percent(part, whole):
    return f"{part * 100 / whole:.1f}%" if whole else ""


@report("students-by-section", "Students by section", "Students")
def _(year, start, end):
    rows = Enrollment.objects.filter(year=year, status__in=["active", "completed"]).exclude(section=None).values("section__grade_level__name", "section__name", "section__capacity").annotate(
        girls=Count("id", filter=Q(student__sex="F")), boys=Count("id", filter=Q(student__sex="M"))).order_by("section__grade_level__order", "section__name")
    return ["Grade", "Section", "Girls", "Boys", "Total", "Places"], [[r["section__grade_level__name"], r["section__name"], r["girls"], r["boys"], r["girls"] + r["boys"], r["section__capacity"]] for r in rows]


@report("students-by-age", "Students by grade and age", "Students")
def _(year, start, end):
    table, ages = {}, set()
    for e in Enrollment.objects.filter(year=year, status__in=["active", "completed"]).select_related("student", "grade_level"):
        born, day = e.student.birth_date, year.start_date
        age = day.year - born.year - ((day.month, day.day) < (born.month, born.day))
        ages.add(age)
        table.setdefault((e.grade_level.order, e.grade_level.name), {}).setdefault((age, e.student.sex), []).append(1)
    ages = sorted(ages)
    return ["Grade", *[f"{a} {s}" for a in ages for s in ("girls", "boys")]], [[name, *[len(v.get((a, s), [])) for a in ages for s in "FM"]] for (_, name), v in sorted(table.items())]


@report("students-left", "Transferred, withdrawn and graduated students", "Students")
def _(year, start, end):
    rows = Enrollment.objects.filter(year=year).filter(Q(status__in=["transferred", "withdrawn"]) | Q(student__status="graduated")).select_related("student", "grade_level")
    return ["Student number", "Name", "Sex", "Grade", "Status", "Left on"], [[e.student.student_no, e.student.full_name, e.student.sex, e.grade_level.name, e.student.get_status_display(), e.left_on] for e in rows]


@report("campuses", "Students and sections by campus", "Students")
def _(year, start, end):
    rows = year.sections.values("campus__name").annotate(s=Count("id", distinct=True), n=Count("enrollments", filter=Q(enrollments__status="active"))).order_by("campus__name")
    return ["Campus", "Sections", "Students"], [[r["campus__name"] or "No campus", r["s"], r["n"]] for r in rows]


@report("attendance-by-section", "Attendance by section", "Attendance", dates=True)
def _(year, start, end):
    rows = AttendanceRecord.objects.filter(enrollment__year=year, date__range=(start, end)).exclude(enrollment__section=None).values("enrollment__section__grade_level__name", "enrollment__section__name").annotate(
        n=Count("id"), here=Count("id", filter=Q(status__in=AttendanceRecord.ATTENDED)), absent=Count("id", filter=Q(status="absent")), late=Count("id", filter=Q(status="late"))).order_by("enrollment__section__grade_level__order", "enrollment__section__name")
    return ["Grade", "Section", "Records", "Absent", "Late", "Attended"], [[r["enrollment__section__grade_level__name"], r["enrollment__section__name"], r["n"], r["absent"], r["late"], percent(r["here"], r["n"])] for r in rows]


@report("often-absent", "Students absent three days or more", "Attendance", dates=True)
def _(year, start, end):
    rows = Enrollment.objects.filter(year=year, status="active").annotate(n=Count("attendance", filter=Q(attendance__status="absent", attendance__date__range=(start, end)))).filter(n__gte=3).select_related("student", "section__grade_level", "section__stream").order_by("-n")
    return ["Student number", "Name", "Section", "Days absent"], [[e.student.student_no, e.student.full_name, str(e.section or ""), e.n] for e in rows]


@report("staff-attendance", "Staff attendance", "Staff", roles={Role.ADMIN, Role.PRINCIPAL, Role.AUDITOR}, dates=True)
def _(year, start, end):
    rows = StaffAttendance.objects.filter(date__range=(start, end)).values("user__first_name", "user__last_name").annotate(**{k: Count("id", filter=Q(status=k)) for k, _ in StaffAttendance.STATUS}).order_by("user__first_name")
    return ["Name", *[v for _, v in StaffAttendance.STATUS]], [[f"{r['user__first_name']} {r['user__last_name']}", *[r[k] for k, _ in StaffAttendance.STATUS]] for r in rows]


@report("term-results", "Results by section and term", "Examinations")
def _(year, start, end):
    rows = TermResult.objects.filter(term__year=year, published=True).values("term__sequence", "term__name", "enrollment__section__grade_level__name", "enrollment__section__name").annotate(
        n=Count("id"), mean=Avg("average"), none=Count("id", filter=Q(failed=0, incomplete=0)), some=Count("id", filter=Q(failed__gt=0))).order_by("term__sequence", "enrollment__section__grade_level__order", "enrollment__section__name")
    return ["Term", "Grade", "Section", "Students", "Average", "Passed everything", "Failed a subject"], [[r["term__name"], r["enrollment__section__grade_level__name"], r["enrollment__section__name"], r["n"], round(r["mean"], 2) if r["mean"] is not None else "", r["none"], r["some"]] for r in rows]


@report("subject-results", "Results by subject", "Examinations")
def _(year, start, end):
    rows = SubjectResult.objects.filter(sheet__term__year=year, sheet__state="published", status="complete").values("sheet__assignment__curriculum__subject__name").annotate(
        n=Count("id"), mean=Avg("total"), passed=Count("id", filter=Q(passed=True))).order_by("sheet__assignment__curriculum__subject__name")
    return ["Subject", "Results", "Average", "Passed"], [[r["sheet__assignment__curriculum__subject__name"], r["n"], round(r["mean"], 2), percent(r["passed"], r["n"])] for r in rows]


@report("best-students", "Best ten students of each grade", "Examinations")
def _(year, start, end):
    out, count = [], {}
    for r in TermResult.objects.filter(term__year=year, published=True, average__isnull=False).select_related("term", "enrollment__student", "enrollment__grade_level", "enrollment__section__grade_level", "enrollment__section__stream").order_by("term__sequence", "enrollment__grade_level__order", "-average"):
        key = (r.term_id, r.enrollment.grade_level_id)
        count[key] = count.get(key, 0) + 1
        if count[key] <= 10:
            out.append([r.term.name, r.enrollment.grade_level.name, count[key], r.enrollment.student.full_name, str(r.enrollment.section or ""), r.average])
    return ["Term", "Grade", "Place", "Name", "Section", "Average"], out


@report("online-exams", "Online exams", "Examinations")
def _(year, start, end):
    rows = OnlineExam.objects.filter(assignment__section__year=year).select_related("assignment__section__grade_level", "assignment__section__stream", "assignment__curriculum__subject").annotate(n=Count("attempts"), mean=Avg("attempts__score"), full=Avg("attempts__out_of"))
    return ["Exam", "Section", "Subject", "Taken by", "Average"], [[x.title, x.assignment.section.label, x.assignment.curriculum.subject.name, x.n, percent(x.mean, x.full) if x.full else ""] for x in rows]


@report("fees-by-section", "Fees by section", "Finance", roles=MONEY)
def _(year, start, end):
    rows = Invoice.objects.filter(plan__year=year, cancelled=False).values("enrollment__grade_level__name", "enrollment__section__name").annotate(g=Sum("gross"), d=Sum("discount"), p=Sum("paid"), b=Sum("balance")).order_by("enrollment__grade_level__order", "enrollment__section__name")
    return ["Grade", "Section", "Billed", "Discount", "Paid", "Unpaid"], [[r["enrollment__grade_level__name"], r["enrollment__section__name"] or "", r["g"], r["d"], r["p"], r["b"]] for r in rows]


@report("daily-collection", "Fees received by day", "Finance", roles=MONEY, dates=True)
def _(year, start, end):
    names = dict(Payment.METHODS)
    rows = Payment.objects.filter(reversed=False, paid_on__range=(start, end)).values("paid_on", "method").annotate(n=Count("id"), s=Sum("amount")).order_by("paid_on", "method")
    return ["Date", "Method", "Receipts", "Birr"], [[r["paid_on"], names[r["method"]], r["n"], r["s"]] for r in rows]


@report("old-debts", "Unpaid fees of earlier years", "Finance", roles=MONEY)
def _(year, start, end):
    rows = Invoice.objects.filter(balance__gt=0, plan__year__start_date__lt=year.start_date).select_related("enrollment__student", "plan__year")
    return ["Student number", "Name", "Year", "For", "Unpaid"], [[i.enrollment.student.student_no, i.enrollment.student.full_name, i.plan.year.name, i.plan.name, i.balance] for i in rows]


@report("library-loans", "Books on loan", "Library", roles=ALL | {Role.LIBRARIAN})
def _(year, start, end):
    today = timezone.localdate()
    return ["Book", "Borrower", "Issued", "Return before", "Days late"], [[l.book.title, l.borrower, l.issued_on, l.due_on, max(0, (today - l.due_on).days)] for l in Loan.objects.filter(returned_on=None).select_related("book", "student", "staff")]


@report("homework", "Homework by teacher", "Lessons")
def _(year, start, end):
    rows = Homework.objects.filter(assignment__section__year=year).values("created_by__first_name", "created_by__last_name").annotate(n=Count("id", distinct=True), c=Count("checks")).order_by("-n")
    return ["Teacher", "Homework given", "Students checked"], [[f"{r['created_by__first_name']} {r['created_by__last_name']}", r["n"], r["c"]] for r in rows]


@report("stock", "Stock level", "Inventory", roles=ALL | {Role.ACCOUNTANT})
def _(year, start, end):
    return ["Item", "Category", "In stock", "Unit", "Warning level"], [[i.name, i.category.name, in_stock(i), i.unit, i.low_level] for i in Item.objects.select_related("category")]


@report("transport", "Students by bus route", "Transport and hostel")
def _(year, start, end):
    return ["Route", "Stop", "Pickup", "Student number", "Name"], [[r.stop.route.name, r.stop.name, f"{r.stop.pickup:%H:%M}", r.student.student_no, r.student.full_name] for r in Rider.objects.select_related("stop__route", "student")]


@report("hostel", "Students by hostel room", "Transport and hostel")
def _(year, start, end):
    return ["Hostel", "Room", "Student number", "Name", "Since"], [[s.room.hostel.name, s.room.number, s.student.student_no, s.student.full_name, s.start] for s in Stay.objects.filter(end=None).select_related("room__hostel", "student")]


@report("sign-ins", "Sign-ins", "System", roles={Role.ADMIN, Role.AUDITOR}, dates=True)
def _(year, start, end):
    rows = LoginEvent.objects.filter(at__date__range=(start, end)).order_by("-id")[:1000]
    return ["Time", "Username", "Result", "Address"], [[f"{timezone.localtime(r.at):%Y-%m-%d %H:%M}", r.username, "Signed in" if r.success else "Wrong password", r.ip] for r in rows]


@api_view(["GET"])
def report_list(request):
    return Response([{"key": k, "title": r["title"], "group": r["group"], "dates": r["dates"]} for k, r in REPORTS.items() if request.user.has_role(*r["roles"])])


@api_view(["GET"])
def report_run(request, key):
    chosen = REPORTS.get(key) or fail("This report does not exist.")
    require(request.user, chosen["roles"])
    p = request.query_params
    year = get_object_or_404(AcademicYear, pk=p["year"]) if p.get("year") else AcademicYear.objects.filter(status="active").first() or AcademicYear.objects.first()
    if not year:
        fail("Create an academic year first.")
    start, end = date_range(p)
    columns, rows = chosen["run"](year, start, end)
    if p.get("csv"):
        audit(request, "export", entity="Report", summary=f"{chosen['title']}, {year}")
        return csv_response(f"{key}.csv", [["Report", chosen["title"]], ["Academic year", year.name], *([["From", start], ["To", end]] if chosen["dates"] else []), ["Generated", f"{timezone.localtime():%Y-%m-%d %H:%M}"], [], columns, *rows])
    return Response({"title": chosen["title"], "year": year.name, "dates": chosen["dates"], "columns": columns, "rows": rows})
