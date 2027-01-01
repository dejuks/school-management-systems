"""Front office, library, homework, study material, notices and calendar."""
import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import GradeLevel, Subject, TeachingAssignment
from students.models import Enrollment, Student

USER = settings.AUTH_USER_MODEL


def upload_path(instance, filename):
    return f"material/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


# ---------- Front office ----------


class Enquiry(SchoolOwned):
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20)
    child = models.CharField(max_length=160, blank=True)
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    source = models.CharField(max_length=12, default="visit", choices=[("visit", "Visit"), ("phone", "Phone"), ("family", "Another family"), ("online", "Online"), ("advert", "Advertisement"), ("other", "Other")])
    date = models.DateField()
    follow_up = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("applied", "Applied"), ("closed", "Closed")])
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name_plural = "enquiries"

    def __str__(self):
        return self.name


class Visitor(SchoolOwned):
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20, blank=True)
    purpose = models.CharField(max_length=160)
    host = models.CharField(max_length=160, blank=True)
    badge = models.CharField(max_length=20, blank=True)
    people = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    arrived = models.DateTimeField(auto_now_add=True)
    left = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-arrived"]

    def __str__(self):
        return self.name


class CallLog(SchoolOwned):
    direction = models.CharField(max_length=8, choices=[("incoming", "Incoming"), ("outgoing", "Outgoing")])
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20)
    date = models.DateField()
    subject = models.CharField(max_length=200)
    follow_up = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.name}: {self.subject}"


class PostItem(SchoolOwned):
    direction = models.CharField(max_length=8, choices=[("received", "Received"), ("sent", "Sent")])
    title = models.CharField(max_length=200)
    party = models.CharField(max_length=160)
    reference = models.CharField(max_length=60, blank=True)
    date = models.DateField()
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.title


# ---------- Library ----------


class Book(SchoolOwned):
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=160, blank=True)
    isbn = models.CharField(max_length=20, blank=True)
    publisher = models.CharField(max_length=120, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True)
    language = models.CharField(max_length=40, blank=True)
    shelf = models.CharField(max_length=40, blank=True)
    copies = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class Loan(SchoolOwned):
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="loans")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, null=True, blank=True, related_name="loans")
    staff = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="loans")
    issued_on = models.DateField()
    due_on = models.DateField()
    returned_on = models.DateField(null=True, blank=True)
    fine = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fine_paid = models.BooleanField(default=False)
    issued_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["returned_on", "due_on", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(student=None) ^ models.Q(staff=None), name="loan_has_one_borrower")]

    @property
    def borrower(self):
        return self.student.full_name if self.student_id else self.staff.display_name

    def __str__(self):
        return f"{self.book}: {self.borrower}"


# ---------- Class work ----------


class Homework(SchoolOwned):
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT, related_name="homework")
    title = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    given_on = models.DateField()
    due_on = models.DateField()
    file = models.FileField(upload_to=upload_path, blank=True)
    file_name = models.CharField(max_length=160, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-due_on", "-id"]

    def __str__(self):
        return f"{self.title} ({self.assignment})"


class HomeworkCheck(SchoolOwned):
    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name="checks")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="homework_checks")
    status = models.CharField(max_length=10, choices=[("done", "Done"), ("late", "Late"), ("partly", "Partly done"), ("missing", "Not done")])
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["homework", "enrollment"], name="uniq_homework_check")]


class Material(SchoolOwned):
    KINDS = [("notes", "Notes"), ("syllabus", "Syllabus"), ("worksheet", "Worksheet"), ("past_exam", "Past exam"), ("video", "Video"), ("other", "Other")]
    title = models.CharField(max_length=160)
    kind = models.CharField(max_length=10, choices=KINDS, default="notes")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, null=True, blank=True)
    file = models.FileField(upload_to=upload_path, blank=True)
    file_name = models.CharField(max_length=160, blank=True)
    link = models.URLField(blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.title


# ---------- Notices and calendar ----------

AUDIENCE = [("all", "Everyone"), ("staff", "Staff only"), ("families", "Parents and students")]


class Notice(SchoolOwned):
    title = models.CharField(max_length=160)
    text = models.TextField()
    audience = models.CharField(max_length=10, choices=AUDIENCE, default="all")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    show_from = models.DateField()
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", editable=False)

    class Meta:
        ordering = ["-show_from", "-id"]

    def __str__(self):
        return self.title


class Event(SchoolOwned):
    KINDS = [("holiday", "Holiday"), ("event", "Event"), ("exam", "Exam"), ("meeting", "Meeting"), ("deadline", "Deadline")]
    title = models.CharField(max_length=160)
    kind = models.CharField(max_length=10, choices=KINDS, default="event")
    start = models.DateField()
    end = models.DateField()
    audience = models.CharField(max_length=10, choices=AUDIENCE, default="all")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["start", "id"]

    def __str__(self):
        return self.title
