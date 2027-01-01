import datetime
import random
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from academics.models import TeachingAssignment
from academics.views import ensure_open
from accounts.api import OFFICE, STAFF, BaseViewSet, audit, fail, notify, require
from accounts.crud import AutoSerializer, crud
from accounts.models import Role
from campuslife.views import checked_file, family_enrollments, send_file
from students.access import family_users
from students.models import Enrollment

from .models import Attempt, Course, CourseLesson, LessonDone, LiveClass, OnlineExam, Question, Topic

FAMILY = {Role.PARENT, Role.STUDENT}
TEACH = {Role.TEACHER, Role.DIRECTOR, Role.PRINCIPAL}
EVERYONE = STAFF | FAMILY


def own_class(user, assignment):
    """Teachers work only on their own classes; the director and principal on all."""
    if not user.has_role(Role.DIRECTOR, Role.PRINCIPAL) and assignment.teacher_id != user.pk:
        raise PermissionDenied("This is not your class.")


def class_rule(user, prefix="assignment"):
    """Which classes a person may see things of."""
    rule = Q(**{f"{prefix}__section__in": family_enrollments(user).values("section")})
    if user.has_role(Role.TEACHER):
        rule |= Q(**{f"{prefix}__teacher": user})
    return rule


def class_families(assignment):
    for e in Enrollment.objects.filter(section=assignment.section, status="active").select_related("student__user"):
        yield from family_users(e.student)


# ---------- Online exams ----------


class QuestionSerializer(AutoSerializer):
    used = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Question
        fields = "__all__"
        read_only_fields = ["created_by"]

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        options, correct = get("options"), get("correct")
        if not isinstance(options, list) or not 2 <= len(options) <= 8 or not all(isinstance(o, str) and o.strip() for o in options):
            raise serializers.ValidationError({"options": "Write 2 to 8 answers."})
        if not isinstance(correct, list) or not correct or not all(type(c) is int and 0 <= c < len(options) for c in correct):
            raise serializers.ValidationError({"correct": "Mark at least one right answer."})
        data["correct"] = sorted(set(correct))
        return data


class QuestionViewSet(crud(Question, read=TEACH, write=TEACH, serializer=QuestionSerializer, search=("text",), filters={"subject": "subject_id", "grade_level": "grade_level_id"},
                           queryset=Question.objects.select_related("subject", "grade_level", "created_by").annotate(used=Count("exams")))):
    def check_write(self, obj=None, data=None):
        if obj and Attempt.objects.filter(exam__questions=obj).exists():
            fail("Students have already answered this question, so it cannot change. Write a new one.")

    def perform_create(self, serializer):
        audit(self.request, "question_add", serializer.save(created_by=self.request.user))


class ExamSerializer(AutoSerializer):
    section_label = serializers.CharField(source="assignment.section.label", read_only=True)
    subject_name = serializers.CharField(source="assignment.curriculum.subject.name", read_only=True)
    count = serializers.IntegerField(read_only=True, default=0)
    taken = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = OnlineExam
        fields = "__all__"

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        if get("closes") <= get("opens"):
            raise serializers.ValidationError({"closes": "The exam must close after it opens."})
        return data


def finish(attempt):
    """Mark the saved answers. An answer counts only if every right option, and no wrong one, is chosen."""
    questions = list(attempt.exam.questions.all())
    attempt.score = sum((q.marks for q in questions if sorted(attempt.answers.get(str(q.pk), [])) == q.correct), Decimal(0))
    attempt.out_of = sum((q.marks for q in questions), Decimal(0))
    attempt.submitted = min(timezone.now(), attempt.deadline)
    attempt.save()


def close_expired(**rule):
    for attempt in Attempt.objects.filter(submitted=None, deadline__lt=timezone.now(), **rule).select_related("exam"):
        finish(attempt)


class OnlineExamViewSet(crud(OnlineExam, read=EVERYONE, write=TEACH, serializer=ExamSerializer, queryset=OnlineExam.objects.select_related(
    "assignment__section__grade_level", "assignment__section__stream", "assignment__section__year", "assignment__curriculum__subject", "assignment__teacher"
).annotate(count=Count("questions", distinct=True), taken=Count("attempts", distinct=True)))):
    action_roles = {"start": {Role.STUDENT}, "answer": {Role.STUDENT}}

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.has_role(*OFFICE):
            return qs
        rule = class_rule(user)
        if not user.has_role(*STAFF):
            rule &= Q(published=True)
        return qs.filter(rule)

    def check_write(self, obj=None, data=None):
        for a in filter(None, [obj and obj.assignment, (data or {}).get("assignment")]):
            ensure_open(a.section.year)
            own_class(self.request.user, a)
        if obj and obj.attempts.exists():
            same_questions = data is not None and ("questions" not in data or set(data["questions"]) == set(obj.questions.all()))
            if not same_questions or any(data[f] != getattr(obj, f) for f in ("minutes", "assignment") if f in data):
                fail("Students have already started this exam. You can only change its title and its dates.")
        if data and data.get("published") and not (data.get("questions") or (obj and obj.questions.exists())):
            fail("Choose questions before you publish the exam.")

    @transaction.atomic
    def perform_update(self, serializer):
        before = serializer.instance.published
        super().perform_update(serializer)
        exam = serializer.instance
        if exam.published and not before:
            notify(class_families(exam.assignment), f"Online exam: {exam.title}", f"Opens {timezone.localtime(exam.opens):%d %b %H:%M}", "/online-exams")

    def list(self, request, *args, **kwargs):
        rows = list(self.get_queryset())
        data = self.get_serializer(rows, many=True).data
        if request.user.has_role(*FAMILY):
            mine = list(family_enrollments(request.user).select_related("student"))
            close_expired(enrollment__in=mine)
            tries = {(a.exam_id, a.enrollment_id): a for a in Attempt.objects.filter(enrollment__in=mine)}
            for row, exam in zip(data, rows):
                row["results"] = [{"name": e.student.first_name, **self.result(tries.get((exam.pk, e.pk)))} for e in mine if e.section_id == exam.assignment.section_id]
        return Response(data)

    @staticmethod
    def result(attempt):
        if not attempt:
            return {"state": "new"}
        if not attempt.submitted:
            return {"state": "running"}
        return {"state": "done", "score": attempt.score, "out_of": attempt.out_of}

    @action(detail=True, methods=["get"])
    def results(self, request, pk=None):
        require(request.user, STAFF)
        exam = self.get_object()
        close_expired(exam=exam)
        tries = {a.enrollment_id: a for a in exam.attempts.all()}
        return Response({"exam": self.get_serializer(exam).data, "rows": [
            {"enrollment": e.pk, "name": e.student.full_name, "student_no": e.student.student_no, **self.result(tries.get(e.pk))}
            for e in Enrollment.objects.filter(section=exam.assignment.section, status="active").select_related("student")
        ]})

    def sitting(self, request):
        exam = self.get_object()
        enrollment = Enrollment.objects.filter(student__user=request.user, section=exam.assignment.section, status="active").first()
        if not enrollment or not exam.published:
            raise PermissionDenied("This exam is not for your class.")
        return exam, enrollment

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def start(self, request, pk=None):
        exam, enrollment = self.sitting(request)
        now = timezone.now()
        attempt = Attempt.objects.filter(exam=exam, enrollment=enrollment).first()
        if not attempt:
            if now < exam.opens:
                fail("This exam is not open yet.")
            if now >= exam.closes:
                fail("This exam is closed.")
            attempt = Attempt.objects.create(exam=exam, enrollment=enrollment, started=now, deadline=min(now + datetime.timedelta(minutes=exam.minutes), exam.closes))
        if not attempt.submitted and now > attempt.deadline:
            finish(attempt)
        questions = list(exam.questions.all())
        random.Random(attempt.pk).shuffle(questions)
        done = bool(attempt.submitted)
        reveal = done and now >= exam.closes  # right answers only when nobody can still take the exam
        return Response({
            "title": exam.title, "instructions": exam.instructions, "deadline": attempt.deadline, "now": now, "done": done, "score": attempt.score, "out_of": attempt.out_of,
            "passed": done and attempt.out_of and attempt.score * 100 >= attempt.out_of * exam.pass_percent, "closes": exam.closes, "answers": attempt.answers,
            "questions": [{"id": q.pk, "text": q.text, "options": q.options, "marks": q.marks, "many": len(q.correct) > 1, **({"correct": q.correct} if reveal else {})} for q in questions] if not done or reveal else [],
        })

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def answer(self, request, pk=None):
        """Saves answers as the student goes. `finish` hands the exam in."""
        exam, enrollment = self.sitting(request)
        attempt = get_object_or_404(Attempt.objects.select_for_update(), exam=exam, enrollment=enrollment)
        if attempt.submitted:
            fail("This exam is already handed in.")
        # A short allowance for slow connections; after that the last saved answers count.
        if timezone.now() <= attempt.deadline + datetime.timedelta(seconds=20):
            allowed = {str(q.pk): len(q.options) for q in exam.questions.all()}
            for key, chosen in (request.data.get("answers") or {}).items():
                if key in allowed and isinstance(chosen, list) and all(type(c) is int and 0 <= c < allowed[key] for c in chosen):
                    attempt.answers[key] = sorted(set(chosen))
            attempt.save()
        if request.data.get("finish") or timezone.now() > attempt.deadline:
            finish(attempt)
        return Response({"done": bool(attempt.submitted)})


# ---------- Lesson plan ----------


class TopicViewSet(crud(Topic, read=EVERYONE, write=TEACH, filters={"assignment": "assignment_id"}, queryset=Topic.objects.select_related("assignment__section__grade_level", "assignment__section__stream", "assignment__section__year", "assignment__curriculum__subject"))):
    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        return qs if user.has_role(*OFFICE) else qs.filter(class_rule(user))

    def check_write(self, obj=None, data=None):
        for a in filter(None, [obj and obj.assignment, (data or {}).get("assignment")]):
            ensure_open(a.section.year)
            own_class(self.request.user, a)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def copy(self, request):
        """Copy the topics of one class to another class, for example last year's."""
        source, target = (get_object_or_404(TeachingAssignment, pk=request.data.get(k)) for k in ("source", "target"))
        self.check_write(data={"assignment": target})
        have = set(target.topics.values_list("lesson", "title"))
        new = [Topic(assignment=target, lesson=t.lesson, title=t.title, objectives=t.objectives, activities=t.activities) for t in source.topics.all() if (t.lesson, t.title) not in have]
        Topic.objects.bulk_create(new)
        audit(request, "topics_copy", target, after={"copied": len(new)})
        return Response({"copied": len(new)})


@api_view(["GET"])
def syllabus_status(request):
    require(request.user, STAFF)
    rows = TeachingAssignment.objects.filter(section__year__status="active").select_related("section__grade_level", "section__stream", "curriculum__subject", "teacher")
    if not request.user.has_role(*OFFICE):
        rows = rows.filter(teacher=request.user)
    rows = rows.annotate(n=Count("topics"), done=Count("topics", filter=Q(topics__taught_on__isnull=False)))
    return Response([{"id": a.pk, "section": a.section.label, "subject": a.curriculum.subject.name, "teacher": a.teacher and a.teacher.display_name, "topics": a.n, "taught": a.done} for a in rows])


# ---------- Live classes ----------


class LiveClassViewSet(crud(LiveClass, read=EVERYONE, write=TEACH | {Role.ADMIN}, queryset=LiveClass.objects.select_related("assignment__section__grade_level", "assignment__section__stream", "assignment__curriculum__subject", "created_by"))):
    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.has_role(*OFFICE):
            return qs
        rule = class_rule(user)
        return qs.filter(rule | Q(assignment=None) if user.has_role(*STAFF) else rule)

    def check_write(self, obj=None, data=None):
        for a in filter(None, [obj and obj.assignment, (data or {}).get("assignment")]):
            own_class(self.request.user, a)
        if data and data.get("link") and not data["link"].startswith("https://"):
            fail("The link must start with https://")

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        item = serializer.save(created_by=self.request.user)
        audit(self.request, "live_class_add", item)
        when = f"{timezone.localtime(item.starts):%d %b %H:%M}"
        if item.assignment:
            notify(class_families(item.assignment), f"Live class: {item.title}", when, "/live-classes")


# ---------- Online courses ----------


class CourseSerializer(AutoSerializer):
    count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Course
        fields = "__all__"


class CourseViewSet(crud(Course, read=EVERYONE, write=TEACH, serializer=CourseSerializer, queryset=Course.objects.select_related("grade_level", "subject", "created_by").annotate(count=Count("lessons")))):
    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.has_role(*STAFF):
            return qs
        return qs.filter(Q(grade_level=None) | Q(grade_level__in=family_enrollments(user).values("grade_level")), published=True)

    def check_write(self, obj=None, data=None):
        if obj and obj.created_by_id != self.request.user.pk and not self.request.user.has_role(Role.DIRECTOR, Role.PRINCIPAL):
            raise PermissionDenied("Only the teacher who made this course can change it.")

    def perform_create(self, serializer):
        audit(self.request, "course_add", serializer.save(created_by=self.request.user))

    def retrieve(self, request, *args, **kwargs):
        course = self.get_object()
        student = getattr(request.user, "student", None)
        done = set(LessonDone.objects.filter(student=student, lesson__course=course).values_list("lesson_id", flat=True)) if student else set()
        own = course.created_by_id == request.user.pk or request.user.has_role(Role.DIRECTOR, Role.PRINCIPAL)
        return Response({**self.get_serializer(course).data, "can_edit": own, "is_student": bool(student), "lessons": [
            {"id": l.pk, "order": l.order, "title": l.title, "text": l.text, "video": l.video, "file_name": l.file_name, "done": l.pk in done} for l in course.lessons.all()]})


class LessonSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseLesson
        exclude = ["file"]
        read_only_fields = ["file_name"]


class CourseLessonViewSet(BaseViewSet):
    queryset = CourseLesson.objects.select_related("course")
    serializer_class = LessonSerializer
    read_roles, write_roles = EVERYONE, TEACH
    action_roles = {"done": {Role.STUDENT}}
    http_method_names = ["get", "post", "delete"]

    def get_queryset(self):
        view = CourseViewSet(request=self.request, action="retrieve", kwargs={})
        return super().get_queryset().filter(course__in=view.get_queryset().values("pk"))

    def check_write(self, obj=None, data=None):
        CourseViewSet(request=self.request).check_write(obj=obj.course if obj else data["course"])
        if data and data.get("video") and not data["video"].startswith("https://"):
            fail("The video link must start with https://")

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        upload = self.request.FILES.get("file")
        audit(self.request, "lesson_add", serializer.save(**(checked_file(upload) if upload else {})))

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        return send_file(self.get_object())

    @action(detail=True, methods=["post"])
    def done(self, request, pk=None):
        lesson, student = self.get_object(), request.user.student
        if request.data.get("done"):
            LessonDone.objects.get_or_create(lesson=lesson, student=student)
        else:
            LessonDone.objects.filter(lesson=lesson, student=student).delete()
        return Response({"ok": True})
