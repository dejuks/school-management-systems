import datetime

from django.db import transaction
from django.db.models import Count, F, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from academics.models import School, TeachingAssignment
from academics.views import ensure_open, model_serializer, ro
from accounts.api import OFFICE, STAFF, BaseViewSet, audit, fail, notify, require, snapshot
from accounts.models import Role, User
from connect.jobs import tell_event
from connect.tell import Teller
from students.access import visible_students
from students.models import Enrollment, Student, normalize_phone
from students.views import parse_date

from .models import Book, CallLog, Enquiry, Event, Homework, HomeworkCheck, Loan, Material, Notice, PostItem, Visitor

FAMILY = {Role.PARENT, Role.STUDENT}
EVERYONE = STAFF | FAMILY
DESK = {Role.RECEPTIONIST, Role.REGISTRAR, Role.PRINCIPAL, Role.ADMIN}
LIBRARY = {Role.LIBRARIAN}
MAX_FILE = 10 * 1024 * 1024
SIGNATURES = {"pdf": b"%PDF", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff", "png": b"\x89PNG", "docx": b"PK\x03\x04", "xlsx": b"PK\x03\x04", "pptx": b"PK\x03\x04"}


def checked_file(upload):
    suffix = upload.name.rsplit(".", 1)[-1].lower()
    head = upload.read(8)
    upload.seek(0)
    if suffix not in SIGNATURES or not head.startswith(SIGNATURES[suffix]):
        fail("Only PDF, Word, Excel, PowerPoint, JPG and PNG files are accepted.")
    if upload.size > MAX_FILE:
        fail("The file must be smaller than 10 MB.")
    return {"file": upload, "file_name": upload.name[:160]}


def send_file(obj):
    if not obj.file:
        fail("There is no file here.")
    response = FileResponse(obj.file.open("rb"), as_attachment=True, filename=obj.file_name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


def family_enrollments(user):
    """Active enrollments of the signed-in student, or of the parent's children."""
    return Enrollment.objects.filter(status="active").filter(
        Q(student__user=user) | Q(student__guardian_links__guardian__user=user, student__guardian_links__portal_access=True)
    ).distinct()


@api_view(["GET"])
def student_lookup(request):
    """Name search for the finance office, library and reception. Gives only what identifies a student."""
    wide = OFFICE | {Role.ACCOUNTANT, Role.LIBRARIAN, Role.RECEPTIONIST}
    require(request.user, wide | {Role.TEACHER})
    words = request.query_params.get("q", "").split()
    if not words:
        return Response([])
    students = Student.objects.prefetch_related("enrollments__year", "enrollments__grade_level", "enrollments__section__grade_level", "enrollments__section__stream")
    if not request.user.has_role(*wide):
        students = students.filter(pk__in=visible_students(request.user))
    for w in words:
        students = students.filter(Q(first_name__icontains=w) | Q(father_name__icontains=w) | Q(grandfather_name__icontains=w) | Q(student_no__icontains=w))
    result = []
    for s in students[:20]:
        now = max(s.enrollments.all(), key=lambda e: (e.year.status == "active", e.year.start_date), default=None)
        result.append({"id": s.pk, "name": s.full_name, "student_no": s.student_no, "status": s.status, "class": now and str(now.section or now.grade_level)})
    return Response(result)


@api_view(["GET"])
def staff_lookup(request):
    require(request.user, LIBRARY | OFFICE | {Role.ACCOUNTANT})
    people = User.objects.filter(is_active=True, role_links__role__in=STAFF).distinct().order_by("first_name", "last_name")
    return Response([{"id": u.pk, "name": u.display_name} for u in people])


# ---------- Front office ----------


class DeskViewSet(BaseViewSet):
    read_roles, write_roles = DESK | {Role.AUDITOR}, DESK


def phone_field():
    def validate_phone(self, value):
        phone = normalize_phone(value)
        if value and len(phone) < 9:
            raise serializers.ValidationError("Enter a full phone number, for example 0911234567.")
        return phone
    return validate_phone


class EnquiryViewSet(DeskViewSet):
    queryset = Enquiry.objects.select_related("grade_level")
    serializer_class = model_serializer(Enquiry, grade_name=ro("grade_level.name"), status_label=ro("get_status_display"), source_label=ro("get_source_display"), validate_phone=phone_field())
    filters = {"status": "status"}


class VisitorViewSet(DeskViewSet):
    queryset = Visitor.objects.all()
    serializer_class = model_serializer(Visitor, validate_phone=phone_field())

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "list":
            qs = qs.filter(Q(left=None) | Q(arrived__date__gte=timezone.localdate() - datetime.timedelta(days=90)))
        return qs

    @action(detail=True, methods=["post"])
    def leave(self, request, pk=None):
        visitor = self.get_object()
        if visitor.left:
            fail("This visitor has already left.")
        visitor.left = timezone.now()
        visitor.save(update_fields=["left"])
        audit(request, "visitor_left", visitor)
        return Response(self.get_serializer(visitor).data)


class CallLogViewSet(DeskViewSet):
    queryset = CallLog.objects.all()
    serializer_class = model_serializer(CallLog, direction_label=ro("get_direction_display"), validate_phone=phone_field())


class PostItemViewSet(DeskViewSet):
    queryset = PostItem.objects.all()
    serializer_class = model_serializer(PostItem, direction_label=ro("get_direction_display"))


# ---------- Library ----------


class BookViewSet(BaseViewSet):
    queryset = Book.objects.select_related("subject").annotate(out=Count("loans", filter=Q(loans__returned_on=None)))
    serializer_class = model_serializer(Book, subject_name=ro("subject.name"), out=serializers.IntegerField(read_only=True, default=0))
    read_roles, write_roles = EVERYONE, LIBRARY

    def get_queryset(self):
        qs = super().get_queryset()
        for w in self.request.query_params.get("q", "").split():
            qs = qs.filter(Q(title__icontains=w) | Q(author__icontains=w) | Q(isbn__icontains=w) | Q(subject__name__icontains=w))
        return qs

    def check_write(self, obj=None, data=None):
        if obj and data and "copies" in data and data["copies"] < obj.loans.filter(returned_on=None).count():
            fail("More copies are on loan than this number.")


class LoanSerializer(serializers.ModelSerializer):
    book_title = ro("book.title")
    borrower = ro("borrower")
    borrower_no = ro("student.student_no")
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        exclude = ["issued_by"]
        read_only_fields = ["issued_on", "returned_on", "fine", "fine_paid"]

    def get_overdue(self, obj):
        return max(0, ((obj.returned_on or timezone.localdate()) - obj.due_on).days)


class LoanViewSet(BaseViewSet):
    queryset = Loan.objects.select_related("book", "student", "staff")
    serializer_class = LoanSerializer
    read_roles, write_roles = EVERYONE, LIBRARY
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs, user, state = super().get_queryset(), self.request.user, self.request.query_params.get("state")
        if not user.has_role(*LIBRARY, Role.PRINCIPAL, Role.ADMIN, Role.AUDITOR):
            qs = qs.filter(Q(staff=user) | Q(student__in=family_enrollments(user).values("student")))
        if state == "out":
            qs = qs.filter(returned_on=None)
        elif state == "overdue":
            qs = qs.filter(returned_on=None, due_on__lt=timezone.localdate())
        elif state == "fines":
            qs = qs.filter(fine__gt=0, fine_paid=False)
        return qs[:500] if self.action == "list" else qs

    @transaction.atomic
    def perform_create(self, serializer):
        school, today, data = School.get(), timezone.localdate(), serializer.validated_data
        book = Book.objects.select_for_update().get(pk=data["book"].pk)
        student, staff = data.get("student"), data.get("staff")
        if bool(student) == bool(staff):
            fail("Choose one borrower: a student or a staff member.")
        if student and student.status != "active":
            fail("This student is no longer active.")
        if staff and (not staff.is_active or not staff.has_role(*STAFF)):
            fail("Choose an active staff member.")
        if book.loans.filter(returned_on=None).count() >= book.copies:
            fail("Every copy of this book is on loan.")
        mine = Loan.objects.filter(student=student, staff=staff, returned_on=None)
        if mine.filter(book=book).exists():
            fail("This person already has a copy of this book.")
        if student and mine.count() >= school.library_max_loans:
            fail(f"This student already has {school.library_max_loans} books.")
        if data["due_on"] < today:
            fail("The return date is in the past.")
        loan = serializer.save(issued_on=today, issued_by=self.request.user)
        audit(self.request, "book_issue", loan, after=snapshot(loan))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def give_back(self, request, pk=None):
        loan = Loan.objects.select_for_update().get(pk=self.get_object().pk)
        if loan.returned_on:
            fail("This book is already returned.")
        loan.returned_on = timezone.localdate()
        late = (loan.returned_on - loan.due_on).days
        loan.fine = max(0, late) * School.get().library_fine
        loan.save()
        audit(request, "book_return", loan, after={"days_late": max(0, late), "fine": loan.fine})
        return Response(self.get_serializer(loan).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def renew(self, request, pk=None):
        loan = Loan.objects.select_for_update().get(pk=self.get_object().pk)
        if loan.returned_on:
            fail("This book is already returned.")
        before = loan.due_on
        loan.due_on = timezone.localdate() + datetime.timedelta(days=School.get().library_days)
        loan.save(update_fields=["due_on"])
        audit(request, "book_renew", loan, before={"due": before}, after={"due": loan.due_on})
        return Response(self.get_serializer(loan).data)

    @action(detail=True, methods=["post"])
    def fine_paid(self, request, pk=None):
        loan = self.get_object()
        if loan.fine <= 0 or loan.fine_paid:
            fail("There is no fine to pay.")
        loan.fine_paid = True
        loan.save(update_fields=["fine_paid"])
        audit(request, "book_fine_paid", loan, after={"fine": loan.fine})
        return Response(self.get_serializer(loan).data)


# ---------- Homework and study material ----------


class HomeworkSerializer(serializers.ModelSerializer):
    section = serializers.IntegerField(source="assignment.section_id", read_only=True)
    section_label = ro("assignment.section.label")
    subject_name = ro("assignment.curriculum.subject.name")
    teacher_name = ro("assignment.teacher.display_name")
    checked = serializers.IntegerField(read_only=True, default=0)
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Homework
        exclude = ["file", "created_by"]
        read_only_fields = ["file_name"]

    def get_mine(self, obj):
        """For families: how each of their own children did."""
        family = self.context.get("family")
        if not family:
            return []
        checks = {c.enrollment_id: c for c in obj.checks.all()}
        return [{"name": e.student.first_name, "status": checks[e.pk].status if e.pk in checks else None, "note": checks[e.pk].note if e.pk in checks else ""}
                for e in family if e.section_id == obj.assignment.section_id]

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        if get("due_on") < get("given_on"):
            raise serializers.ValidationError({"due_on": "The due date comes before the day it is given."})
        return data


class HomeworkViewSet(BaseViewSet):
    queryset = Homework.objects.select_related(
        "assignment__section__grade_level", "assignment__section__stream", "assignment__section__year", "assignment__curriculum__subject", "assignment__teacher"
    ).prefetch_related("checks").annotate(checked=Count("checks"))
    serializer_class = HomeworkSerializer
    read_roles, write_roles = EVERYONE, {Role.TEACHER}
    filters = {"section": "assignment__section_id", "assignment": "assignment_id"}

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        if user.is_authenticated and user.has_role(*FAMILY):
            context["family"] = list(family_enrollments(user).select_related("student"))
        return context

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if not user.has_role(*OFFICE):
            rule = Q(assignment__section__in=family_enrollments(user).values("section"))
            if user.has_role(Role.TEACHER):
                rule |= Q(assignment__teacher=user) | Q(assignment__section__homeroom_teacher=user)
            qs = qs.filter(rule)
        return qs[:300] if self.action == "list" else qs

    def check_write(self, obj=None, data=None):
        for assignment in filter(None, [obj and obj.assignment, (data or {}).get("assignment")]):
            ensure_open(assignment.section.year)
            if assignment.teacher_id != self.request.user.id:
                raise PermissionDenied("You can only give homework to your own classes.")

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        upload = self.request.FILES.get("file")
        work = serializer.save(created_by=self.request.user, **(checked_file(upload) if upload else {}))
        audit(self.request, "homework_add", work)
        teller, subject = Teller(self.request.user), str(work.assignment.curriculum.subject)
        for e in Enrollment.objects.filter(section=work.assignment.section, status="active").select_related("student__user"):
            teller.family("homework", e.student, f"Homework: {subject}", f"{work.title}, due {work.due_on}", "/homework", title=f"{subject}: {work.title}", date=f"{work.due_on:%d/%m/%Y}")

    def students(self, work):
        rows = Enrollment.objects.filter(section=work.assignment.section, status__in=["active", "completed"]).select_related("student")
        item = work.assignment.curriculum
        return rows if item.mandatory else rows.filter(electives=item)

    @action(detail=True, methods=["get", "put"])
    @transaction.atomic
    def checks(self, request, pk=None):
        work = self.get_object()
        if not request.user.has_role(*STAFF):
            raise PermissionDenied("Only teachers can open this list.")
        if request.method == "PUT":
            self.check_write(obj=work)
            allowed = set(self.students(work).values_list("id", flat=True))
            for row in request.data.get("rows", []):
                if row.get("enrollment") not in allowed:
                    fail("A student in the list is not in this class.")
                if not row.get("status"):
                    HomeworkCheck.objects.filter(homework=work, enrollment_id=row["enrollment"]).delete()
                    continue
                if row["status"] not in ("done", "late", "partly", "missing"):
                    fail("Choose done, late, partly done or not done.")
                HomeworkCheck.objects.update_or_create(homework=work, enrollment_id=row["enrollment"], defaults={"status": row["status"], "note": str(row.get("note") or "")[:200]})
            audit(request, "homework_check", work)
        done = {c.enrollment_id: c for c in HomeworkCheck.objects.filter(homework=work)}
        return Response({
            "homework": self.get_serializer(work).data, "can_edit": work.assignment.teacher_id == request.user.id,
            "rows": [{"enrollment": e.pk, "name": e.student.full_name, "status": done[e.pk].status if e.pk in done else "", "note": done[e.pk].note if e.pk in done else ""} for e in self.students(work)],
        })

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        return send_file(self.get_object())


class MaterialSerializer(serializers.ModelSerializer):
    grade_name = ro("grade_level.name")
    subject_name = ro("subject.name")
    kind_label = ro("get_kind_display")
    created_name = ro("created_by.display_name")
    own = serializers.SerializerMethodField()

    class Meta:
        model = Material
        exclude = ["file", "created_by"]
        read_only_fields = ["file_name"]

    def get_own(self, obj):
        return obj.created_by_id == self.context["request"].user.id


class MaterialViewSet(BaseViewSet):
    queryset = Material.objects.select_related("grade_level", "subject", "created_by")
    serializer_class = MaterialSerializer
    read_roles, write_roles = EVERYONE, {Role.TEACHER, Role.DIRECTOR, Role.PRINCIPAL}
    filters = {"grade_level": "grade_level_id", "subject": "subject_id", "kind": "kind"}
    http_method_names = ["get", "post", "delete"]

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if not user.has_role(*STAFF):
            qs = qs.filter(Q(grade_level=None) | Q(grade_level__in=family_enrollments(user).values("grade_level")))
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        upload = self.request.FILES.get("file")
        link = serializer.validated_data.get("link")
        if not upload and not link:
            fail("Choose a file or write a link.")
        if link and not link.startswith("https://"):
            fail("The link must start with https://")
        audit(self.request, "material_add", serializer.save(created_by=self.request.user, **(checked_file(upload) if upload else {})))

    def check_write(self, obj=None, data=None):
        if obj and obj.created_by_id != self.request.user.id and not self.request.user.has_role(Role.DIRECTOR, Role.PRINCIPAL):
            raise PermissionDenied("Only the person who added this file can delete it.")

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        return send_file(self.get_object())


# ---------- Notices and calendar ----------


def for_audience(qs, user):
    if user.has_role(*STAFF) and user.has_role(*FAMILY):
        return qs
    return qs.exclude(audience="families" if user.has_role(*STAFF) else "staff")


class NoticeViewSet(BaseViewSet):
    queryset = Notice.objects.select_related("grade_level", "created_by")
    serializer_class = model_serializer(Notice, grade_name=ro("grade_level.name"), audience_label=ro("get_audience_display"), created_name=ro("created_by.display_name"))
    read_roles, write_roles = EVERYONE, {Role.ADMIN, Role.PRINCIPAL, Role.DIRECTOR, Role.REGISTRAR, Role.RECEPTIONIST}

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.has_role(*self.write_roles):
            return qs
        qs = for_audience(qs, user).filter(show_from__lte=timezone.localdate())
        if not user.has_role(*STAFF):
            qs = qs.filter(Q(grade_level=None) | Q(grade_level__in=family_enrollments(user).values("grade_level")))
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        notice = serializer.save(created_by=self.request.user)
        audit(self.request, "notice_add", notice)
        if notice.show_from > timezone.localdate():
            return
        users = set()
        if notice.audience != "staff":
            active = Enrollment.objects.filter(status="active", year__status="active")
            Teller(self.request.user).families("notice", active.filter(grade_level=notice.grade_level) if notice.grade_level_id else active,
                                               notice.title, notice.text[:300], "/notices", title=notice.title, note=notice.text[:300])
        if notice.audience != "families":
            users |= set(User.objects.filter(is_active=True, role_links__role__in=STAFF))
        notify(users - {self.request.user}, notice.title, notice.text[:300], "/notices")


class EventViewSet(BaseViewSet):
    queryset = Event.objects.all()
    serializer_class = model_serializer(Event, kind_label=ro("get_kind_display"), audience_label=ro("get_audience_display"))
    read_roles, write_roles = EVERYONE, {Role.ADMIN, Role.PRINCIPAL, Role.DIRECTOR}

    def get_queryset(self):
        qs, p = for_audience(super().get_queryset(), self.request.user), self.request.query_params
        if self.action == "list" and p.get("from") and p.get("to"):
            qs = qs.filter(start__lte=parse_date(p["to"]), end__gte=parse_date(p["from"]))
        return qs

    def check_write(self, obj=None, data=None):
        if data:
            get = lambda f: data.get(f, getattr(obj, f, None))
            if get("end") < get("start"):
                fail("The last day comes before the first day.")

    @transaction.atomic
    def perform_create(self, serializer):
        """Families hear about a date at once, and again before the day (connect/jobs.py)."""
        super().perform_create(serializer)
        event = serializer.instance
        if event.audience != "staff" and event.end >= timezone.localdate():
            teller = Teller(self.request.user)
            tell_event(teller, event)
            if (event.start - timezone.localdate()).days <= (teller.rules["meeting"].days or 0):
                teller._once(f"event:{event.pk}:{event.start}")  # no second message on the same day


def desk_tasks(user):
    """(count, text, link) lines for the home page."""
    today = timezone.localdate()
    if user.has_role(Role.RECEPTIONIST):
        yield Enquiry.objects.filter(status="open", follow_up__lte=today).count(), "enquiries to follow up", "/front-office"
        yield Visitor.objects.filter(left=None).count(), "visitors still inside", "/front-office?tab=visitors"
    if user.has_role(Role.LIBRARIAN):
        yield Loan.objects.filter(returned_on=None, due_on__lt=today).count(), "overdue books", "/library?tab=loans&state=overdue"
        yield Loan.objects.filter(returned_on=None).count(), "books on loan", "/library?tab=loans"
        yield Book.objects.annotate(out=Count("loans", filter=Q(loans__returned_on=None))).filter(out__gte=F("copies"), copies__gt=0).count(), "books with no copy left", "/library"
