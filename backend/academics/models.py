import datetime
import uuid
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.tenancy import UNSET, SchoolOwned, current

PERCENT = [MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))]

# Ethiopian general education: pre-primary, primary 1-6, middle 7-8, secondary 9-12.
LEVELS = [(-2, "Nursery"), (-1, "LKG"), (0, "UKG"), *[(n, f"Grade {n}") for n in range(1, 13)]]


def stage_of(order):
    return "kg" if order < 1 else "primary" if order <= 6 else "middle" if order <= 8 else "secondary"


def logo_path(instance, filename):
    return f"logos/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


class School(models.Model):
    """One row per school: its profile, place and academic policy."""

    OWNERSHIP = [("government", "Government"), ("private", "Private"), ("community", "Community"), ("faith", "Faith-based"), ("ngo", "NGO")]
    THEMES = [("indigo", "Simien indigo"), ("teal", "Lake Tana teal"), ("plum", "Jacaranda purple"), ("coral", "Awash sunset"), ("green", "Highland green")]

    name = models.CharField(max_length=200, default="My School")
    code = models.CharField(max_length=20, unique=True, default="SCH", help_text="Starts every student number. Letters and numbers only")
    motto = models.CharField(max_length=200, blank=True)
    active = models.BooleanField(default=True, help_text="Off: nobody of this school can sign in")
    ownership = models.CharField(max_length=12, choices=OWNERSHIP, default="private")
    from_level = models.SmallIntegerField(default=1, choices=LEVELS)
    to_level = models.SmallIntegerField(default=12, choices=LEVELS)
    area = models.ForeignKey("network.Area", on_delete=models.PROTECT, null=True, blank=True, related_name="schools", help_text="The woreda")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(Decimal("3")), MaxValueValidator(Decimal("15"))])
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(Decimal("32")), MaxValueValidator(Decimal("48.5"))])
    logo = models.FileField(upload_to=logo_path, blank=True)
    theme = models.CharField(max_length=10, choices=THEMES, default="indigo")
    founded = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Year the school opened")
    # Region, zone and woreda as text, for letterheads. Filled from `area`.
    region = models.CharField(max_length=80, blank=True)
    zone = models.CharField(max_length=80, blank=True)
    woreda = models.CharField(max_length=80, blank=True)
    kebele = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    principal_name = models.CharField(max_length=120, blank=True)

    calendar = models.CharField(
        max_length=12, default="both",
        choices=[("gregorian", "Gregorian"), ("ethiopian", "Ethiopian"), ("both", "Both")],
    )
    decimals = models.PositiveSmallIntegerField(default=2, validators=[MaxValueValidator(2)])
    show_rank = models.BooleanField(default=True)
    tie_handling = models.CharField(
        max_length=12, default="competition",
        choices=[("competition", "1, 1, 3 (skip after a tie)"), ("dense", "1, 1, 2 (no skip)")],
    )
    absent_policy = models.CharField(
        max_length=12, default="incomplete",
        choices=[("incomplete", "Result stays incomplete until a make-up mark"), ("zero", "Counts as zero")],
    )
    attendance_edit_days = models.PositiveSmallIntegerField(default=1)
    library_days = models.PositiveSmallIntegerField(default=14)
    library_max_loans = models.PositiveSmallIntegerField(default=3)
    library_fine = models.DecimalField(max_digits=8, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))], help_text="Birr per day late")
    late_after = models.TimeField(default=datetime.time(8, 15), help_text="A card scanned after this time counts as late")
    pension_staff = models.DecimalField(max_digits=5, decimal_places=2, default=7, validators=PERCENT)
    pension_employer = models.DecimalField(max_digits=5, decimal_places=2, default=11, validators=PERCENT)
    pension_before_tax = models.BooleanField(default=False, help_text="Take the pension off before the income tax is worked out")
    hidden_modules = models.JSONField(default=list, blank=True)
    accept_applications = models.BooleanField(default=True)

    @classmethod
    def get(cls):
        """The school of this request; outside a request, the first one."""
        now = current()
        if now is UNSET:
            return cls.objects.order_by("pk").first() or cls.objects.create()
        school = cls.objects.filter(pk=now).first() if now else None
        if not school:
            from rest_framework.exceptions import NotFound
            raise NotFound("Choose a school first.")
        return school

    def save(self, *args, **kwargs):
        if self.area_id:
            places = {a.kind: a.name for a in self.area.chain}
            self.region = places.get("region", "")
            self.zone = places.get("zone") or places.get("city", "")
            self.woreda = ", ".join(p for p in (places.get("woreda"), places.get("subcity")) if p)
        super().save(*args, **kwargs)

    @property
    def levels_label(self):
        names = dict(LEVELS)
        return names[self.from_level] if self.from_level == self.to_level else f"{names[self.from_level]} to {names[self.to_level]}"

    def __str__(self):
        return self.name


class Campus(SchoolOwned):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20)
    address = models.CharField(max_length=200, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "code"], name="school_campus_code")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class GradingScale(SchoolOwned):
    name = models.CharField(max_length=80)
    pass_mark = models.DecimalField(max_digits=5, decimal_places=2, default=50, validators=PERCENT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_gradingscale_name")]

    def __str__(self):
        return self.name

    @property
    def in_use(self):
        """True once published results rely on it: it is then frozen; copy it to change it."""
        from assessment.models import MarkSheet

        return MarkSheet.objects.filter(state="published").filter(
            models.Q(assignment__section__grade_level__grading_scale=self)
            | models.Q(assignment__section__grade_level__grading_scale=None, term__year__grading_scale=self)
        ).exists()


class GradeBand(SchoolOwned):
    scale = models.ForeignKey(GradingScale, on_delete=models.CASCADE, related_name="bands")
    letter = models.CharField(max_length=10)
    min_score = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    point = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    remark = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-min_score"]
        constraints = [models.UniqueConstraint(fields=["scale", "min_score"], name="uniq_band_min")]


class AcademicYear(SchoolOwned):
    name = models.CharField(max_length=40, help_text="For example: 2019 E.C.")
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(
        max_length=10, default="planned",
        choices=[("planned", "Planned"), ("active", "Active"), ("closed", "Closed")],
    )
    grading_scale = models.ForeignKey(GradingScale, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_academicyear_name"), 
            models.UniqueConstraint(fields=["school", "status"], condition=models.Q(status="active"), name="one_active_year")
        ]

    def __str__(self):
        return self.name


class Term(SchoolOwned):
    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="terms")
    name = models.CharField(max_length=40)
    sequence = models.PositiveSmallIntegerField()
    start_date = models.DateField()
    end_date = models.DateField()
    weight = models.DecimalField(
        max_digits=5, decimal_places=2, default=50, validators=PERCENT, help_text="Share of the yearly result, in %"
    )
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("closed", "Closed")])

    class Meta:
        ordering = ["year", "sequence"]
        constraints = [models.UniqueConstraint(fields=["year", "sequence"], name="uniq_term_seq")]

    def __str__(self):
        return f"{self.name}, {self.year}"


class GradeLevel(SchoolOwned):
    name = models.CharField(max_length=40)
    order = models.SmallIntegerField()
    marking = models.CharField(
        max_length=8, default="number",
        choices=[("number", "Numbers: 94"), ("letter", "Letters: A, B, C"), ("both", "Numbers and letters: 94 (A)")],
    )
    grading_scale = models.ForeignKey(GradingScale, on_delete=models.PROTECT, null=True, blank=True, related_name="+", help_text="Empty: the scale of the year")
    is_final = models.BooleanField(default=False, help_text="Students who pass this grade graduate")
    uses_streams = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_gradelevel_name"), models.UniqueConstraint(fields=["school", "order"], name="school_gradelevel_order")]
        ordering = ["order"]

    def __str__(self):
        return self.name

    @property
    def stage(self):
        return stage_of(self.order)

    @property
    def next(self):
        return GradeLevel.objects.filter(order__gt=self.order).order_by("order").first()


class Stream(SchoolOwned):
    name = models.CharField(max_length=60)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_stream_name")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Subject(SchoolOwned):
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=12)
    department = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_subject_name"), models.UniqueConstraint(fields=["school", "code"], name="school_subject_code")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Section(SchoolOwned):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="sections")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, related_name="sections")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, null=True, blank=True)
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT, null=True, blank=True)
    name = models.CharField(max_length=20)
    capacity = models.PositiveSmallIntegerField(default=50)
    shift = models.CharField(
        max_length=10, default="full", choices=[("full", "Full day"), ("morning", "Morning"), ("afternoon", "Afternoon")]
    )
    room = models.CharField(max_length=40, blank=True)
    homeroom_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="homerooms"
    )

    class Meta:
        ordering = ["grade_level__order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["year", "grade_level", "campus", "name"], name="uniq_section", nulls_distinct=False)
        ]

    @property
    def label(self):
        stream = f" ({self.stream.name})" if self.stream_id else ""
        return f"{self.grade_level.name} {self.name}{stream}"

    def __str__(self):
        return self.label


class Curriculum(SchoolOwned):
    """A subject taught in a grade in one academic year. Kept per year so history never changes."""

    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="curriculum")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, related_name="curriculum")
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT, null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    mandatory = models.BooleanField(default=True)
    weekly_periods = models.PositiveSmallIntegerField(default=4)
    credit = models.DecimalField(
        max_digits=4, decimal_places=2, default=1, validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Weight of this subject in the student's average",
    )
    counts_in_average = models.BooleanField(default=True)

    class Meta:
        ordering = ["grade_level__order", "subject__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["year", "grade_level", "stream", "subject"], name="uniq_curriculum", nulls_distinct=False
            )
        ]

    def __str__(self):
        return f"{self.subject} – {self.grade_level}"


class TeachingAssignment(SchoolOwned):
    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="assignments")
    curriculum = models.ForeignKey(Curriculum, on_delete=models.PROTECT, related_name="assignments")
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="assignments"
    )

    class Meta:
        ordering = ["section__grade_level__order", "section__name", "curriculum__subject__name"]
        constraints = [models.UniqueConstraint(fields=["section", "curriculum"], name="uniq_assignment")]

    def __str__(self):
        return f"{self.curriculum.subject} – {self.section}"


class TimetableSlot(SchoolOwned):
    DAYS = [(1, "Monday"), (2, "Tuesday"), (3, "Wednesday"), (4, "Thursday"), (5, "Friday"), (6, "Saturday")]
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.CASCADE, related_name="slots")
    day = models.PositiveSmallIntegerField(choices=DAYS)
    period = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    room = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["day", "period"]
        constraints = [models.UniqueConstraint(fields=["assignment", "day", "period"], name="uniq_slot")]

    def __str__(self):
        return f"{self.assignment}, {self.get_day_display()} period {self.period}"
