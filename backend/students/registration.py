"""Who may register students, when, and for which grades."""
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from academics.models import GradeLevel, School, Stream
from academics.views import ensure_open, model_serializer, ro
from accounts.api import CONFIG, OFFICE, REGISTRY, BaseViewSet, audit, notify, require, snapshot
from accounts.models import Role

from .models import RELATIONSHIPS, RegistrationDuty, RegistrationPeriod, Student


def open_duties(user):
    """The duties that count today."""
    today = timezone.localdate()
    return RegistrationDuty.objects.filter(teacher=user, period__opens__lte=today, period__closes__gte=today).exclude(
        period__year__status="closed").select_related("period__year").prefetch_related("grades")


def may_register(user, year, grade):
    """The registrar and the principal always. A teacher in the period, for the grades of the duty."""
    if user.has_role(*REGISTRY):
        return
    if not user.has_role(Role.TEACHER):
        raise PermissionDenied("Students are registered by the registrar, the principal, or a teacher with a registration duty.")
    duties = open_duties(user)
    if not duties:
        raise PermissionDenied("You have no registration duty today.")
    if not any(d.period.year_id == year.pk and grade in d.grades.all() for d in duties):
        raise PermissionDenied(f"{grade} in {year} is not one of the grades you register.")


def registered_by(user):
    """Students this person registered."""
    return Student.objects.filter(events__kind="enrolled", events__by=user).distinct()


PeriodSerializer = model_serializer(RegistrationPeriod, year_name=ro("year.name"))


class PeriodViewSet(BaseViewSet):
    queryset = RegistrationPeriod.objects.select_related("year")
    serializer_class = PeriodSerializer
    read_roles, write_roles = OFFICE, CONFIG

    def check_write(self, obj=None, data=None):
        if data:
            get = lambda f: data.get(f, getattr(obj, f, None))
            if get("closes") < get("opens"):
                raise serializers.ValidationError({"closes": "The last day comes before the first day."})
            ensure_open(get("year"))


class DutySerializer(serializers.ModelSerializer):
    teacher_name = ro("teacher.display_name")
    grade_names = serializers.SerializerMethodField()
    registered = serializers.SerializerMethodField()

    class Meta:
        model = RegistrationDuty
        exclude = ["school"]
        validators = []  # DutyViewSet.unique_fields answers in plainer words

    def get_grade_names(self, obj):
        return [g.name for g in obj.grades.all()]

    def get_registered(self, obj):
        p = obj.period
        return registered_by(obj.teacher).filter(enrollments__year=p.year, created_at__date__gte=p.opens, created_at__date__lte=p.closes).count()

    def validate_teacher(self, value):
        if not value.has_role(Role.TEACHER) or not value.is_active:
            raise serializers.ValidationError("Choose a teacher who works in this school.")
        if not value.has_usable_password():
            raise serializers.ValidationError("This teacher has no login yet. Create one on the teacher's page first.")
        return value

    def validate_grades(self, value):
        if not value:
            raise serializers.ValidationError("Choose at least one grade.")
        return value


class DutyViewSet(BaseViewSet):
    queryset = RegistrationDuty.objects.select_related("teacher", "period__year").prefetch_related("grades", "teacher__role_links")
    serializer_class = DutySerializer
    read_roles, write_roles = OFFICE, CONFIG
    filters = {"period": "period_id"}
    unique_fields = ("period", "teacher")

    def _tell(self, duty):
        notify([duty.teacher], f"You register students: {', '.join(g.name for g in duty.grades.all())}", f"{duty.period}, {duty.period.opens} to {duty.period.closes}.", "/students/new")

    @transaction.atomic
    def perform_create(self, serializer):
        duty = serializer.save()
        audit(self.request, "create", duty, after={**snapshot(duty), "grades": [g.name for g in duty.grades.all()]})
        self._tell(duty)

    @transaction.atomic
    def perform_update(self, serializer):
        before = [g.name for g in serializer.instance.grades.all()]
        duty = serializer.save()
        duty = self.get_queryset().get(pk=duty.pk)
        audit(self.request, "update", duty, before={"grades": before}, after={"grades": [g.name for g in duty.grades.all()]})
        self._tell(duty)


@api_view(["GET"])
def desk(request):
    """What the registration page needs for this person: years, grades, and whether registration is open."""
    require(request.user, REGISTRY | {Role.TEACHER})
    from academics.models import AcademicYear

    always = request.user.has_role(*REGISTRY)
    duties = [] if always else list(open_duties(request.user))
    grade = lambda g: {"id": g.pk, "name": g.name, "uses_streams": g.uses_streams}
    if always:
        years = [{"id": y.pk, "name": y.name, "start_date": y.start_date, "end_date": y.end_date, "status": y.status, "grades": None} for y in AcademicYear.objects.exclude(status="closed")]
        grades = [grade(g) for g in GradeLevel.objects.all()]
    else:
        years, seen = [], {}
        for d in duties:
            y = d.period.year
            row = seen.setdefault(y.pk, {"id": y.pk, "name": y.name, "start_date": y.start_date, "end_date": y.end_date, "status": y.status, "grades": set(), "closes": d.period.closes})
            row["grades"] |= {g.pk for g in d.grades.all()}
        years = [{**r, "grades": sorted(r["grades"])} for r in seen.values()]
        mine = {pk for r in years for pk in r["grades"]}
        grades = [grade(g) for g in GradeLevel.objects.filter(pk__in=mine)]
    coming = None if always or duties else RegistrationDuty.objects.filter(teacher=request.user, period__opens__gt=timezone.localdate()).order_by("period__opens").select_related("period").first()
    return Response({
        "open": always or bool(duties), "always": always, "years": years, "grade_levels": grades, "streams": list(Stream.objects.values("id", "name")),
        "relationships": [{"id": k, "name": v} for k, v in RELATIONSHIPS], "opens": coming and coming.period.opens,
        "school_type": School.get().ownership,
        "mine": [{"id": s.pk, "student_no": s.student_no, "name": s.full_name, "at": s.created_at, "class": str(e.section or e.grade_level) if (e := s.enrollments.order_by("-id").first()) else ""}
                 for s in registered_by(request.user).order_by("-id")[:100]],
    })
