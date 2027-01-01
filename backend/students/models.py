import uuid
from pathlib import Path

from django.conf import settings
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import AcademicYear, Campus, Curriculum, GradeLevel, Section, Stream

SEX = [("F", "Female"), ("M", "Male")]
RELATIONSHIPS = [
    ("father", "Father"), ("mother", "Mother"), ("grandparent", "Grandparent"), ("sibling", "Brother / sister"),
    ("uncle_aunt", "Uncle / aunt"), ("guardian", "Legal guardian"), ("other", "Other"),
]


def normalize_phone(value):
    """0911..., 911..., 251911... and +251 911... all become +251911..."""
    text = str(value or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if not digits:
        return ""
    if digits.startswith("251") and len(digits) == 12:
        return "+" + digits
    if digits.startswith("0") and len(digits) == 10:
        return "+251" + digits[1:]
    if len(digits) == 9 and digits[0] in "79":
        return "+251" + digits
    return ("+" if text.startswith("+") else "") + digits


class PersonName(SchoolOwned):
    """Ethiopian naming: own name, father's name, grandfather's name."""

    first_name = models.CharField(max_length=60)
    father_name = models.CharField(max_length=60)
    grandfather_name = models.CharField(max_length=60, blank=True)

    class Meta:
        abstract = True

    @property
    def full_name(self):
        return " ".join(p for p in (self.first_name, self.father_name, self.grandfather_name) if p)

    def __str__(self):
        return self.full_name


class StudentCategory(SchoolOwned):
    name = models.CharField(max_length=80)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_studentcategory_name")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class House(SchoolOwned):
    name = models.CharField(max_length=80)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_house_name")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Student(PersonName):
    STATUS = [
        ("active", "Active"), ("suspended", "Suspended"), ("transferred", "Transferred"),
        ("withdrawn", "Withdrawn"), ("graduated", "Graduated"),
    ]
    student_no = models.CharField(max_length=30)
    national_id = models.CharField(max_length=40, blank=True)
    sex = models.CharField(max_length=1, choices=SEX)
    birth_date = models.DateField()
    birth_place = models.CharField(max_length=120, blank=True)
    nationality = models.CharField(max_length=60, default="Ethiopian")
    mother_name = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=200, blank=True)
    previous_school = models.CharField(max_length=160, blank=True)
    category = models.ForeignKey(StudentCategory, on_delete=models.SET_NULL, null=True, blank=True)
    house = models.ForeignKey(House, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="active")
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="student")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "student_no"], name="school_student_student_no")]
        ordering = ["first_name", "father_name", "grandfather_name"]


class Guardian(SchoolOwned):
    full_name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    occupation = models.CharField(max_length=80, blank=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="guardian")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "phone"], name="school_guardian_phone")]

    def __str__(self):
        return self.full_name


class StudentGuardian(SchoolOwned):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="guardian_links")
    guardian = models.ForeignKey(Guardian, on_delete=models.PROTECT, related_name="student_links")
    relationship = models.CharField(max_length=20, choices=RELATIONSHIPS, default="guardian")
    is_primary = models.BooleanField(default=False)
    portal_access = models.BooleanField(default=True, help_text="Turn off for a custody or access restriction")
    can_pickup = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_primary", "id"]
        constraints = [models.UniqueConstraint(fields=["student", "guardian"], name="uniq_student_guardian")]


class Application(PersonName):
    STATUS = [
        ("submitted", "Submitted"), ("under_review", "Under review"), ("assessment", "Entrance assessment"),
        ("waitlisted", "Waitlisted"), ("offered", "Accepted"), ("rejected", "Rejected"),
        ("enrolled", "Enrolled"), ("withdrawn", "Withdrawn"),
    ]
    MOVES = {
        "submitted": ["under_review", "assessment", "offered", "waitlisted", "rejected", "withdrawn"],
        "under_review": ["assessment", "offered", "waitlisted", "rejected", "withdrawn"],
        "assessment": ["offered", "waitlisted", "rejected", "withdrawn"],
        "waitlisted": ["offered", "rejected", "withdrawn"],
        "offered": ["waitlisted", "withdrawn"],
        "rejected": ["under_review"],
        "withdrawn": ["under_review"],
        "enrolled": [],
    }
    application_no = models.CharField(max_length=30, editable=False)
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="applications")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT)
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT, null=True, blank=True)
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, null=True, blank=True)
    sex = models.CharField(max_length=1, choices=SEX)
    birth_date = models.DateField()
    birth_place = models.CharField(max_length=120, blank=True)
    nationality = models.CharField(max_length=60, default="Ethiopian")
    mother_name = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=200, blank=True)
    previous_school = models.CharField(max_length=160, blank=True)
    previous_average = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    guardian_name = models.CharField(max_length=160)
    guardian_phone = models.CharField(max_length=20)
    guardian_email = models.EmailField(blank=True)
    guardian_relationship = models.CharField(max_length=20, choices=RELATIONSHIPS, default="father")
    status = models.CharField(max_length=14, choices=STATUS, default="submitted", editable=False)
    entrance_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    decision_note = models.TextField(blank=True)
    offer_expires = models.DateField(null=True, blank=True)
    online = models.BooleanField(default=False, editable=False)
    student = models.OneToOneField(Student, on_delete=models.PROTECT, null=True, editable=False, related_name="application")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "application_no"], name="school_application_application_no")]
        ordering = ["-id"]


class Enrollment(SchoolOwned):
    ENTRY = [
        ("new", "New student"), ("transfer_in", "Transfer in"), ("promoted", "Promoted"),
        ("conditional", "Promoted on condition"), ("repeat", "Repeating"),
    ]
    STATUS = [("active", "Active"), ("completed", "Completed"), ("transferred", "Transferred"), ("withdrawn", "Withdrawn")]
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="enrollments")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT)
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT, null=True, blank=True)
    section = models.ForeignKey(Section, on_delete=models.PROTECT, null=True, blank=True, related_name="enrollments")
    entry = models.CharField(max_length=12, choices=ENTRY, default="new")
    status = models.CharField(max_length=12, choices=STATUS, default="active")
    enrolled_on = models.DateField()
    left_on = models.DateField(null=True, blank=True)
    electives = models.ManyToManyField(Curriculum, blank=True)

    class Meta:
        ordering = ["student__first_name", "student__father_name", "student__grandfather_name"]
        constraints = [models.UniqueConstraint(fields=["student", "year"], name="one_enrollment_per_year")]

    def __str__(self):
        return f"{self.student} – {self.section or self.grade_level}, {self.year}"


class StudentEvent(SchoolOwned):
    """Chronological history shown on the student's page."""

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=30)
    text = models.CharField(max_length=300)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


def document_path(instance, filename):
    return f"documents/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class Document(SchoolOwned):
    TYPES = [
        ("birth_certificate", "Birth certificate"), ("report_card", "Previous report card"),
        ("transfer_letter", "Transfer / clearance letter"), ("photo", "Photo"),
        ("guardian_id", "Guardian ID"), ("medical", "Medical document"), ("other", "Other"),
    ]
    application = models.ForeignKey(Application, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    type = models.CharField(max_length=20, choices=TYPES)
    file = models.FileField(upload_to=document_path)
    name = models.CharField(max_length=160)
    verified = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class RegistrationPeriod(SchoolOwned):
    """The days on which chosen teachers register students for a school year."""

    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="registration_periods")
    name = models.CharField(max_length=80, default="Registration")
    opens = models.DateField()
    closes = models.DateField()

    class Meta:
        ordering = ["-opens", "-id"]

    def __str__(self):
        return f"{self.name}, {self.year}"


class RegistrationDuty(SchoolOwned):
    """One teacher registers one or more grades in a period."""

    period = models.ForeignKey(RegistrationPeriod, on_delete=models.CASCADE, related_name="duties")
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="registration_duties")
    grades = models.ManyToManyField(GradeLevel, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["period", "teacher"], name="uniq_registration_duty")]

    def __str__(self):
        return f"{self.teacher}, {self.period}"
