"""Online exams, lesson plans, live classes and online courses."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import GradeLevel, Subject, TeachingAssignment
from campuslife.models import upload_path
from students.models import Enrollment, Student

USER = settings.AUTH_USER_MODEL


class Question(SchoolOwned):
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    text = models.TextField()
    options = models.JSONField(help_text="List of answer texts")
    correct = models.JSONField(help_text="Positions of the right answers, starting at 0")
    marks = models.DecimalField(max_digits=5, decimal_places=2, default=1, validators=[MinValueValidator(Decimal("0.25"))])
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.text[:80]


class OnlineExam(SchoolOwned):
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT, related_name="online_exams")
    title = models.CharField(max_length=160)
    instructions = models.TextField(blank=True)
    opens = models.DateTimeField()
    closes = models.DateTimeField()
    minutes = models.PositiveSmallIntegerField(default=30, validators=[MinValueValidator(1), MaxValueValidator(300)])
    pass_percent = models.PositiveSmallIntegerField(default=50, validators=[MaxValueValidator(100)])
    published = models.BooleanField(default=False)
    questions = models.ManyToManyField(Question, related_name="exams", blank=True)

    class Meta:
        ordering = ["-opens"]

    def __str__(self):
        return self.title


class Attempt(SchoolOwned):
    exam = models.ForeignKey(OnlineExam, on_delete=models.PROTECT, related_name="attempts")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="online_attempts")
    started = models.DateTimeField()
    deadline = models.DateTimeField()
    submitted = models.DateTimeField(null=True)
    answers = models.JSONField(default=dict)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True)
    out_of = models.DecimalField(max_digits=7, decimal_places=2, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["exam", "enrollment"], name="one_attempt")]


class Topic(SchoolOwned):
    """The syllabus of one class: lessons and their topics, ticked off when taught."""

    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.CASCADE, related_name="topics")
    lesson = models.CharField(max_length=160)
    title = models.CharField(max_length=200)
    planned_on = models.DateField(null=True, blank=True)
    taught_on = models.DateField(null=True, blank=True)
    objectives = models.TextField(blank=True)
    activities = models.TextField(blank=True)

    class Meta:
        ordering = ["planned_on", "id"]

    def __str__(self):
        return f"{self.lesson}: {self.title}"


class LiveClass(SchoolOwned):
    """A Zoom or Google Meet link, for one class or for a staff meeting."""

    title = models.CharField(max_length=160)
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT, null=True, blank=True, related_name="live_classes")
    starts = models.DateTimeField()
    minutes = models.PositiveSmallIntegerField(default=40)
    link = models.URLField()
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", editable=False)

    class Meta:
        ordering = ["-starts"]

    def __str__(self):
        return self.title


class Course(SchoolOwned):
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, null=True, blank=True)
    published = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", editable=False)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.title


class CourseLesson(SchoolOwned):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    order = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    video = models.URLField(blank=True)
    file = models.FileField(upload_to=upload_path, blank=True)
    file_name = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class LessonDone(SchoolOwned):
    lesson = models.ForeignKey(CourseLesson, on_delete=models.CASCADE, related_name="done")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="lessons_done")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["lesson", "student"], name="uniq_lesson_done")]
