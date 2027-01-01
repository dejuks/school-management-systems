from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import School, Section, Term
from academics.views import ensure_open
from accounts.api import OFFICE, audit, fail, require
from accounts.models import Role
from connect.tell import Teller
from students.access import teaches_section
from students.models import Enrollment
from students.views import parse_date

from .models import AttendanceRecord


def attendance_counts(enrollments, start=None, end=None):
    """{enrollment_id: {present, absent, ..., days, percent}} in one query."""
    rows = AttendanceRecord.objects.filter(enrollment__in=enrollments)
    if start:
        rows = rows.filter(date__gte=start)
    if end:
        rows = rows.filter(date__lte=end)
    result = {}
    for row in rows.values("enrollment", "status").annotate(n=Count("id")).order_by():
        result.setdefault(row["enrollment"], {})[row["status"]] = row["n"]
    for counts in result.values():
        days = sum(counts.values())
        attended = sum(counts.get(s, 0) for s in AttendanceRecord.ATTENDED)
        counts["days"] = days
        counts["percent"] = round(attended * 100 / days, 1)
    return result


def _section(request, params):
    section = get_object_or_404(Section.objects.select_related("year", "grade_level", "stream"), pk=params.get("section"))
    if not request.user.has_role(*OFFICE) and not (
        request.user.has_role("teacher") and teaches_section(request.user, section)
    ):
        raise PermissionDenied("You are not assigned to this section.")
    return section


def tell_attendance(teller, enrollment, status, date, at=""):
    student, words = enrollment.student, dict(AttendanceRecord.STATUS)[status].lower()
    teller.family("attendance", student, f"{student.first_name} was {words} on {date}{at}", "" if status == "present" else "Contact the homeroom teacher if you did not expect this.",
                  f"/family/{student.pk}", student_too=False, status=words + at, date=f"{date:%d/%m/%Y}", klass=str(enrollment.section or ""))


class AttendanceView(APIView):
    """The daily register of one section."""

    def get(self, request):
        section = _section(request, request.query_params)
        date = parse_date(request.query_params.get("date") or timezone.localdate())
        students = Enrollment.objects.filter(section=section, enrolled_on__lte=date).filter(
            Q(left_on=None) | Q(left_on__gt=date)
        ).select_related("student")
        marked = {r.enrollment_id: r for r in AttendanceRecord.objects.filter(enrollment__in=students, date=date)}
        from hr.models import LeaveRequest

        away = set(LeaveRequest.objects.filter(status="approved", start__lte=date, end__gte=date).exclude(student=None).values_list("student_id", flat=True))
        return Response({
            "section": section.label,
            "date": date,
            "submitted": bool(marked),
            "locked": self.is_late(date),
            "rows": [{
                "enrollment": e.id, "student_no": e.student.student_no, "name": e.student.full_name, "sex": e.student.sex,
                "leave": e.student_id in away,
                "status": marked[e.id].status if e.id in marked else None,
                "note": marked[e.id].note if e.id in marked else "",
            } for e in students],
        })

    @staticmethod
    def is_late(date):
        return (timezone.localdate() - date).days > School.get().attendance_edit_days

    @transaction.atomic
    def put(self, request):
        section = _section(request, request.data)
        ensure_open(section.year)
        user = request.user
        date = parse_date(request.data.get("date"))
        reason = str(request.data.get("reason", "")).strip()
        if date > timezone.localdate():
            fail("Attendance cannot be recorded for a future date.")
        if not section.year.start_date <= date <= section.year.end_date:
            fail(f"This date is outside {section.year}.")
        if date.weekday() == 6:
            fail("This date is a Sunday.")
        supervisor = user.has_role("principal", "director")
        if not supervisor and not (user.has_role("teacher") and teaches_section(user, section)):
            raise PermissionDenied("Only this section's teachers can record attendance.")
        if self.is_late(date):
            if not supervisor:
                raise PermissionDenied("This day is locked. Ask the academic director to correct it.")
            if not reason:
                fail("This day is locked. Write the reason for the correction.")
        students = {e.id: e for e in Enrollment.objects.filter(section=section).select_related("student")}
        existing = {r.enrollment_id: r for r in AttendanceRecord.objects.filter(enrollment__in=students, date=date)}
        valid = dict(AttendanceRecord.STATUS)
        changes, teller = {}, Teller(user)
        fresh = (timezone.localdate() - date).days <= 7  # correcting an old day is not news
        for row in request.data.get("rows", []):
            enrollment = students.get(row.get("enrollment"))
            if not enrollment:
                fail("A student in the list is not in this section.")
            if row.get("status") not in valid:
                fail(f"Choose a status for {enrollment.student}.")
            old = existing.get(enrollment.id)
            note = str(row.get("note") or "")[:200]
            if old and (old.status, old.note) == (row["status"], note):
                continue
            AttendanceRecord.objects.update_or_create(
                enrollment=enrollment, date=date,
                defaults={"status": row["status"], "note": note, "recorded_by": user},
            )
            changes[enrollment.student.student_no] = [old.status if old else None, row["status"]]
            if fresh and not (old and old.status == row["status"]) and (row["status"] in ("absent", "late") or teller.rules["attendance"].everyone):
                tell_attendance(teller, enrollment, row["status"], date)
        if changes:
            corrected = {k: v for k, v in changes.items() if v[0]}
            audit(request, "attendance_correct" if corrected else "attendance_record", section, after=corrected or
                  {"students": len(changes)}, reason=reason, summary=f"{section}, {date}")
        return self.get_response(section, date, len(changes))

    @staticmethod
    def get_response(section, date, changed):
        return Response({"section": section.label, "date": date, "changed": changed})


@api_view(["GET"])
def summary(request):
    """Totals per student for a term, or for the whole year."""
    section = _section(request, request.query_params)
    start = end = None
    if request.query_params.get("term"):
        term = get_object_or_404(Term, pk=request.query_params["term"], year=section.year)
        start, end = term.start_date, term.end_date
    students = Enrollment.objects.filter(section=section).select_related("student")
    counts = attendance_counts(students, start, end)
    return Response([{
        "enrollment": e.id, "student_no": e.student.student_no, "name": e.student.full_name, **counts.get(e.id, {"days": 0}),
    } for e in students])


@api_view(["POST"])
@transaction.atomic
def scan(request):
    """One ID card read at the gate. Present, or late after the school's time. Never changes a mark that is already there."""
    require(request.user, {Role.TEACHER, Role.DIRECTOR, Role.PRINCIPAL, Role.RECEPTIONIST, Role.REGISTRAR})
    code = str(request.data.get("code", "")).strip()
    enrollment = Enrollment.objects.filter(student__student_no__iexact=code, year__status="active", status="active").select_related("student", "section__grade_level", "section__stream", "year").first()
    if not enrollment:
        fail(f"No active student has the card {code[:40]}.")
    now = timezone.localtime()
    if now.weekday() == 6 or not enrollment.year.start_date <= now.date() <= enrollment.year.end_date:
        fail("Today is not a school day.")
    status = "late" if now.time() > School.get().late_after else "present"
    record, created = AttendanceRecord.objects.get_or_create(enrollment=enrollment, date=now.date(), defaults={"status": status, "recorded_by": request.user, "note": f"Card {now:%H:%M}"})
    if created:
        audit(request, "attendance_scan", record, summary=f"{enrollment.student}, {status}")
        if status == "late":
            tell_attendance(Teller(request.user), enrollment, "late", now.date(), f" at {now:%H:%M}")
        elif (teller := Teller(request.user)).rules["attendance"].everyone:
            tell_attendance(teller, enrollment, "present", now.date(), f" at {now:%H:%M}")
    return Response({"name": enrollment.student.full_name, "section": str(enrollment.section or ""), "status": record.status, "new": created, "time": f"{now:%H:%M}"})
