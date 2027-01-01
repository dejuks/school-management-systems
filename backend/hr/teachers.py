"""Teachers: who they are, what they can teach, and which classes they have. Login accounts are managed under Users."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from academics.models import School, TeachingAssignment
from academics.views import ro
from accounts.api import CONFIG, OFFICE, BaseViewSet, audit, fail, snapshot, temp_password
from accounts.models import Role, Sequence, User, UserRole
from accounts.views import end_sessions
from students.views import parse_date

from .models import StaffProfile, Teacher

PERSON = ("first_name", "last_name", "phone", "email", "staff_no")
WORK = ("sex", "joined_on", "contract", "address", "emergency_contact")


def give_login(user, username):
    """A one-time password for a person who had no account. Only for the system administrator."""
    username = str(username or "").strip()
    if not username or " " in username:
        fail("Write a username without spaces.")
    if User.all_schools.filter(username__iexact=username).exclude(pk=user.pk).exists():
        fail("This username is already used, maybe in another school. Add your school code, for example selam.boku.")
    password = temp_password()
    user.username, user.must_change_password = username, True
    user.set_password(password)
    user.save()
    return password


class TeacherSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source="user.first_name", max_length=150)
    last_name = serializers.CharField(source="user.last_name", max_length=150)
    phone = serializers.CharField(source="user.phone", max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField(source="user.email", required=False, allow_blank=True)
    staff_no = serializers.CharField(source="user.staff_no", max_length=30, required=False, allow_blank=True)
    sex = serializers.ChoiceField(choices=["F", "M"], write_only=True)
    joined_on = serializers.DateField(write_only=True, required=False, allow_null=True)
    contract = serializers.ChoiceField(choices=StaffProfile.CONTRACTS, write_only=True, required=False)
    address = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=200)
    emergency_contact = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=160)
    name = ro("user.display_name")
    education_label = ro("get_education_display")
    status_label = ro("get_status_display")

    class Meta:
        model = Teacher
        exclude = ["school"]
        read_only_fields = ["user", "status", "left_on", "left_reason"]

    def validate_staff_no(self, value):
        if value and User.objects.filter(staff_no__iexact=value).exclude(pk=getattr(self.instance, "user_id", None)).exists():
            raise serializers.ValidationError("Another person in this school has this number.")
        return value

    def to_representation(self, obj):
        data = super().to_representation(obj)
        user, work = obj.user, getattr(obj.user, "staff_profile", None)
        classes = [a for a in user.assignments.all() if a.section.year.status == "active"]
        data.update(
            sex=work.sex if work else "", joined_on=work and work.joined_on, contract=work.contract if work else "permanent", staff=work and work.pk,
            contract_label=work.get_contract_display() if work else "", subject_names=[s.name for s in obj.subjects.all()],
            has_login=user.has_usable_password(), login_active=user.is_active, username=user.username if user.has_usable_password() else "",
            periods=sum(a.curriculum.weekly_periods for a in classes), classes=len(classes),
        )
        if self.context.get("detail"):
            able = {s.pk for s in obj.subjects.all()}
            data.update(
                address=work.address if work else "", emergency_contact=work.emergency_contact if work else "", last_login=user.last_login,
                homerooms=[s.label for s in user.homerooms.filter(year__status="active")],
                assignments=[{"id": a.pk, "subject": a.curriculum.subject.name, "section": a.section.label, "section_id": a.section_id, "periods": a.curriculum.weekly_periods,
                              "trained": not able or a.curriculum.subject_id in able} for a in classes],
            )
        return data

    def _people(self, data):
        return data.pop("user", {}), {f: data.pop(f) for f in WORK if f in data}

    def create(self, data):
        person, work = self._people(data)
        number = Sequence.next("teacher")
        user = User(username=f"{School.get().code.lower()}.t{number:04d}", **person)
        while User.all_schools.filter(username=user.username).exists():
            user.username = f"{School.get().code.lower()}.t{Sequence.next('teacher'):04d}"
        user.staff_no = user.staff_no or f"T-{number:04d}"
        user.set_unusable_password()
        user.save()
        UserRole.objects.create(user=user, role=Role.TEACHER)
        StaffProfile.objects.create(user=user, **work)
        subjects = data.pop("subjects", [])
        teacher = Teacher.objects.create(user=user, **data)
        teacher.subjects.set(subjects)
        return teacher

    def update(self, teacher, data):
        person, work = self._people(data)
        for field, value in person.items():
            setattr(teacher.user, field, value)
        teacher.user.save()
        if work:
            profile, _ = StaffProfile.objects.get_or_create(user=teacher.user)
            for field, value in work.items():
                setattr(profile, field, value)
            profile.save()
            teacher.user.staff_profile = profile
        return super().update(teacher, data)


class TeacherViewSet(BaseViewSet):
    queryset = Teacher.objects.select_related("user__staff_profile").prefetch_related("subjects", "user__assignments__section__year", "user__assignments__section__grade_level", "user__assignments__section__stream", "user__assignments__curriculum__subject")
    serializer_class = TeacherSerializer
    read_roles, write_roles = OFFICE, CONFIG
    action_roles = {"login": {Role.ADMIN}}
    http_method_names = ["get", "post", "patch"]

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "detail": self.action != "list"}

    def get_queryset(self):
        # Someone who got the teacher role under Users has a teaching record too.
        have = Teacher.objects.values("user_id")
        missing = User.objects.filter(role_links__role=Role.TEACHER, is_active=True).exclude(pk__in=have).distinct()
        Teacher.objects.bulk_create([Teacher(user=u) for u in missing], ignore_conflicts=True)
        qs, params = super().get_queryset(), self.request.query_params
        if self.action != "list":
            return qs
        status = params.get("status", "active")
        if status != "all":
            qs = qs.filter(status=status)
        if params.get("subject", "").isdigit():
            qs = qs.filter(Q(subjects=params["subject"]) | Q(user__assignments__curriculum__subject=params["subject"], user__assignments__section__year__status="active")).distinct()
        for w in params.get("q", "").split():
            qs = qs.filter(Q(user__first_name__icontains=w) | Q(user__last_name__icontains=w) | Q(user__staff_no__icontains=w) | Q(user__phone__icontains=w))
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        teacher = serializer.save()
        audit(self.request, "teacher_create", teacher, after=snapshot(teacher))

    @action(detail=True, methods=["get"])
    def free(self, request, pk=None):
        """Classes of this year that still have no teacher, the trained subjects first."""
        able = set(self.get_object().subjects.values_list("pk", flat=True))
        rows = TeachingAssignment.objects.filter(teacher=None, section__year__status="active").select_related("section__grade_level", "section__stream", "curriculum__subject")
        return Response(sorted(({"id": a.pk, "name": f"{a.section.label}: {a.curriculum.subject.name}, {a.curriculum.weekly_periods} periods", "trained": a.curriculum.subject_id in able} for a in rows), key=lambda r: not r["trained"]))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def leave(self, request, pk=None):
        """The teacher stops: active, study or left. The record and the old marks stay."""
        teacher = self.get_object()
        status, reason = request.data.get("status"), str(request.data.get("reason", "")).strip()
        if status not in dict(Teacher.STATUS):
            fail("Choose a status.")
        if status == "left":
            if teacher.user == request.user:
                fail("You cannot close your own record.")
            if teacher.user.role_set - {Role.TEACHER}:
                fail("This person has other roles in the school. Remove those roles under User accounts first.")
            waiting = TeachingAssignment.objects.filter(teacher=teacher.user, section__year__status="active").count()
            if waiting:
                fail(f"This teacher still has {waiting} classes. Give them to another teacher first.")
            if not reason:
                fail("Write why the teacher leaves.")
        before = {"status": teacher.status}
        teacher.status, teacher.left_reason = status, reason if status == "left" else ""
        teacher.left_on = (parse_date(request.data["date"]) if request.data.get("date") else timezone.localdate()) if status == "left" else None
        teacher.save()
        if teacher.user.is_active != (status != "left"):
            teacher.user.is_active = status != "left"
            teacher.user.save(update_fields=["is_active"])
            if status == "left":
                end_sessions(teacher.user)
        audit(request, "teacher_status", teacher, before=before, after={"status": status}, reason=reason)
        return Response(self.get_serializer(teacher).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def login(self, request, pk=None):
        teacher = self.get_object()
        if teacher.user.has_usable_password():
            fail("This teacher already has a login. Change it under User accounts.")
        if teacher.status == "left":
            fail("This teacher has left the school.")
        password = give_login(teacher.user, request.data.get("username"))
        audit(request, "user_create", teacher.user, after={"username": teacher.user.username, "roles": ["teacher"]})
        return Response({"name": teacher.user.display_name, "username": teacher.user.username, "password": password}, status=201)
