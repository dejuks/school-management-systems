"""Above the schools: regions, zones, cities, sub-cities and woredas, and the public exams of grades 6, 8 and 12."""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

PERCENT = [MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))]


class Area(models.Model):
    """Town: region, city, sub-city, woreda. Countryside: region, zone, woreda."""

    KINDS = [("region", "Region"), ("zone", "Zone"), ("city", "City"), ("subcity", "Sub-city"), ("woreda", "Woreda")]
    UNDER = {"region": [None], "zone": ["region"], "city": ["region", None], "subcity": ["city"], "woreda": ["subcity", "zone", "city"]}
    kind = models.CharField(max_length=10, choices=KINDS)
    name = models.CharField(max_length=80)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    path = models.CharField(max_length=120, editable=False, db_index=True, help_text="Ids from the top, for example /1/4/9/")
    urban = models.BooleanField(editable=False, default=False)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["parent", "kind", "name"], name="uniq_area", nulls_distinct=False)]

    def clean(self):
        above = self.parent.kind if self.parent_id else None
        if above not in self.UNDER[self.kind]:
            wanted = " or ".join(dict(self.KINDS)[k].lower() for k in self.UNDER[self.kind] if k) or "nothing"
            raise ValidationError(f"A {self.get_kind_display().lower()} belongs under: {wanted}.")

    def save(self, *args, **kwargs):
        self.clean()
        self.urban = self.kind in ("city", "subcity") or bool(self.parent_id and self.parent.urban)
        super().save(*args, **kwargs)
        path = f"{self.parent.path if self.parent_id else '/'}{self.pk}/"
        if path != self.path:
            self.path = path
            type(self).objects.filter(pk=self.pk).update(path=path)

    @property
    def chain(self):
        ids = [int(p) for p in self.path.split("/") if p]
        found = Area.objects.in_bulk(ids)
        return [found[i] for i in ids if i in found]

    @property
    def full_name(self):
        return ", ".join(a.name for a in reversed(self.chain))

    def __str__(self):
        return self.name


class PublicExam(models.Model):
    """One sitting of the Grade 6, 8 or 12 exam. Set once by the platform, used by every school it covers."""

    GRADES = [(6, "Grade 6 exam"), (8, "Grade 8 exam"), (12, "Grade 12 national exam")]
    STATES = [("registration", "Schools register candidates"), ("results", "Schools enter results"), ("closed", "Closed")]
    grade = models.PositiveSmallIntegerField(choices=GRADES)
    ec_year = models.PositiveSmallIntegerField("Year (E.C.)", validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    name = models.CharField(max_length=120)
    area = models.ForeignKey(Area, on_delete=models.PROTECT, null=True, blank=True, help_text="Empty: for every school")
    starts = models.DateField(null=True, blank=True)
    ends = models.DateField(null=True, blank=True)
    pass_percent = models.DecimalField(max_digits=5, decimal_places=2, default=50, validators=PERCENT)
    # [{"name": "Mathematics", "max": 100, "stream": ""}]; stream is empty, "Natural Science" or "Social Science"
    subjects = models.JSONField(default=list)
    state = models.CharField(max_length=14, choices=STATES, default="registration")

    class Meta:
        ordering = ["-ec_year", "grade"]
        constraints = [models.UniqueConstraint(fields=["grade", "ec_year", "area"], name="uniq_public_exam", nulls_distinct=False)]

    def __str__(self):
        return self.name

    def papers(self, stream_name=""):
        return [s for s in self.subjects if not s.get("stream") or s["stream"] == stream_name]


class Candidate(SchoolOwned):
    """A student who sits a public exam, the result, and after Grade 12 the next step."""

    STATUS = [("registered", "Registered"), ("absent", "Absent"), ("passed", "Passed"), ("failed", "Below the pass mark")]
    PATHS = [("university", "University"), ("remedial", "Remedial programme"), ("tvet", "Technical and vocational (TVET)"),
             ("private", "Private college"), ("abroad", "Study abroad"), ("work", "Work"), ("again", "Sits the exam again")]
    exam = models.ForeignKey(PublicExam, on_delete=models.PROTECT, related_name="candidates")
    student = models.ForeignKey("students.Student", on_delete=models.PROTECT, related_name="public_exams")
    enrollment = models.ForeignKey("students.Enrollment", on_delete=models.PROTECT, related_name="public_exams")
    registration_no = models.CharField(max_length=40, blank=True)
    scores = models.JSONField(default=dict, blank=True)
    total = models.DecimalField(max_digits=7, decimal_places=2, null=True)
    out_of = models.DecimalField(max_digits=7, decimal_places=2, null=True)
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    status = models.CharField(max_length=10, choices=STATUS, default="registered")
    path = models.CharField(max_length=12, choices=PATHS, blank=True)
    institution = models.CharField(max_length=160, blank=True)
    field_of_study = models.CharField(max_length=160, blank=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student__first_name", "student__father_name"]
        constraints = [models.UniqueConstraint(fields=["exam", "student"], name="uniq_candidate")]

    def __str__(self):
        return f"{self.student}, {self.exam}"
