"""The level above the schools: areas, schools and their accounts, education offices, public exams."""
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academics import curriculum
from academics.models import LEVELS, AcademicYear, GradeLevel, School, Section, stage_of
from academics.views import ensure_open, ro
from accounts.api import CONFIG, OFFICE, STAFF, BaseViewSet, audit, csv_response, fail, require, snapshot, temp_password
from accounts.models import Role, User, UserRole
from accounts.tenancy import in_school
from accounts.views import end_sessions
from students.access import visible_students
from students.models import Enrollment

from .models import Area, Candidate, PublicExam

ABOVE = {Role.PLATFORM, Role.OFFICER}
STAGES = [("kg", "Kindergarten"), ("primary", "Primary, grades 1 to 6"), ("middle", "Middle, grades 7 and 8"), ("secondary", "Secondary, grades 9 to 12")]
CODE = re.compile(r"^[A-Z0-9]{2,10}$")


def my_schools(user):
    """The platform sees every school. An office sees the schools of its own area."""
    if user.has_role(Role.PLATFORM):
        return School.objects.all()
    if user.has_role(Role.OFFICER) and user.area_id:
        return School.objects.filter(area__path__startswith=user.area.path)
    return School.objects.none()


def my_areas(user):
    if user.has_role(Role.PLATFORM):
        return Area.objects.all()
    if user.has_role(Role.OFFICER) and user.area_id:
        return Area.objects.filter(path__startswith=user.area.path)
    return Area.objects.none()


def new_account(username, first, last, role, school=None, area=None, phone=""):
    """(user, one-time password)"""
    username = str(username or "").strip()
    if not re.fullmatch(r"[\w.@+-]{3,60}", username):
        fail("The username needs at least 3 letters or numbers, without spaces.")
    if User.all_schools.filter(username__iexact=username).exists():
        fail(f"The username {username} is already used. Choose another one.")
    password = temp_password()
    user = User(username=username, first_name=str(first or "")[:150], last_name=str(last or "")[:150], phone=phone, school=school, area=area, must_change_password=True)
    user.set_password(password)
    user.save()
    UserRole.objects.create(user=user, role=role)
    return user, password


# ---------- Areas ----------


class AreaSerializer(serializers.ModelSerializer):
    kind_label = ro("get_kind_display")
    full_name = ro("full_name")
    schools = serializers.IntegerField(source="school_count", read_only=True, default=0)

    class Meta:
        model = Area
        fields = ["id", "kind", "kind_label", "name", "parent", "path", "urban", "full_name", "schools"]
        read_only_fields = ["path", "urban"]

    def validate(self, data):
        kind, parent = data.get("kind", getattr(self.instance, "kind", None)), data.get("parent", getattr(self.instance, "parent", None))
        if self.instance and (kind != self.instance.kind or parent != self.instance.parent) and (self.instance.children.exists() or self.instance.schools.exists()):
            raise serializers.ValidationError({"detail": "This area is in use. Only its name can change."})
        Area(kind=kind, parent=parent).clean()
        return data


class AreaViewSet(BaseViewSet):
    queryset = Area.objects.all()
    serializer_class = AreaSerializer
    read_roles = ABOVE
    write_roles = {Role.PLATFORM}
    unique_fields = ("parent", "kind", "name")

    def get_queryset(self):
        return super().get_queryset().filter(pk__in=my_areas(self.request.user)).annotate(school_count=Count("schools")).order_by("name")

    def perform_update(self, serializer):
        super().perform_update(serializer)
        # Letterheads hold the names as text.
        for school in School.objects.filter(area__path__startswith=serializer.instance.path):
            school.save()


# ---------- Counting ----------


def school_numbers(schools):
    """{school id: numbers} in three queries, whatever the number of schools."""
    ids = [s.pk for s in schools]
    numbers = {pk: {"students": 0, "girls": 0, "boys": 0, "teachers": 0, "sections": 0, "grades": defaultdict(lambda: [0, 0])} for pk in ids}
    active = Enrollment.all_schools.filter(school__in=ids, status="active", year__status="active")
    for r in active.order_by().values("school", "grade_level__order", "student__sex").annotate(n=Count("id")):
        row, girl = numbers[r["school"]], r["student__sex"] == "F"
        row["students"] += r["n"]
        row["girls" if girl else "boys"] += r["n"]
        row["grades"][r["grade_level__order"]][0 if girl else 1] += r["n"]
    for r in User.all_schools.filter(school__in=ids, is_active=True, role_links__role=Role.TEACHER).order_by().values("school").annotate(n=Count("id", distinct=True)):
        numbers[r["school"]]["teachers"] = r["n"]
    for r in Section.all_schools.filter(school__in=ids, year__status="active").order_by().values("school").annotate(n=Count("id")):
        numbers[r["school"]]["sections"] = r["n"]
    return numbers


def school_row(s, n):
    return {
        "id": s.pk, "name": s.name, "code": s.code, "active": s.active, "ownership": s.ownership, "ownership_label": s.get_ownership_display(),
        "levels": s.levels_label, "from_level": s.from_level, "to_level": s.to_level, "area": s.area_id, "place": ", ".join(p for p in (s.woreda, s.zone) if p),
        "urban": s.area.urban if s.area_id else None, "latitude": s.latitude, "longitude": s.longitude, "phone": s.phone, "email": s.email,
        "principal_name": s.principal_name, "logo": bool(s.logo), "kebele": s.kebele, **{k: n[k] for k in ("students", "girls", "boys", "teachers", "sections")},
    }


def add_up(rows):
    return {k: sum(r[k] for r in rows) for k in ("students", "girls", "boys", "teachers", "sections")} | {"schools": len(rows)}


def exam_summary(school_ids):
    rows = Candidate.all_schools.filter(school__in=school_ids).order_by().values("exam").annotate(
        candidates=Count("id"), passed=Count("id", filter=Q(status="passed")), failed=Count("id", filter=Q(status="failed")),
        absent=Count("id", filter=Q(status="absent")), university=Count("id", filter=Q(path="university")),
    )
    exams = PublicExam.objects.in_bulk([r["exam"] for r in rows])
    out = []
    for r in rows:
        exam, sat = exams[r.pop("exam")], r["passed"] + r["failed"]
        out.append({"id": exam.pk, "name": exam.name, "grade": exam.grade, "ec_year": exam.ec_year, **r, "sat": sat,
                    "percent": round(r["passed"] * 100 / sat, 1) if sat else None})
    return sorted(out, key=lambda r: (-r["ec_year"], r["grade"]))


@api_view(["GET"])
def overview(request):
    """Counts only, no student names. `area` opens one area."""
    require(request.user, ABOVE)
    areas = my_areas(request.user)
    wanted = request.query_params.get("area")
    here = get_object_or_404(areas, pk=wanted) if wanted else request.user.area
    schools = my_schools(request.user).filter(active=True).select_related("area")
    if here:
        schools = schools.filter(area__path__startswith=here.path)
    schools = list(schools.order_by("name"))
    numbers = school_numbers(schools)
    rows = [school_row(s, numbers[s.pk]) for s in schools]
    below = []
    children = areas.filter(parent=here) if here else areas.filter(parent=None)
    for child in children:
        inside = [r for s, r in zip(schools, rows) if s.area_id and s.area.path.startswith(child.path)]
        below.append({"id": child.pk, "name": child.name, "kind": child.get_kind_display(), **add_up(inside)})
    grades = defaultdict(lambda: [0, 0])
    for n in numbers.values():
        for order, (girls, boys) in n["grades"].items():
            grades[order][0] += girls
            grades[order][1] += boys
    names = dict(LEVELS)
    group = lambda test: add_up([r for r in rows if test(r)])
    return Response({
        "area": here and {"id": here.pk, "name": here.name, "kind": here.get_kind_display()},
        "chain": [{"id": a.pk, "name": a.name} for a in here.chain if not request.user.area_id or a.path.startswith(request.user.area.path)] if here else [],
        "totals": add_up(rows), "below": below,
        "ownership": [{"key": k, "label": v, **group(lambda r, k=k: r["ownership"] == k)} for k, v in School.OWNERSHIP if any(r["ownership"] == k for r in rows)],
        "setting": [{"label": label, **group(lambda r, u=u: r["urban"] is u)} for label, u in (("City", True), ("Rural", False), ("Place not set", None)) if any(r["urban"] is u for r in rows)],
        "stages": [{"label": label, "girls": sum(g for o, (g, _) in grades.items() if stage_of(o) == key), "boys": sum(b for o, (_, b) in grades.items() if stage_of(o) == key),
                    "schools": sum(any(stage_of(o) == key for o in range(s.from_level, s.to_level + 1)) for s in schools)} for key, label in STAGES],
        "grades": [{"name": names[o], "girls": g, "boys": b} for o, (g, b) in sorted(grades.items())],
        "exams": exam_summary([s.pk for s in schools]),
        "schools": rows, "without_place": sum(not s.area_id for s in schools),
    })


# ---------- Schools ----------


class SchoolSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields = ["id", "name", "code", "ownership", "from_level", "to_level", "area", "kebele", "latitude", "longitude", "phone", "email", "principal_name", "founded"]

    def validate_code(self, value):
        value = value.strip().upper()
        if not CODE.match(value):
            raise serializers.ValidationError("Use 2 to 10 letters or numbers, for example BOKU1.")
        if School.objects.filter(code__iexact=value).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Another school has this code.")
        return value

    def validate_area(self, value):
        if not value:
            raise serializers.ValidationError("Choose the woreda of the school.")
        if value.kind != "woreda":
            raise serializers.ValidationError("Choose a woreda, not a larger area.")
        return value

    def validate(self, data):
        check_levels(self.instance, data)
        return data


def check_levels(school, data):
    low, high = (data.get(f, getattr(school, f, None)) for f in ("from_level", "to_level"))
    if low is not None and high is not None and low > high:
        raise serializers.ValidationError({"to_level": "The highest level must come after the lowest level."})


def website_state(school):
    from connect.models import Website

    site = Website.all_schools.filter(school=school).first()
    return {"on": bool(site and site.on), "allowed": site.allowed if site else True}


class SchoolViewSet(BaseViewSet):
    queryset = School.objects.select_related("area").order_by("name")
    serializer_class = SchoolSerializer
    read_roles = ABOVE
    write_roles = {Role.PLATFORM}
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        params, qs = self.request.query_params, my_schools(self.request.user).select_related("area").order_by("name")
        if params.get("q"):
            qs = qs.filter(Q(name__icontains=params["q"]) | Q(code__icontains=params["q"]))
        if params.get("ownership"):
            qs = qs.filter(ownership=params["ownership"])
        if params.get("area", "").isdigit():
            qs = qs.filter(area__path__startswith=get_object_or_404(Area, pk=params["area"]).path)
        if params.get("stage") in dict(STAGES):
            low, high = {"kg": (-2, 0), "primary": (1, 6), "middle": (7, 8), "secondary": (9, 12)}[params["stage"]]
            qs = qs.filter(from_level__lte=high, to_level__gte=low)
        return qs

    def list(self, request):
        schools = list(self.get_queryset())
        numbers = school_numbers(schools)
        return Response([school_row(s, numbers[s.pk]) for s in schools])

    def retrieve(self, request, pk=None):
        school = self.get_object()
        numbers = school_numbers([school])[school.pk]
        names = dict(LEVELS)
        admins = User.all_schools.filter(school=school, role_links__role=Role.ADMIN).order_by("id")
        return Response({
            **school_row(school, numbers), "founded": school.founded, "area_name": school.area.full_name if school.area_id else "",
            "chain": [{"id": a.pk, "name": a.name, "kind": a.get_kind_display()} for a in school.area.chain] if school.area_id else [],
            "grades": [{"name": names[o], "girls": g, "boys": b} for o, (g, b) in sorted(numbers["grades"].items())],
            "exams": exam_summary([school.pk]),
            "admins": [{"id": u.pk, "name": u.display_name, "username": u.username, "last_login": u.last_login, "active": u.is_active} for u in admins]
                      if request.user.has_role(Role.PLATFORM) else [],
            "can_edit": request.user.has_role(Role.PLATFORM), "website": website_state(school),
        })

    @action(detail=True, methods=["post"], url_path="website")
    @transaction.atomic
    def website(self, request, pk=None):
        """The platform can close the website of a school, and allow it again."""
        from connect.website import site_of

        school = self.get_object()
        with in_school(school):
            site = site_of()
            site.allowed = request.data.get("allowed") is True
            site.save(update_fields=["allowed"])
        audit(request, "website_allow" if site.allowed else "website_close", school, reason=str(request.data.get("reason", ""))[:300])
        return Response(website_state(school))

    @transaction.atomic
    def create(self, request):
        """The school, its administrator account, and everything it needs to start registering students."""
        data = self.get_serializer(data={"area": None, **request.data})
        data.is_valid(raise_exception=True)
        if not data.validated_data.get("area"):
            raise serializers.ValidationError({"area": "Choose the woreda of the school."})
        school = data.save()
        with in_school(school):
            curriculum.start_school(school)
            user, password = new_account(request.data.get("admin_username"), request.data.get("admin_first_name") or "School", request.data.get("admin_last_name") or "administrator", Role.ADMIN, school=school)
        audit(request, "school_create", school, after={**snapshot(school), "administrator": user.username})
        return Response({"id": school.pk, "name": school.name, "username": user.username, "temporary_password": password}, status=201)

    @transaction.atomic
    def perform_update(self, serializer):
        before = snapshot(serializer.instance)
        school = serializer.save()
        with in_school(school):
            curriculum.sync_levels(school)
        audit(self.request, "school_update", school, before=before, after=snapshot(school))

    @action(detail=True, methods=["post"], url_path="set-active")
    @transaction.atomic
    def set_active(self, request, pk=None):
        school = self.get_object()
        school.active = bool(request.data.get("active"))
        school.save(update_fields=["active"])
        if not school.active:
            for user in User.all_schools.filter(school=school, last_login__isnull=False):
                end_sessions(user)
        audit(request, "school_open" if school.active else "school_close", school, reason=str(request.data.get("reason", "")))
        return Response({"active": school.active})

    @action(detail=True, methods=["post"], url_path="admin-active")
    @transaction.atomic
    def admin_active(self, request, pk=None):
        """Stops or allows one administrator. The school and its other people go on."""
        school = self.get_object()
        user = get_object_or_404(User.all_schools, pk=request.data.get("user") or 0, school=school, role_links__role=Role.ADMIN)
        user.is_active = request.data.get("active") is True
        user.save(update_fields=["is_active"])
        if not user.is_active:
            end_sessions(user)
        audit(request, "school_admin_open" if user.is_active else "school_admin_stop", school, summary=f"{school}: {user.username}")
        return Response({"active": user.is_active})

    @action(detail=True, methods=["post"], url_path="admin-password")
    @transaction.atomic
    def admin_password(self, request, pk=None):
        """A new one-time password for an administrator of the school, or a first administrator."""
        school = self.get_object()
        if request.data.get("username"):
            user, password = new_account(request.data["username"], request.data.get("first_name") or "School", request.data.get("last_name") or "administrator", Role.ADMIN, school=school)
        else:
            user = get_object_or_404(User.all_schools, pk=request.data.get("user"), school=school, role_links__role=Role.ADMIN)
            password = temp_password()
            user.set_password(password)
            user.must_change_password, user.locked_until, user.failed_logins = True, None, 0
            user.save()
            end_sessions(user)
        audit(request, "school_admin_password", school, summary=f"{school}: {user.username}")
        return Response({"username": user.username, "temporary_password": password})


# ---------- Education offices ----------


class OfficeViewSet(BaseViewSet):
    """Accounts above the schools: other platform administrators, and offices that see one area."""

    queryset = User.all_schools.filter(school=None)
    read_roles = write_roles = {Role.PLATFORM}
    http_method_names = ["get", "post"]

    def row(self, u):
        return {"id": u.pk, "name": u.display_name, "username": u.username, "active": u.is_active, "last_login": u.last_login,
                "role": next(iter(u.role_set), ""), "area": u.area_id, "area_name": u.area.full_name if u.area_id else "Everywhere"}

    def list(self, request):
        return Response([self.row(u) for u in User.all_schools.filter(school=None).select_related("area").order_by("username")])

    @transaction.atomic
    def create(self, request):
        role = request.data.get("role")
        if role not in ABOVE:
            fail("Choose an education office or a platform administrator.")
        area = get_object_or_404(Area, pk=request.data.get("area") or 0) if role == Role.OFFICER else None
        user, password = new_account(request.data.get("username"), request.data.get("first_name"), request.data.get("last_name"), role, area=area)
        audit(request, "user_create", user, after={"username": user.username, "roles": [role], "area": area and area.full_name})
        return Response({**self.row(user), "temporary_password": password}, status=201)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def change(self, request, pk=None):
        """`active` switches the account on or off; without it the account gets a new one-time password."""
        user = get_object_or_404(User.all_schools, pk=pk, school=None)
        if user == request.user:
            fail("You cannot change your own account here.")
        password = None
        if "active" in request.data:
            user.is_active = bool(request.data["active"])
        else:
            password = temp_password()
            user.set_password(password)
            user.must_change_password = True
        user.save()
        if password or not user.is_active:
            end_sessions(user)
        audit(request, "password_reset" if password else "user_activate" if user.is_active else "user_deactivate", user)
        return Response({**self.row(user), "temporary_password": password})


# ---------- Public exams ----------


def ec_year(year):
    return year.start_date.year - 7


def covers(exam, school):
    return not exam.area_id or bool(school.area_id and school.area.path.startswith(exam.area.path))


class PublicExamSerializer(serializers.ModelSerializer):
    grade_label = ro("get_grade_display")
    state_label = ro("get_state_display")
    area_name = ro("area.full_name")

    class Meta:
        model = PublicExam
        fields = "__all__"

    def validate_subjects(self, rows):
        if not isinstance(rows, list) or not rows:
            raise serializers.ValidationError("Add at least one subject.")
        clean, seen = [], set()
        for r in rows:
            name, stream = str(r.get("name", "")).strip(), str(r.get("stream") or "")
            try:
                out_of = float(r.get("max"))
            except (TypeError, ValueError):
                out_of = 0
            if not name or not 0 < out_of <= 1000 or stream not in ("", *curriculum.STREAMS):
                raise serializers.ValidationError("Every subject needs a name and the highest mark.")
            if name.lower() in seen:
                raise serializers.ValidationError(f"{name} is in the list twice.")
            seen.add(name.lower())
            clean.append({"name": name, "max": int(out_of) if out_of == int(out_of) else out_of, "stream": stream})
        return clean

    def validate(self, data):
        if self.instance and self.instance.candidates.model.all_schools.filter(exam=self.instance, percent__isnull=False).exists():
            for field in ("subjects", "grade", "ec_year", "pass_percent", "area"):
                if field in data and data[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({"detail": "Schools have already entered results, so only the name, dates and status can change."})
        return data


class PublicExamViewSet(BaseViewSet):
    queryset = PublicExam.objects.select_related("area")
    serializer_class = PublicExamSerializer
    read_roles = ABOVE | STAFF
    write_roles = {Role.PLATFORM}
    unique_fields = ("grade", "ec_year", "area")

    def list(self, request):
        exams = self.get_queryset()
        if not request.user.has_role(*ABOVE):
            school = School.get()
            exams = [e for e in exams if covers(e, school) and school.from_level <= e.grade <= school.to_level]
            ids = [school.pk]
        else:
            ids = list(my_schools(request.user).values_list("pk", flat=True))
        counts = {r["id"]: r for r in exam_summary(ids)}
        return Response([{**self.get_serializer(e).data, "summary": counts.get(e.pk)} for e in exams])


def school_exam(request, write=False):
    """The exam, if it covers this school, and the school year it belongs to."""
    require(request.user, CONFIG | {Role.REGISTRAR} if write else OFFICE)
    exam = get_object_or_404(PublicExam, pk=(request.data if write else request.query_params).get("exam"))
    school = School.get()
    if not covers(exam, school) or not school.from_level <= exam.grade <= school.to_level:
        raise Http404
    if write and exam.state == "closed":
        fail("This exam is closed. Ask the platform administrator to open it.")
    year = next((y for y in AcademicYear.objects.all() if ec_year(y) == exam.ec_year), None)
    return exam, year


def candidate_row(e, c, exam):
    return {
        "enrollment": e.pk, "student": e.student_id, "student_no": e.student.student_no, "name": e.student.full_name, "sex": e.student.sex,
        "section": e.section.label if e.section else str(e.grade_level), "stream": e.stream.name if e.stream else "",
        "papers": exam.papers(e.stream.name if e.stream else ""),
        "candidate": c and {"id": c.pk, "registration_no": c.registration_no, "scores": c.scores, "total": c.total, "out_of": c.out_of, "percent": c.percent,
                            "status": c.status, "status_label": c.get_status_display(), "path": c.path, "path_label": c.get_path_display(),
                            "institution": c.institution, "field_of_study": c.field_of_study},
    }


def record_result(candidate, exam, papers, scores, absent):
    """Checks every paper, then works out total, percent and pass."""
    clean = {}
    if not absent:
        for paper in papers:
            value = scores.get(paper["name"])
            if value in (None, ""):
                continue
            try:
                value = Decimal(str(value))
                if not value.is_finite():
                    raise InvalidOperation
            except InvalidOperation:
                fail(f"{candidate.student}: the mark for {paper['name']} is not a number.")
            if not 0 <= value <= Decimal(str(paper["max"])) or value != value.quantize(Decimal("0.01")):
                fail(f"{candidate.student}: {paper['name']} must be between 0 and {paper['max']}, with at most two decimals.")
            clean[paper["name"]] = float(value)
    candidate.scores, candidate.total, candidate.out_of, candidate.percent = clean, None, None, None
    candidate.status = "absent" if absent else "registered"
    if clean and len(clean) == len(papers):
        candidate.total = sum(Decimal(str(v)) for v in clean.values())
        candidate.out_of = sum(Decimal(str(p["max"])) for p in papers)
        # Compare before rounding: 49.999% is not a pass.
        passed = candidate.total * 100 >= exam.pass_percent * candidate.out_of
        candidate.percent = (candidate.total * 100 / candidate.out_of).quantize(Decimal("0.01"))
        candidate.status = "passed" if passed else "failed"


class CandidatesView(APIView):
    """GET the list, POST to register students, PUT to save registration numbers and results."""

    def rows(self, exam, year):
        if not year:
            return []
        people = Enrollment.objects.filter(year=year, grade_level__order=exam.grade).exclude(status__in=["transferred", "withdrawn"]).select_related(
            "student", "stream", "grade_level", "section__grade_level", "section__stream")
        entered = {c.enrollment_id: c for c in Candidate.objects.filter(exam=exam)}
        return [candidate_row(e, entered.get(e.pk), exam) for e in people]

    def get(self, request):
        exam, year = school_exam(request)
        rows = self.rows(exam, year)
        if request.query_params.get("csv"):
            names = [p["name"] for p in exam.subjects]
            table = [["Student number", "Name", "Sex", "Section", "Registration number", *names, "Total", "Percent", "Result", "Next step", "Institution", "Field"]]
            for r in rows:
                c = r["candidate"]
                if c:
                    table.append([r["student_no"], r["name"], r["sex"], r["section"], c["registration_no"], *[c["scores"].get(n) for n in names], c["total"], c["percent"], c["status_label"], c["path_label"], c["institution"], c["field_of_study"]])
            audit(request, "export", exam, summary=f"Candidates of {exam}")
            return csv_response(f"exam-{exam.grade}-{exam.ec_year}.csv", table)
        may = request.user.has_role(*CONFIG, Role.REGISTRAR) and exam.state != "closed"
        return Response({"exam": PublicExamSerializer(exam).data, "year": year and year.name, "rows": rows, "paths": [{"id": k, "name": v} for k, v in Candidate.PATHS],
                         "can_register": may, "can_enter": may and exam.state == "results", "can_place": request.user.has_role(*CONFIG, Role.REGISTRAR) and exam.grade == 12})

    @transaction.atomic
    def post(self, request):
        exam, year = school_exam(request, write=True)
        if not year:
            fail(f"This school has no academic year {exam.ec_year} E.C.")
        allowed = {r["enrollment"]: r for r in self.rows(exam, year)}
        ids = request.data.get("enrollments") or []
        if not isinstance(ids, list) or any(i not in allowed for i in ids):
            fail("A student in the list is not in this grade.")
        made = 0
        for i in ids:
            _, new = Candidate.objects.get_or_create(exam=exam, student_id=allowed[i]["student"], defaults={"enrollment_id": i, "entered_by": request.user})
            made += new
        audit(request, "exam_register", exam, after={"candidates": made})
        return Response({"registered": made}, status=201)

    @transaction.atomic
    def put(self, request):
        exam, _ = school_exam(request, write=True)
        people = {c.pk: c for c in Candidate.objects.select_for_update().filter(exam=exam)}
        streams = dict(Candidate.objects.filter(exam=exam).values_list("pk", "enrollment__stream__name"))
        changed = []
        for row in request.data.get("rows", []):
            c = people.get(row.get("id"))
            if not c:
                fail("A student in the list is not registered for this exam.")
            before = (c.registration_no, c.scores, c.status)
            c.registration_no = str(row.get("registration_no", c.registration_no) or "").strip()[:40]
            if "scores" in row or "absent" in row:
                if exam.state != "results":
                    fail("Results can be entered after the platform administrator opens this step.")
                record_result(c, exam, exam.papers(streams[c.pk] or ""), row.get("scores") or {}, bool(row.get("absent")))
            if before != (c.registration_no, c.scores, c.status):
                c.entered_by = request.user
                c.save()
                changed.append([c.student.student_no, before, [c.registration_no, c.scores, c.status]])
        if changed:
            audit(request, "exam_results", exam, after={"changes": changed})
        return Response({"saved": len(changed)})


@api_view(["PATCH", "DELETE"])
@transaction.atomic
def candidate(request, pk):
    """After Grade 12: where the student goes. DELETE takes a student off the list while there is no result."""
    require(request.user, CONFIG | {Role.REGISTRAR})
    c = get_object_or_404(Candidate.objects.select_related("exam"), pk=pk)
    if request.method == "DELETE":
        if c.scores or c.exam.state == "closed":
            fail("This student already has a result, so the registration stays.")
        audit(request, "exam_unregister", c.exam, before=snapshot(c))
        c.delete()
        return Response(status=204)
    if c.exam.grade != 12:
        fail("Only Grade 12 leads to higher education.")
    path = request.data.get("path", "")
    if path and path not in dict(Candidate.PATHS):
        fail("Choose the next step from the list.")
    if path == "university" and c.status != "passed":
        fail("This student has no passing result in the national exam, so university admission cannot be recorded.")
    before = snapshot(c)
    c.path, c.institution, c.field_of_study = path, str(request.data.get("institution", "")).strip()[:160], str(request.data.get("field_of_study", "")).strip()[:160]
    c.save()
    audit(request, "exam_path", c, before=before, after=snapshot(c))
    return Response({"ok": True})


@api_view(["GET"])
def exam_path(request, pk):
    """One student's way: Grade 6, Grade 8, Grade 12, higher education. Families see it too."""
    student = get_object_or_404(visible_students(request.user), pk=pk)
    school, results = School.get(), {}
    for c in Candidate.objects.filter(student=student).select_related("exam").order_by("exam__ec_year"):
        results[c.exam.grade] = c
    steps = []
    for grade, label in PublicExam.GRADES:
        c = results.get(grade)
        if c or school.from_level <= grade <= school.to_level:
            steps.append({"grade": grade, "label": label, "status": c.status if c else "", "status_label": c.get_status_display() if c else "", "percent": c and c.percent,
                          "total": c and c.total, "out_of": c and c.out_of, "year": c and c.exam.ec_year, "registration_no": c.registration_no if c else "", "scores": c.scores if c else {}})
    last = results.get(12)
    return Response({"steps": steps, "next": last and {"path": last.path, "label": last.get_path_display(), "institution": last.institution, "field_of_study": last.field_of_study}})


# ---------- The school's own profile ----------


@api_view(["POST", "DELETE"])
@transaction.atomic
def school_logo(request):
    require(request.user, CONFIG)
    school = School.get()
    if school.logo:
        school.logo.delete(save=False)
    upload = request.FILES.get("logo")
    if request.method == "POST":
        if not upload:
            fail("Choose a picture.")
        head = upload.read(8)
        upload.seek(0)
        kind = ".png" if head.startswith(b"\x89PNG") else ".jpg" if head.startswith(b"\xff\xd8\xff") else ""
        if not kind or upload.size > 2 * 1024 * 1024:
            fail("The logo must be a JPG or PNG picture, up to 2 MB.")
        upload.name = f"logo{kind}"
        school.logo = upload
    school.save()
    audit(request, "school_logo", school)
    return Response({"logo": logo_url(school)})


def logo_url(school):
    return f"/api/public/logo/{school.pk}?v={school.logo.name.rsplit('/', 1)[-1][:8]}" if school.logo else None


@api_view(["GET"])
@permission_classes([AllowAny])
def public_logo(request, pk):
    school = get_object_or_404(School.objects.exclude(logo=""), pk=pk)
    try:
        response = FileResponse(school.logo.open("rb"), content_type="image/png" if school.logo.name.endswith(".png") else "image/jpeg")
    except FileNotFoundError:
        raise Http404
    response["Cache-Control"] = "public, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view(["GET"])
@permission_classes([AllowAny])
def public_schools(request):
    """The list of schools for parents: name, place, levels. No numbers."""
    from connect.models import Website

    sites = set(Website.all_schools.filter(on=True, allowed=True).values_list("school", flat=True))
    return Response([
        {"name": s.name, "code": s.code, "ownership": s.get_ownership_display(), "levels": s.levels_label, "place": ", ".join(p for p in (s.woreda, s.zone) if p),
         "logo": logo_url(s), "open": s.accept_applications, "website": s.pk in sites} for s in School.objects.filter(active=True).order_by("name")
    ])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def options(request):
    return Response({
        "levels": [{"id": k, "name": v} for k, v in LEVELS], "ownership": [{"id": k, "name": v} for k, v in School.OWNERSHIP],
        "themes": [{"id": k, "name": v} for k, v in School.THEMES], "kinds": [{"id": k, "name": v, "under": Area.UNDER[k]} for k, v in Area.KINDS],
        "exam_subjects": {
            6: curriculum_names(6), 8: curriculum_names(8),
            12: national_subjects(),
        },
    })


def national_subjects():
    """Six papers of 100 for each stream."""
    shared, natural, social = ("English", "Mathematics", "Scholastic Aptitude"), ("Physics", "Chemistry", "Biology"), ("Geography", "History", "Economics")
    return [{"name": n, "max": 100, "stream": s} for s, names in (("", shared), ("Natural Science", natural), ("Social Science", social)) for n in names]


def curriculum_names(grade):
    skip = {"ART", "HPE", "MOR", "CTE", "ICT"}
    return [{"name": curriculum.SUBJECTS[c], "max": 100, "stream": ""} for c in curriculum.BY_STAGE[stage_of(grade)] if c not in skip]


@api_view(["POST"])
@transaction.atomic
def fill_year(request):
    """Add the usual Ethiopian subjects, assessment plan and rules where a grade has none yet."""
    require(request.user, CONFIG)
    year = get_object_or_404(AcademicYear, pk=request.data.get("year"))
    ensure_open(year)
    curriculum.sync_levels(School.get())
    added = curriculum.fill_subjects(year)
    curriculum.fill_rules(year)
    audit(request, "year_fill", year, after={"subjects": added})
    return Response({"added": added})
