import csv
import datetime
import io

from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from academics.models import AcademicYear, GradeLevel, School, Section, Stream
from academics.views import ensure_open, model_serializer, ro
from accounts.api import OFFICE, REGISTRY, STAFF, BaseViewSet, Pages, audit, csv_response, fail, require, snapshot
from accounts.crud import crud
from accounts.models import Role

from .access import only_teaches, taught, visible_enrollments, visible_students
from .models import RELATIONSHIPS, Application, Document, Enrollment, Guardian, House, Student, StudentCategory, StudentEvent, StudentGuardian, normalize_phone
from .registration import may_register, open_duties, registered_by
from .services import (
    check_section, create_family_logins, enroll, find_section, link_guardian, log_event, next_application_no,
    next_student_no, possible_duplicates,
)

MAX_FILE = 5 * 1024 * 1024
FILE_SIGNATURES = {".pdf": b"%PDF", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG"}


def parse_date(value, label="date"):
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        fail(f"Enter the {label} as YYYY-MM-DD.")


StudentCategoryViewSet = crud(StudentCategory, read=STAFF, write=REGISTRY | {Role.ADMIN})
HouseViewSet = crud(House, read=STAFF, write=REGISTRY | {Role.ADMIN})


# ---------- Admission ----------


class ApplicationSerializer(serializers.ModelSerializer):
    full_name = ro("full_name")
    year_name = ro("year.name")
    grade_name = ro("grade_level.name")
    stream_name = ro("stream.name")
    status_label = ro("get_status_display")
    moves = serializers.SerializerMethodField()
    duplicates = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = "__all__"

    def get_moves(self, obj):
        labels = dict(Application.STATUS)
        return [{"status": s, "label": labels[s]} for s in Application.MOVES[obj.status]]

    def get_duplicates(self, obj):
        if self.context.get("detail") and obj.status != "enrolled":
            return possible_duplicates(obj.first_name, obj.father_name, obj.birth_date, obj.guardian_phone, obj.pk)
        return []

    def validate_guardian_phone(self, value):
        phone = normalize_phone(value)
        if len(phone) < 9:
            raise serializers.ValidationError("Enter a full phone number, for example 0911234567.")
        return phone

    def validate_birth_date(self, value):
        if value >= timezone.localdate():
            raise serializers.ValidationError("The birth date must be in the past.")
        return value

    def validate(self, data):
        grade = data.get("grade_level", getattr(self.instance, "grade_level", None))
        stream = data.get("stream", getattr(self.instance, "stream", None))
        if grade and grade.uses_streams and not stream:
            raise serializers.ValidationError({"stream": f"Choose a stream for {grade}."})
        return data


class ApplicationViewSet(BaseViewSet):
    queryset = Application.objects.select_related("year", "grade_level", "stream", "student")
    serializer_class = ApplicationSerializer
    read_roles = OFFICE
    write_roles = REGISTRY
    filters = {"status": "status", "year": "year_id", "grade_level": "grade_level_id"}
    pagination_class = Pages
    http_method_names = ["get", "post", "patch"]

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "detail": self.action == "retrieve"}

    def get_queryset(self):
        qs, q = super().get_queryset(), self.request.query_params.get("q")
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) | Q(father_name__icontains=q) | Q(application_no__icontains=q)
                | Q(guardian_phone__icontains=q)
            )
        return qs

    def check_write(self, obj=None, data=None):
        if obj and obj.status == "enrolled":
            fail("This applicant is already enrolled. Change the student record instead.")
        if data and data.get("year"):
            ensure_open(data["year"])

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        obj = serializer.save(application_no=next_application_no(serializer.validated_data["year"]))
        audit(self.request, "create", obj, after=snapshot(obj))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def move(self, request, pk=None):
        application = self.get_object()
        target, note = request.data.get("status"), str(request.data.get("note", "")).strip()
        if target not in Application.MOVES[application.status]:
            fail("The application cannot move to that status from here.")
        if target in ("rejected", "waitlisted") and not note:
            fail("Write the reason for this decision.")
        before = {"status": application.status}
        application.status = target
        if note:
            application.decision_note = note
        if request.data.get("offer_expires"):
            application.offer_expires = parse_date(request.data["offer_expires"], "offer expiry")
        application.save()
        audit(request, "application_decision", application, before=before, after={"status": target}, reason=note)
        return Response(self.get_serializer(application).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def enroll(self, request, pk=None):
        """Turn an accepted applicant into a student: nothing is typed twice (FR-019)."""
        application = Application.objects.select_for_update().get(pk=self.get_object().pk)
        if application.status != "offered":
            fail("Only an accepted applicant can be enrolled.")
        if application.offer_expires and application.offer_expires < timezone.localdate():
            fail("The offer has expired. Set a new expiry date first.")
        student, logins = admit(request, application)
        return Response({"student": student.id, "student_no": student.student_no, "logins": logins}, status=201)


def welcome(enrollment, tell=True):
    """After any enrollment: the fees of registration, and a word to the family."""
    from connect.tell import Teller
    from finance.services import bill_registration

    bill_registration(enrollment)
    if tell:
        student = enrollment.student
        Teller().family("registered", student, f"{student.first_name} is registered", f"{enrollment.section or enrollment.grade_level}, student number {student.student_no}.",
                        f"/family/{student.pk}", number=student.student_no, klass=str(enrollment.section or enrollment.grade_level))


def admit(request, application):
    """The one way from an application to a student, for the admission steps and for direct registration."""
    same = [d for d in possible_duplicates(
        application.first_name, application.father_name, application.birth_date, application.guardian_phone,
        application.pk,
    ) if d["type"] == "student"]
    if same and not request.data.get("confirm_not_duplicate"):
        raise ValidationError({"detail": "A student with these details already exists.", "duplicates": same})
    section = None
    if request.data.get("section"):
        section = get_object_or_404(Section, pk=request.data["section"])
    shared = ["first_name", "father_name", "grandfather_name", "sex", "birth_date", "birth_place", "nationality",
              "mother_name", "address", "previous_school"]
    student = Student.objects.create(
        student_no=next_student_no(), **{f: getattr(application, f) for f in shared}
    )
    link_guardian(
        student, name=application.guardian_name, phone=application.guardian_phone,
        email=application.guardian_email, relationship=application.guardian_relationship, primary=True,
    )
    application.documents.update(student=student)
    date = request.data.get("enrolled_on")
    enrollment = enroll(
        student, application.year, application.grade_level, section=section, stream=application.stream,
        entry="transfer_in" if application.previous_school else "new",
        enrolled_on=parse_date(date, "enrollment date") if date else None, user=request.user,
    )
    application.student, application.status = student, "enrolled"
    application.save()
    logins = create_family_logins(student) if request.data.get("create_logins", True) else []
    welcome(enrollment)
    audit(request, "enroll", student, after={"application": application.application_no, "enrollment": enrollment.pk})
    return student, logins


@api_view(["GET"])
@permission_classes([AllowAny])
def public_options(request):
    """Only what the public application form needs."""
    from network.views import logo_url

    school = School.get()
    return Response({
        "school": {"name": school.name, "code": school.code, "logo": logo_url(school), "theme": school.theme, "motto": school.motto, "phone": school.phone},
        "open": school.accept_applications,
        "years": list(AcademicYear.objects.exclude(status="closed").values("id", "name")),
        "grade_levels": list(GradeLevel.objects.values("id", "name", "uses_streams")),
        "streams": list(Stream.objects.values("id", "name")),
        "relationships": [{"id": k, "name": v} for k, v in RELATIONSHIPS],
    })


class PublicApplyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "apply"
    FIELDS = ["year", "grade_level", "stream", "first_name", "father_name", "grandfather_name", "sex", "birth_date",
              "birth_place", "mother_name", "address", "previous_school", "previous_average", "guardian_name",
              "guardian_phone", "guardian_email", "guardian_relationship"]

    @transaction.atomic
    def post(self, request):
        if not School.get().accept_applications:
            fail("The school is not accepting online applications now.")
        serializer = ApplicationSerializer(data={k: request.data[k] for k in self.FIELDS if k in request.data})
        serializer.is_valid(raise_exception=True)
        ensure_open(serializer.validated_data["year"])
        application = serializer.save(online=True, application_no=next_application_no(serializer.validated_data["year"]))
        audit(request, "online_application", application)
        return Response({"application_no": application.application_no}, status=201)


# ---------- Students ----------


class GuardianLinkSerializer(serializers.ModelSerializer):
    guardian_id = serializers.IntegerField(read_only=True)
    name = ro("guardian.full_name")
    phone = ro("guardian.phone")
    email = ro("guardian.email")
    username = ro("guardian.user.username")
    relationship_label = ro("get_relationship_display")

    class Meta:
        model = StudentGuardian
        exclude = ["student", "guardian"]


class EnrollmentSerializer(serializers.ModelSerializer):
    student_no = ro("student.student_no")
    student_name = ro("student.full_name")
    sex = ro("student.sex")
    year_name = ro("year.name")
    grade_name = ro("grade_level.name")
    section_label = ro("section.label")
    stream_name = ro("stream.name")
    entry_label = ro("get_entry_display")
    status_label = ro("get_status_display")

    class Meta:
        model = Enrollment
        fields = "__all__"


class StudentListSerializer(serializers.ModelSerializer):
    full_name = ro("full_name")
    status_label = ro("get_status_display")
    current = serializers.SerializerMethodField()
    registered = serializers.SerializerMethodField()
    can_open = serializers.SerializerMethodField()

    class Meta:
        model = Student
        fields = ["id", "student_no", "full_name", "sex", "birth_date", "status", "status_label", "current", "registered", "can_open"]

    def get_can_open(self, obj):
        """A teacher who registers a grade sees its names, but opens the record only of students in their own classes."""
        request = self.context.get("request")
        if not request or not only_teaches(request.user):
            return True
        if "_own" not in self.context:
            self.context["_own"] = set(taught(request.user).values_list("student_id", flat=True))
        return obj.pk in self.context["_own"]

    def get_registered(self, obj):
        """Who registered the student, and when. Only the office sees it."""
        request = self.context.get("request")
        if not request or not request.user.has_role(*OFFICE):
            return None
        by = f"{getattr(obj, 'by_first', None) or ''} {getattr(obj, 'by_last', None) or ''}".strip()
        return {"at": obj.created_at, "by": by or None}

    def get_current(self, obj):
        rows = [e for e in obj.enrollments.all() if e.year.status == "active"] or list(obj.enrollments.all())
        latest = max(rows, key=lambda e: e.year.start_date, default=None)
        return latest and {
            "id": latest.id, "year": latest.year.name, "grade": latest.grade_level.name, "section_id": latest.section_id,
            "section": latest.section.label if latest.section else None,
        }


class StudentSerializer(StudentListSerializer):
    category_name = ro("category.name")
    house_name = ro("house.name")
    username = ro("user.username")
    guardians = GuardianLinkSerializer(source="guardian_links", many=True, read_only=True)
    enrollments = EnrollmentSerializer(many=True, read_only=True)
    events = serializers.SerializerMethodField()
    documents = serializers.SerializerMethodField()

    class Meta:
        model = Student
        exclude = ["user"]
        read_only_fields = ["student_no", "status"]

    def get_events(self, obj):
        return [{"id": e.id, "kind": e.kind, "text": e.text, "at": e.at, "by": e.by and e.by.display_name}
                for e in obj.events.select_related("by")[:100]]

    def get_documents(self, obj):
        return DocumentSerializer(obj.documents.all(), many=True).data

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not self.context["request"].user.has_role(*OFFICE):
            # Teachers and families do not need registry-only details.
            for field in ("national_id", "documents", "events"):
                data.pop(field, None)
        return data


IMPORT_COLUMNS = ["first_name", "father_name", "grandfather_name", "sex", "birth_date", "grade", "section", "stream",
                  "guardian_name", "guardian_phone", "guardian_relationship", "mother_name", "address", "previous_school"]


class StudentViewSet(BaseViewSet):
    queryset = Student.objects.prefetch_related(
        "enrollments__year", "enrollments__grade_level", "enrollments__section__grade_level", "enrollments__section__stream"
    )
    read_roles = STAFF
    write_roles = REGISTRY
    pagination_class = Pages
    http_method_names = ["get", "post", "patch"]

    def get_serializer_class(self):
        return StudentListSerializer if self.action == "list" else StudentSerializer

    def get_queryset(self):
        params = self.request.query_params
        first = StudentEvent.objects.filter(student=OuterRef("pk"), kind="enrolled").order_by("id")
        user = self.request.user
        teacher = self.action == "list" and only_teaches(user)
        if self.action in ("list", "export") and not teacher and not any(params.get(k) for k in ("section", "grade_level", "unplaced")) and len(params.get("q", "").strip()) < 2:
            return super().get_queryset().none()  # nobody gets the whole register: choose a grade or a section, or search for a name
        shown = self.chosen_by_teacher(user, params) if teacher else visible_students(user).values("pk")
        qs = super().get_queryset().filter(pk__in=shown).annotate(
            by_first=Subquery(first.values("by__first_name")[:1]), by_last=Subquery(first.values("by__last_name")[:1]))
        if self.action not in ("list", "export"):
            return qs
        if params.get("q"):
            for word in params["q"].split():
                qs = qs.filter(
                    Q(first_name__icontains=word) | Q(father_name__icontains=word) | Q(grandfather_name__icontains=word)
                    | Q(student_no__icontains=word) | Q(guardian_links__guardian__phone__icontains=word)
                )
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        active = {"enrollments__year__status": "active"}
        if params.get("section") and not teacher:
            qs = qs.filter(enrollments__section_id=params["section"])
        if params.get("grade_level") and not teacher:
            qs = qs.filter(enrollments__grade_level_id=params["grade_level"], **active)
        if params.get("unplaced"):
            qs = qs.filter(enrollments__section=None, enrollments__status="active", **active)
        return qs.distinct()

    @staticmethod
    def chosen_by_teacher(user, params):
        """Ids of the students in the class or grade a teacher chose: an assigned class, or with ?registering=1 a grade of the duty.

        Without a choice the list is empty.
        """
        for key in ("section", "grade_level"):
            if params.get(key) and not params[key].isdigit():
                fail("Choose from the list.")
        if not (params.get("section") or params.get("grade_level")):
            return []
        own = taught(user)
        if params.get("registering"):
            rule = Q(pk__in=[])
            for duty in open_duties(user):
                rule |= Q(year=duty.period.year_id, grade_level__in=duty.grades.all())
            own = Enrollment.objects.filter(rule)
        if params.get("section"):
            own = own.filter(section_id=params["section"])
        if params.get("grade_level"):
            own = own.filter(grade_level_id=params["grade_level"])
        return set(own.values_list("student_id", flat=True))

    EXTRA = ("national_id", "category", "house")

    def roles_for_write(self):
        # Registration itself also belongs to teachers with a duty; may_register checks the period and the grade.
        return REGISTRY | {Role.TEACHER} if self.action == "create" else super().roles_for_write()

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Registration in one step: the student, the guardians, the class and the sign-in accounts."""
        form = ApplicationSerializer(data={k: request.data[k] for k in PublicApplyView.FIELDS if k in request.data})
        form.is_valid(raise_exception=True)
        year = form.validated_data["year"]
        ensure_open(year)
        may_register(request.user, year, form.validated_data["grade_level"])
        extra = StudentSerializer(data={k: request.data[k] for k in self.EXTRA if k in request.data}, partial=True, context=self.get_serializer_context())
        extra.is_valid(raise_exception=True)
        application = form.save(application_no=next_application_no(year), status="offered", decision_note="Registered directly at the office")
        student, logins = admit(request, application)
        for field, value in extra.validated_data.items():
            setattr(student, field, value)
        student.save()
        second = request.data.get("second_guardian") or {}
        if str(second.get("name", "")).strip():
            if len(normalize_phone(second.get("phone"))) < 9:
                fail("Enter the full phone number of the second guardian.")
            if second.get("relationship") not in dict(RELATIONSHIPS):
                fail("Choose the relationship of the second guardian.")
            if normalize_phone(second["phone"]) == application.guardian_phone:
                fail("The two guardians need different phone numbers.")
            link_guardian(student, name=str(second["name"]).strip()[:160], phone=second["phone"], relationship=second["relationship"])
            if request.data.get("create_logins", True):
                logins += create_family_logins(student)
        from finance.models import Invoice

        owed = Invoice.objects.filter(enrollment__student=student).select_related("plan")
        return Response({"student": student.id, "student_no": student.student_no, "name": student.full_name, "logins": logins,
                         "fees": [{"name": i.plan.name, "balance": i.balance, "due_date": i.due_date} for i in owed]}, status=201)

    @action(detail=True, methods=["get"], url_path="registration-form")
    def registration_form(self, request, pk=None):
        """One page to print, sign and keep in the student's file."""
        from .forms import registration_form

        if request.user.has_role(*OFFICE):
            student = self.get_object()
        else:
            student = get_object_or_404(registered_by(request.user), pk=pk)
        response = HttpResponse(registration_form(student), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="registration-{student.student_no}.pdf"'
        return response

    @action(detail=False, methods=["get"], url_path="my-filters")
    def filters_for_me(self, request):
        """What a teacher can choose from: the assigned classes, and in the registration period the grades of the duty."""
        user = request.user
        rows = Section.objects.filter(Q(homeroom_teacher=user) | Q(assignments__teacher=user)).exclude(year__status="closed").select_related("grade_level", "stream", "year").distinct()
        item = lambda s: {"id": s.pk, "name": s.label if s.year.status == "active" else f"{s.label}, {s.year}", "grade": s.grade_level_id}
        grades = lambda found: [{"id": g.pk, "name": g.name} for g in sorted({g for g in found}, key=lambda g: g.order)]
        duties = list(open_duties(user))
        rule = Q(pk__in=[])
        for d in duties:
            rule |= Q(year=d.period.year_id, grade_level__in=d.grades.all())
        registering = Section.objects.filter(rule).select_related("grade_level", "stream", "year")
        return Response({
            "classes": {"grades": grades(s.grade_level for s in rows), "sections": [item(s) for s in rows]},
            "registering": {"grades": grades(g for d in duties for g in d.grades.all()), "sections": [item(s) for s in registering]} if duties else None,
        })

    @action(detail=False, methods=["get"])
    def export(self, request):
        require(request.user, OFFICE)
        rows = [["Student number", "Full name", "Sex", "Birth date", "Grade", "Section", "Status", "Guardian", "Phone"]]
        for s in self.get_queryset().prefetch_related("guardian_links__guardian"):
            now = StudentListSerializer().get_current(s) or {}
            link = next(iter(s.guardian_links.all()), None)
            rows.append([s.student_no, s.full_name, s.sex, s.birth_date, now.get("grade"), now.get("section"),
                         s.get_status_display(), link and link.guardian.full_name, link and link.guardian.phone])
        audit(request, "export", entity="Student", summary=f"Student register, {len(rows) - 1} rows")
        return csv_response("students.csv", rows)

    @action(detail=False, methods=["get"], url_path="import-template")
    def import_template(self, request):
        return csv_response("student-import-template.csv", [
            IMPORT_COLUMNS,
            ["Abebe", "Kebede", "Tolosa", "M", "2012-05-14", "Grade 9", "A", "", "Kebede Tolosa", "0911234567", "father",
             "Almaz Bekele", "Adama", ""],
        ])

    @action(detail=False, methods=["post"], url_path="import")
    @transaction.atomic
    def bulk_import(self, request):
        """Checks every row. Saves only when `commit=1` and no row has an error (FR-029)."""
        year = get_object_or_404(AcademicYear, pk=request.data.get("year"))
        ensure_open(year)
        upload = request.FILES.get("file")
        if not upload or upload.size > MAX_FILE:
            fail("Choose a CSV file smaller than 5 MB.")
        try:
            reader = csv.DictReader(io.StringIO(upload.read().decode("utf-8-sig")))
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error):
            fail("This file could not be read. Save it from Excel as 'CSV UTF-8'.")
        missing = [c for c in IMPORT_COLUMNS[:11] if c not in (reader.fieldnames or []) and c not in ("grandfather_name", "stream")]
        if missing:
            fail(f"These columns are missing: {', '.join(missing)}.")
        grades = {g.name.lower(): g for g in GradeLevel.objects.all()}
        streams = {s.name.lower(): s for s in Stream.objects.all()}
        report, ready, seen, used = [], [], set(), {}
        for number, raw in enumerate(rows, start=2):
            row = {c: str(raw.get(c) or "").strip() for c in IMPORT_COLUMNS}
            errors, warnings = [], []
            for field in ("first_name", "father_name", "guardian_name"):
                if not row[field]:
                    errors.append(f"{field} is empty")
            sex = row["sex"][:1].upper()
            if sex not in ("F", "M"):
                errors.append("sex must be F or M")
            try:
                born = datetime.date.fromisoformat(row["birth_date"])
                if born >= timezone.localdate():
                    errors.append("birth_date is in the future")
            except ValueError:
                born = None
                errors.append("birth_date must look like 2012-05-14")
            grade = grades.get(row["grade"].lower())
            if not grade:
                errors.append(f"grade '{row['grade']}' does not exist")
            stream = streams.get(row["stream"].lower())
            section = None
            if grade and row["section"]:
                options = Section.objects.filter(year=year, grade_level=grade, name__iexact=row["section"])
                section = options.filter(stream=stream).first() if stream else options.first()
                if not section:
                    errors.append(f"section '{row['section']}' does not exist in {grade}")
                else:
                    used[section.id] = used.get(section.id, 0) + 1
                    if section.enrollments.count() + used[section.id] > section.capacity:
                        errors.append(f"{section} is full")
            phone = normalize_phone(row["guardian_phone"])
            if len(phone) < 9:
                errors.append("guardian_phone is not valid")
            relationship = row["guardian_relationship"].lower() or "guardian"
            if relationship not in dict(RELATIONSHIPS):
                errors.append("guardian_relationship must be one of: " + ", ".join(dict(RELATIONSHIPS)))
            if born and row["first_name"]:
                key = (row["first_name"].lower(), row["father_name"].lower(), born)
                if key in seen:
                    errors.append("the same student appears twice in this file")
                seen.add(key)
                if [d for d in possible_duplicates(row["first_name"], row["father_name"], born) if d["type"] == "student"]:
                    errors.append("this student is already registered")
            report.append({"row": number, "name": f"{row['first_name']} {row['father_name']}", "grade": row["grade"],
                           "section": row["section"], "errors": errors, "warnings": warnings})
            ready.append((row, sex, born, grade, stream, section, phone, relationship))
        bad = sum(1 for r in report if r["errors"])
        commit = str(request.data.get("commit", "")) == "1"
        if not rows:
            fail("The file has no students.")
        if commit and bad:
            fail(f"{bad} rows have errors. Correct them before importing.")
        if commit:
            for row, sex, born, grade, stream, section, phone, relationship in ready:
                student = Student.objects.create(
                    student_no=next_student_no(), sex=sex, birth_date=born,
                    **{f: row[f] for f in ("first_name", "father_name", "grandfather_name", "mother_name", "address", "previous_school")},
                )
                link_guardian(student, name=row["guardian_name"], phone=phone, relationship=relationship, primary=True)
                welcome(enroll(student, year, grade, section=section, stream=stream, user=request.user), tell=False)
            audit(request, "student_import", entity="Student", summary=f"{len(ready)} students imported into {year}")
        return Response({"rows": report, "total": len(rows), "errors": bad, "saved": commit})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def guardians(self, request, pk=None):
        student = self.get_object()
        data = request.data
        if data.get("link"):
            link = get_object_or_404(student.guardian_links, pk=data["link"])
            before = snapshot(link)
            serializer = GuardianLinkSerializer(link, data=data, partial=True)
            serializer.is_valid(raise_exception=True)
            if serializer.validated_data.get("is_primary"):
                student.guardian_links.exclude(pk=link.pk).update(is_primary=False)
            link = serializer.save()
            audit(request, "guardian_update", link, before=before, after=snapshot(link), summary=f"{link.guardian} – {student}")
        else:
            if not str(data.get("name", "")).strip():
                fail("Enter the guardian's name.")
            if data.get("relationship") not in dict(RELATIONSHIPS):
                fail("Choose the relationship.")
            link = link_guardian(
                student, name=data["name"], phone=data.get("phone"), email=data.get("email", ""),
                relationship=data["relationship"], primary=bool(data.get("is_primary")),
            )
            log_event(student, "guardian", f"Guardian added: {link.guardian}", request.user)
            audit(request, "guardian_add", link, after=snapshot(link), summary=f"{link.guardian} – {student}")
        return Response(GuardianLinkSerializer(link).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def logins(self, request, pk=None):
        student = self.get_object()
        logins = create_family_logins(student)
        audit(request, "logins_create", student, after={"usernames": [l["username"] for l in logins]})
        return Response({"logins": logins})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def leave(self, request, pk=None):
        """Transfer out or withdraw. Records stay; the enrollment is closed."""
        require(request.user, REGISTRY)
        student = self.get_object()
        kind, reason = request.data.get("kind"), str(request.data.get("reason", "")).strip()
        if kind not in ("transferred", "withdrawn"):
            fail("Choose transfer or withdrawal.")
        if not reason:
            fail("Write the reason.")
        date = parse_date(request.data.get("date") or timezone.localdate(), "leaving date")
        enrollment = student.enrollments.filter(status="active").order_by("year__start_date").first()
        if not enrollment:
            fail("This student has no active enrollment.")
        if student.enrollments.filter(status="active").count() > 1:
            student.enrollments.filter(status="active").exclude(pk=enrollment.pk).update(status=kind, left_on=date)
        enrollment.status, enrollment.left_on = kind, date
        enrollment.save()
        student.status = kind
        student.save()
        log_event(student, kind, f"{student.get_status_display()} on {date}: {reason}", request.user)
        audit(request, f"student_{kind}", student, before={"status": "active"}, after={"status": kind}, reason=reason)
        return Response({"status": student.status})


class EnrollmentViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = EnrollmentSerializer

    def get_queryset(self):
        qs = visible_enrollments(self.request.user).select_related(
            "student", "year", "grade_level", "section__grade_level", "section__stream", "stream"
        )
        for param in ("section", "year", "grade_level", "student"):
            value = self.request.query_params.get(param)
            if value and value.isdigit():
                qs = qs.filter(**{f"{param}_id": value})
        return qs

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def place(self, request, pk=None):
        """Choose or change the section, and set electives."""
        require(request.user, REGISTRY | {Role.DIRECTOR})
        enrollment = self.get_object()
        ensure_open(enrollment.year)
        if enrollment.status != "active":
            fail("This enrollment is no longer active.")
        before = {"section": str(enrollment.section or "")}
        if request.data.get("section"):
            section = get_object_or_404(Section, pk=request.data["section"])
            check_section(section, enrollment.year, enrollment.grade_level, moving=enrollment)
            if enrollment.section_id and enrollment.section_id != section.id and enrollment.marks.exists():
                fail("Marks are already recorded for this student in the present section, so the section cannot change this year.")
            enrollment.section = section
            enrollment.stream = section.stream or enrollment.stream
            enrollment.save()
            log_event(enrollment.student, "section", f"Placed in {section}, {enrollment.year}", request.user)
        if "electives" in request.data:
            options = enrollment.year.curriculum.filter(grade_level=enrollment.grade_level, mandatory=False)
            enrollment.electives.set(options.filter(pk__in=request.data["electives"]))
        audit(request, "student_place", enrollment, before=before, after={"section": str(enrollment.section or "")})
        return Response(self.get_serializer(enrollment).data)

    @action(detail=False, methods=["post"], url_path="auto-place")
    @transaction.atomic
    def auto_place(self, request):
        """Put every student without a section into the emptiest section of their grade."""
        require(request.user, REGISTRY | {Role.DIRECTOR})
        year = get_object_or_404(AcademicYear, pk=request.data.get("year"))
        ensure_open(year)
        placed = left = 0
        for enrollment in Enrollment.objects.filter(year=year, section=None, status="active").select_related("grade_level", "stream", "student"):
            section = find_section(year, enrollment.grade_level, enrollment.stream)
            if section:
                enrollment.section = section
                enrollment.save()
                log_event(enrollment.student, "section", f"Placed in {section}, {year}", request.user)
                placed += 1
            else:
                left += 1
        audit(request, "auto_place", year, after={"placed": placed, "left": left})
        return Response({"placed": placed, "left": left})


# ---------- Documents ----------


class DocumentSerializer(serializers.ModelSerializer):
    type_label = ro("get_type_display")

    class Meta:
        model = Document
        fields = ["id", "type", "type_label", "name", "verified", "uploaded_at"]


class DocumentViewSet(BaseViewSet):
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    read_roles = OFFICE
    write_roles = REGISTRY
    filters = {"application": "application_id", "student": "student_id"}
    http_method_names = ["get", "post", "delete"]

    def roles_for_write(self):
        return REGISTRY | {Role.TEACHER} if self.action == "create" else super().roles_for_write()

    def create(self, request, *args, **kwargs):
        upload = request.FILES.get("file")
        if not upload:
            fail("Choose a file.")
        suffix = "." + upload.name.rsplit(".", 1)[-1].lower()
        head = upload.read(8)
        upload.seek(0)
        if suffix not in FILE_SIGNATURES or not head.startswith(FILE_SIGNATURES[suffix]):
            fail("Only PDF, JPG and PNG files are accepted.")
        if upload.size > MAX_FILE:
            fail("The file must be smaller than 5 MB.")
        if request.data.get("type") not in dict(Document.TYPES):
            fail("Choose the document type.")
        owner = {}
        if request.data.get("student"):
            # A teacher adds papers only to students they registered themselves.
            owner["student"] = get_object_or_404(Student.objects.all() if request.user.has_role(*REGISTRY) else registered_by(request.user), pk=request.data["student"])
        elif request.data.get("application"):
            require(request.user, REGISTRY)
            owner["application"] = get_object_or_404(Application, pk=request.data["application"])
        else:
            fail("The document must belong to a student or an application.")
        document = Document.objects.create(type=request.data["type"], file=upload, name=upload.name[:160], **owner)
        audit(request, "document_upload", document)
        return Response(DocumentSerializer(document).data, status=201)

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        document = self.get_object()
        audit(request, "document_open", document)
        response = FileResponse(document.file.open("rb"), as_attachment=True, filename=document.name)
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        document = self.get_object()
        document.verified = bool(request.data.get("verified", True))
        document.save(update_fields=["verified"])
        audit(request, "document_verify", document, after={"verified": document.verified})
        return Response(DocumentSerializer(document).data)


# ---------- Family portal ----------


@api_view(["GET"])
def portal_children(request):
    require(request.user, {Role.PARENT, Role.STUDENT})
    rule = Q(guardian_links__guardian__user=request.user, guardian_links__portal_access=True) | Q(user=request.user)
    children = Student.objects.filter(rule).distinct().prefetch_related(
        "enrollments__year", "enrollments__grade_level", "enrollments__section__grade_level", "enrollments__section__stream"
    )
    return Response(StudentListSerializer(children, many=True).data)
