from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import PERCENT, AcademicYear, Curriculum, GradeLevel, Section, Subject, TeachingAssignment, Term
from students.models import Enrollment

USER = settings.AUTH_USER_MODEL


def score(**kwargs):
    return models.DecimalField(max_digits=6, decimal_places=2, **kwargs)


class AssessmentType(SchoolOwned):
    """One line of the assessment plan, for example "Mid exam, out of 20, weight 20%".

    A plan for one subject wins over a plan for the grade, which wins over the school-wide plan.
    """

    KINDS = [("test", "Test"), ("quiz", "Quiz"), ("assignment", "Assignment"), ("project", "Project"),
             ("practical", "Practical"), ("participation", "Class work"), ("mid", "Mid exam"), ("final", "Final exam")]
    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="assessment_types")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.CASCADE, null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=14, choices=KINDS, default="test")
    max_mark = score(validators=[MinValueValidator(Decimal("1"))])
    weight = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT)
    sequence = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["sequence", "id"]

    def __str__(self):
        return self.name


class MarkSheet(SchoolOwned):
    """All marks of one subject in one section for one term."""

    STATES = [("draft", "Draft"), ("submitted", "Submitted"), ("reviewed", "Reviewed"), ("approved", "Approved"),
              ("published", "Published")]
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="sheets")
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.PROTECT, related_name="sheets")
    state = models.CharField(max_length=10, choices=STATES, default="draft")
    return_reason = models.TextField(blank=True)
    submitted_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    reviewed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    approved_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["assignment__section__grade_level__order", "assignment__section__name", "assignment__curriculum__subject__name"]
        constraints = [models.UniqueConstraint(fields=["term", "assignment"], name="uniq_sheet")]

    def __str__(self):
        return f"{self.assignment}, {self.term.name}"


class Assessment(SchoolOwned):
    sheet = models.ForeignKey(MarkSheet, on_delete=models.CASCADE, related_name="assessments")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=14, choices=AssessmentType.KINDS)
    max_mark = score()
    weight = models.DecimalField(max_digits=5, decimal_places=2)
    sequence = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["sequence", "id"]


class Mark(SchoolOwned):
    """No row means "not entered yet". Absent and exempt are never turned into zero silently."""

    STATUS = [("scored", "Scored"), ("absent", "Absent"), ("exempt", "Exempt")]
    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT, related_name="marks")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="marks")
    status = models.CharField(max_length=8, choices=STATUS, default="scored")
    score = score(null=True)
    updated_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assessment", "enrollment"], name="uniq_mark")]


class SubjectResult(SchoolOwned):
    """Calculated from marks by engine.compute_sheet."""

    STATUS = [("complete", "Complete"), ("incomplete", "Incomplete"), ("exempt", "Exempt")]
    sheet = models.ForeignKey(MarkSheet, on_delete=models.CASCADE, related_name="results")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="subject_results")
    status = models.CharField(max_length=10, choices=STATUS)
    earned = score(default=0)
    total = score(null=True)
    letter = models.CharField(max_length=10, blank=True)
    point = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    remark = models.CharField(max_length=60, blank=True)
    passed = models.BooleanField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sheet", "enrollment"], name="uniq_subject_result")]


class TermResult(SchoolOwned):
    CONDUCT = [("A", "Excellent"), ("B", "Very good"), ("C", "Good"), ("D", "Needs improvement")]
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="results")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="term_results")
    total = score(null=True)
    average = score(null=True)
    subjects = models.PositiveSmallIntegerField(default=0)
    failed = models.PositiveSmallIntegerField(default=0)
    incomplete = models.PositiveSmallIntegerField(default=0)
    rank = models.PositiveSmallIntegerField(null=True)
    ranked_of = models.PositiveSmallIntegerField(null=True)
    conduct = models.CharField(max_length=1, choices=CONDUCT, blank=True)
    comment = models.CharField(max_length=300, blank=True)
    published = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["term", "enrollment"], name="uniq_term_result")]


class MarkCorrection(SchoolOwned):
    """The only way to change a mark after publication (BR-006)."""

    STATUS = [("pending", "Waiting"), ("approved", "Approved"), ("rejected", "Rejected")]
    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT, related_name="corrections")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="corrections")
    old_status = models.CharField(max_length=8, blank=True)
    old_score = score(null=True)
    new_status = models.CharField(max_length=8, choices=Mark.STATUS)
    new_score = score(null=True)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    requested_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    decision_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.enrollment.student}: {self.assessment.name}"


class ExamSlot(SchoolOwned):
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="exams")
    assignment = models.ForeignKey(TeachingAssignment, on_delete=models.CASCADE, related_name="exams")
    name = models.CharField(max_length=60, default="Final exam")
    date = models.DateField()
    start = models.TimeField()
    end = models.TimeField()
    room = models.CharField(max_length=40, blank=True)
    invigilator = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["date", "start"]

    def __str__(self):
        return f"{self.name}: {self.assignment}"


class PromotionRule(SchoolOwned):
    """School policy for one year. A rule for a grade wins over the rule with no grade."""

    year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="promotion_rules")
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.CASCADE, null=True, blank=True)
    automatic = models.BooleanField(default=False, help_text="Promote everyone, for example in lower grades")
    min_average = models.DecimalField(max_digits=5, decimal_places=2, default=50, validators=PERCENT)
    max_failed = models.PositiveSmallIntegerField(default=2)
    allow_conditional = models.BooleanField(default=True)
    conditional_min_average = models.DecimalField(max_digits=5, decimal_places=2, default=45, validators=PERCENT)
    conditional_max_failed = models.PositiveSmallIntegerField(default=3)
    min_attendance = models.DecimalField(max_digits=5, decimal_places=2, default=75, validators=PERCENT)
    must_pass = models.ManyToManyField(Subject, blank=True)
    needs_exam = models.BooleanField(default=False, help_text="The student must also pass the public exam of Grade 6, 8 or 12")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["year", "grade_level"], name="uniq_rule", nulls_distinct=False)]

    def __str__(self):
        return f"Promotion rule for {self.grade_level or 'all grades'}, {self.year}"


class AnnualSubjectResult(SchoolOwned):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="annual_subjects")
    curriculum = models.ForeignKey(Curriculum, on_delete=models.PROTECT)
    total = score(null=True)
    letter = models.CharField(max_length=10, blank=True)
    point = models.DecimalField(max_digits=4, decimal_places=2, null=True)
    passed = models.BooleanField(null=True)

    class Meta:
        ordering = ["curriculum__subject__name"]
        constraints = [models.UniqueConstraint(fields=["enrollment", "curriculum"], name="uniq_annual_subject")]


class AnnualResult(SchoolOwned):
    DECISIONS = [("promoted", "Promoted"), ("conditional", "Promoted on condition"), ("repeat", "Repeat the grade"),
                 ("graduated", "Graduated"), ("incomplete", "Incomplete")]
    STATES = [("calculated", "Calculated"), ("approved", "Approved"), ("applied", "Moved to next year")]
    enrollment = models.OneToOneField(Enrollment, on_delete=models.PROTECT, related_name="annual_result")
    total = score(null=True)
    average = score(null=True)
    rank = models.PositiveSmallIntegerField(null=True)
    ranked_of = models.PositiveSmallIntegerField(null=True)
    failed = models.PositiveSmallIntegerField(default=0)
    attendance = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    suggested = models.CharField(max_length=12, choices=DECISIONS)
    explanation = models.CharField(max_length=400, blank=True)
    decision = models.CharField(max_length=12, choices=DECISIONS)
    reason = models.TextField(blank=True, help_text="Required when the decision differs from the rule")
    state = models.CharField(max_length=10, choices=STATES, default="calculated")
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    decided_at = models.DateTimeField(null=True)

    def __str__(self):
        return f"{self.enrollment}: {self.get_decision_display()}"
