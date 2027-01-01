from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.api import CONFIG, STAFF, BaseViewSet, audit, fail, require, snapshot
from accounts.models import Role

from .models import (
    AcademicYear, Campus, Curriculum, GradeBand, GradeLevel, GradingScale, School, Section, Stream, Subject,
    TeachingAssignment, Term, TimetableSlot,
)


def model_serializer(model_class, **extra):
    meta = type("Meta", (), {"model": model_class, "fields": "__all__"})
    return type(f"{model_class.__name__}Serializer", (serializers.ModelSerializer,), {"Meta": meta, **extra})


class ReadOnlyText(serializers.CharField):
    def bind(self, field_name, parent):
        if self.source == field_name:
            self.source = None
        super().bind(field_name, parent)


def ro(source):
    """A display-only field that follows a dotted path and gives null when a part is missing."""
    return ReadOnlyText(source=source, read_only=True, default=None)


def ensure_open(year):
    """Closed academic years are read-only (BR-015)."""
    if year.status == "closed":
        fail(f"{year.name} is closed, so its records cannot be changed.")


class SchoolView(APIView):
    permission_classes = [IsAuthenticated]
    # The platform sets where a school is and who owns it. The school looks after the rest.
    SET_ABOVE = ["code", "active", "area", "ownership", "logo"]
    Serializer = type("SchoolSerializer", (serializers.ModelSerializer,), {"Meta": type("Meta", (), {"model": School, "fields": "__all__", "read_only_fields": SET_ABOVE})})

    def data(self, school):
        from network.views import logo_url

        from connect.website import is_open

        return {**self.Serializer(school).data, "website": is_open(), "logo": logo_url(school), "levels_label": school.levels_label, "ownership_label": school.get_ownership_display(),
                "area_name": school.area.full_name if school.area_id else "", "urban": school.area.urban if school.area_id else None}

    def get(self, request):
        return Response(self.data(School.get()))

    def patch(self, request):
        require(request.user, CONFIG)
        school = School.get()
        before = snapshot(school)
        serializer = self.Serializer(school, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        from .curriculum import fill_rules, fill_subjects, sync_levels
        from network.views import check_levels

        check_levels(school, serializer.validated_data)
        levels = (school.from_level, school.to_level)
        with transaction.atomic():
            audit(request, "update", serializer.save(), before=before, after=snapshot(school))
            if levels != (school.from_level, school.to_level):
                sync_levels(school)
                year = AcademicYear.objects.filter(status="active").first()
                if year:
                    fill_subjects(year)
                    fill_rules(year)
        return Response(self.data(school))


class CampusViewSet(BaseViewSet):
    queryset = Campus.objects.all()
    serializer_class = model_serializer(Campus)


class GradeLevelViewSet(BaseViewSet):
    queryset = GradeLevel.objects.all()

    def perform_update(self, serializer):
        """New letters or scale reach the results that are not published yet."""
        old = serializer.instance.grading_scale_id
        super().perform_update(serializer)
        if serializer.instance.grading_scale_id != old:
            from assessment.engine import compute_sheet
            from assessment.models import MarkSheet

            sheets = MarkSheet.objects.filter(assignment__section__grade_level=serializer.instance)
            if sheets.filter(state="published").exists():
                fail("Results of this level are already published with the present scale.")
            for sheet in sheets:
                compute_sheet(sheet)

    serializer_class = model_serializer(GradeLevel, stage=ro("stage"), marking_label=ro("get_marking_display"), scale_name=ro("grading_scale.name"))


class StreamViewSet(BaseViewSet):
    queryset = Stream.objects.all()
    serializer_class = model_serializer(Stream)


class SubjectViewSet(BaseViewSet):
    queryset = Subject.objects.all()
    serializer_class = model_serializer(Subject)


class BandSerializer(serializers.ModelSerializer):
    class Meta:
        model = GradeBand
        fields = ["letter", "min_score", "point", "remark"]


class GradingScaleSerializer(serializers.ModelSerializer):
    bands = BandSerializer(many=True)
    in_use = serializers.BooleanField(read_only=True)

    class Meta:
        model = GradingScale
        fields = ["id", "name", "pass_mark", "bands", "in_use"]

    def validate_bands(self, bands):
        lows = [b["min_score"] for b in bands]
        if len(set(lows)) != len(lows):
            raise serializers.ValidationError("Two grades have the same lowest score.")
        if 0 not in lows:
            raise serializers.ValidationError("One grade must start at 0, so every score has a grade.")
        return bands

    @transaction.atomic
    def create(self, data):
        bands = data.pop("bands")
        scale = GradingScale.objects.create(**data)
        GradeBand.objects.bulk_create([GradeBand(scale=scale, **b) for b in bands])
        return scale

    @transaction.atomic
    def update(self, scale, data):
        bands = data.pop("bands", None)
        scale = super().update(scale, data)
        if bands is not None:
            scale.bands.all().delete()
            GradeBand.objects.bulk_create([GradeBand(scale=scale, **b) for b in bands])
        return scale


class GradingScaleViewSet(BaseViewSet):
    queryset = GradingScale.objects.prefetch_related("bands")
    serializer_class = GradingScaleSerializer

    def check_write(self, obj=None, data=None):
        if obj and obj.in_use:
            fail("Published results use this grading scale. Create a new scale for the next academic year instead.")

    def perform_update(self, serializer):
        super().perform_update(serializer)
        # Unpublished sheets follow the new scale straight away.
        from assessment.engine import compute_sheet
        from assessment.models import MarkSheet

        for sheet in MarkSheet.objects.filter(Q(assignment__section__grade_level__grading_scale=serializer.instance) | Q(assignment__section__grade_level__grading_scale=None, term__year__grading_scale=serializer.instance)).exclude(state="published"):
            compute_sheet(sheet)


class YearSerializer(serializers.ModelSerializer):
    terms = model_serializer(Term)(many=True, read_only=True)

    class Meta:
        model = AcademicYear
        fields = ["id", "name", "start_date", "end_date", "status", "grading_scale", "terms"]
        read_only_fields = ["status"]

    def validate(self, data):
        start = data.get("start_date", getattr(self.instance, "start_date", None))
        end = data.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_date": "The year must end after it starts."})
        return data


class AcademicYearViewSet(BaseViewSet):
    queryset = AcademicYear.objects.prefetch_related("terms")
    serializer_class = YearSerializer

    def check_write(self, obj=None, data=None):
        if obj:
            ensure_open(obj)
            scale = (data or {}).get("grading_scale", obj.grading_scale)
            if scale != obj.grading_scale and obj.grading_scale and obj.grading_scale.in_use:
                fail("Results are already published for this year, so its grading scale cannot change.")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def activate(self, request, pk=None):
        year = self.get_object()
        ensure_open(year)
        other = AcademicYear.objects.filter(status="active").exclude(pk=year.pk).first()
        if other:
            fail(f"{other.name} is still active. Close it first.")
        if not year.grading_scale_id:
            fail("Choose a grading scale for this year first.")
        if sum(t.weight for t in year.terms.all()) != 100:
            fail("The term weights must add up to 100% before the year can start.")
        year.status = "active"
        year.save()
        audit(request, "year_activate", year)
        return Response(self.get_serializer(year).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def close(self, request, pk=None):
        from students.models import Enrollment

        year = self.get_object()
        if year.status != "active":
            fail("Only the active year can be closed.")
        waiting = Enrollment.objects.filter(year=year, status="active").count()
        if waiting:
            fail(f"{waiting} students still have no final promotion decision. Finish promotion before closing the year.")
        year.status = "closed"
        year.save()
        year.terms.update(status="closed")
        audit(request, "year_close", year)
        return Response(self.get_serializer(year).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def copy(self, request, pk=None):
        """Create the next year with this year's terms, sections, curriculum, assessment plan and rules."""
        from assessment.models import AssessmentType, PromotionRule

        old = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new = serializer.save(grading_scale=serializer.validated_data.get("grading_scale") or old.grading_scale)
        shift = new.start_date - old.start_date
        for term in old.terms.all():
            Term.objects.create(
                year=new, name=term.name, sequence=term.sequence, weight=term.weight,
                start_date=max(term.start_date + shift, new.start_date),
                end_date=min(term.end_date + shift, new.end_date),
            )
        with_teachers = bool(request.data.get("copy_teachers", True))
        curriculum = {}
        for item in old.curriculum.all():
            source = item.pk
            item.pk, item.year, item._state.adding = None, new, True
            item.save()
            curriculum[source] = item
        for section in old.sections.prefetch_related("assignments"):
            assignments = list(section.assignments.all())
            section._prefetched_objects_cache = {}
            section.pk, section.year, section._state.adding = None, new, True
            if not with_teachers:
                section.homeroom_teacher = None
            section.save()
            TeachingAssignment.objects.bulk_create([
                TeachingAssignment(
                    section=section, curriculum=curriculum[a.curriculum_id], teacher=a.teacher if with_teachers else None
                ) for a in assignments
            ])
        for model in (AssessmentType, PromotionRule):
            for item in model.objects.filter(year=old):
                must_pass = list(item.must_pass.all()) if model is PromotionRule else None
                item.pk, item.year, item._state.adding = None, new, True
                item.save()
                if must_pass is not None:
                    item.must_pass.set(must_pass)
        if request.data.get("copy_fees", True):
            from finance.services import copy_plans

            copy_plans(old, new)
        audit(request, "year_copy", new, summary=f"{old.name} copied to {new.name}")
        return Response(self.get_serializer(AcademicYear.objects.get(pk=new.pk)).data, status=201)


class TermSerializer(serializers.ModelSerializer):
    year_name = ro("year.name")

    class Meta:
        model = Term
        fields = "__all__"

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        year = get("year")
        if get("end_date") <= get("start_date"):
            raise serializers.ValidationError({"end_date": "The term must end after it starts."})
        if get("start_date") < year.start_date or get("end_date") > year.end_date:
            raise serializers.ValidationError({"start_date": f"The term must be inside {year.name}."})
        others = Term.objects.filter(year=year).exclude(pk=getattr(self.instance, "pk", None))
        if sum(t.weight for t in others) + get("weight") > 100:
            raise serializers.ValidationError({"weight": "The term weights of a year cannot be more than 100%."})
        return data


class TermViewSet(BaseViewSet):
    queryset = Term.objects.select_related("year")
    serializer_class = TermSerializer
    filters = {"year": "year_id"}

    def check_write(self, obj=None, data=None):
        ensure_open((data or {}).get("year") or obj.year)
        if obj and data and data.get("weight", obj.weight) != obj.weight:
            if obj.year.terms.filter(sheets__state="published").exists():
                fail("Results are already published for this year, so term weights cannot change.")


class YearScoped(BaseViewSet):
    def year_of(self, source):
        return source.year

    def check_write(self, obj=None, data=None):
        if obj:
            ensure_open(self.year_of(obj))
        if data and data.get("year"):
            ensure_open(data["year"])


class SectionViewSet(YearScoped):
    unique_fields = ("year", "grade_level", "campus", "name")
    queryset = Section.objects.select_related("grade_level", "stream", "campus", "homeroom_teacher", "year")
    serializer_class = model_serializer(
        Section, label=ro("label"), grade_name=ro("grade_level.name"), stream_name=ro("stream.name"),
        campus_name=ro("campus.name"), homeroom_name=ro("homeroom_teacher.display_name"),
        students=serializers.IntegerField(read_only=True, default=0),
    )
    filters = {"year": "year_id", "grade_level": "grade_level_id"}

    def get_queryset(self):
        qs = super().get_queryset().annotate(
            students=Count("enrollments", filter=Q(enrollments__status__in=["active", "completed"]))
        )
        from students.access import only_teaches
        from students.registration import open_duties

        user = self.request.user
        mine = Q(homeroom_teacher=user) | Q(pk__in=user.assignments.values("section"))
        if self.request.query_params.get("mine"):
            return qs.filter(mine)
        if only_teaches(user):  # also the grades the teacher registers now
            for duty in open_duties(user):
                mine |= Q(year=duty.period.year_id, grade_level__in=duty.grades.all())
            qs = qs.filter(mine)
        return qs

    def check_write(self, obj=None, data=None):
        super().check_write(obj, data)
        if obj and data and obj.enrollments.exists():
            for field in ("year", "grade_level", "stream"):
                if field in data and data[field] != getattr(obj, field):
                    fail("This section already has students, so its year, grade and stream cannot change.")


class CurriculumViewSet(YearScoped):
    unique_fields = ("year", "grade_level", "stream", "subject")
    queryset = Curriculum.objects.select_related("grade_level", "subject", "stream", "year")
    serializer_class = model_serializer(
        Curriculum, subject_name=ro("subject.name"), grade_name=ro("grade_level.name"), stream_name=ro("stream.name")
    )
    filters = {"year": "year_id", "grade_level": "grade_level_id"}


class AssignmentSerializer(serializers.ModelSerializer):
    section_label = ro("section.label")
    subject_name = ro("curriculum.subject.name")
    teacher_name = ro("teacher.display_name")

    class Meta:
        model = TeachingAssignment
        fields = "__all__"

    def validate(self, data):
        section = data.get("section") or self.instance.section
        item = data.get("curriculum") or self.instance.curriculum
        if (item.year_id, item.grade_level_id) != (section.year_id, section.grade_level_id):
            raise serializers.ValidationError({"curriculum": "This subject belongs to another grade or year."})
        if item.stream_id and item.stream_id != section.stream_id:
            raise serializers.ValidationError({"curriculum": "This subject belongs to another stream."})
        teacher = data.get("teacher")
        if teacher and not teacher.has_role(Role.TEACHER):
            raise serializers.ValidationError({"teacher": "Choose a user with the teacher role."})
        return data


class TeachingAssignmentViewSet(YearScoped):
    queryset = TeachingAssignment.objects.select_related(
        "section__grade_level", "section__stream", "section__year", "curriculum__subject", "teacher"
    )
    serializer_class = AssignmentSerializer
    filters = {"section": "section_id", "year": "section__year_id", "teacher": "teacher_id"}

    def year_of(self, source):
        return source.section.year

    def check_write(self, obj=None, data=None):
        super().check_write(obj, data)
        if data and data.get("section"):
            ensure_open(data["section"].year)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def fill(self, request):
        """Give a section every subject of its curriculum in one step."""
        section = Section.objects.select_related("year").get(pk=request.data.get("section"))
        ensure_open(section.year)
        wanted = Curriculum.objects.filter(year=section.year, grade_level=section.grade_level).filter(
            Q(stream=None) | Q(stream=section.stream)
        )
        made = [TeachingAssignment.objects.get_or_create(section=section, curriculum=c)[1] for c in wanted]
        audit(request, "assignment_fill", section, after={"added": sum(made)})
        return Response({"added": sum(made)})


class SlotSerializer(serializers.ModelSerializer):
    section = serializers.IntegerField(source="assignment.section_id", read_only=True)
    section_label = ro("assignment.section.label")
    subject_name = ro("assignment.curriculum.subject.name")
    teacher_name = ro("assignment.teacher.display_name")

    class Meta:
        model = TimetableSlot
        fields = "__all__"

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        assignment = get("assignment")
        section = assignment.section
        clashes = TimetableSlot.objects.filter(
            assignment__section__year=section.year, day=get("day"), period=get("period")
        ).exclude(pk=getattr(self.instance, "pk", None)).select_related("assignment__section__grade_level")
        if section.shift != "full":
            clashes = clashes.filter(assignment__section__shift__in=[section.shift, "full"])
        room = get("room") or section.room
        for other in clashes:
            o = other.assignment
            if o.section_id == section.id:
                raise serializers.ValidationError({"detail": f"{section} already has {o.curriculum.subject} at this time."})
            if assignment.teacher_id and o.teacher_id == assignment.teacher_id:
                raise serializers.ValidationError(
                    {"detail": f"{assignment.teacher.display_name} already teaches {o.section} at this time."}
                )
            if room and room == (other.room or o.section.room):
                raise serializers.ValidationError({"detail": f"Room {room} is already used by {o.section} at this time."})
        return data


class TimetableViewSet(YearScoped):
    queryset = TimetableSlot.objects.select_related(
        "assignment__section__grade_level", "assignment__section__stream", "assignment__section__year",
        "assignment__curriculum__subject", "assignment__teacher",
    )
    serializer_class = SlotSerializer
    read_roles = STAFF | {Role.PARENT, Role.STUDENT}
    filters = {"section": "assignment__section_id", "teacher": "assignment__teacher_id", "year": "assignment__section__year_id"}

    def year_of(self, source):
        return source.assignment.section.year

    def get_queryset(self):
        from students.access import visible_enrollments

        qs = super().get_queryset()
        if not self.request.user.has_role(*STAFF):
            qs = qs.filter(assignment__section__in=visible_enrollments(self.request.user).values("section"))
        return qs
