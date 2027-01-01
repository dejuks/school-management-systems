"""Approval of school documents, in the order that the school or the government asks for."""
from django.conf import settings
from django.db import models

from accounts.tenancy import SchoolOwned

USER = settings.AUTH_USER_MODEL
KINDS = [
    ("class_list", "Student roster"), ("mark_roster", "Grade roster"), ("exam_result", "Exam results"), ("exam_schedule", "Exam timetable"), ("exam_sheet", "Exam sheet"), ("mark_sheet", "Empty mark sheet"),
    ("timetable", "Class timetable"), ("teacher_timetable", "Teacher timetable"), ("report_cards", "Report cards"), ("transcript", "Transcript"), ("certificate", "Certificate"),
]
STEPS = [("registrar", "Registrar"), ("director", "Academic director"), ("principal", "Principal"), ("office", "Education office")]


class ApprovalPath(SchoolOwned):
    """The steps a school chose for one kind of document. Without a row, paths.default_steps counts."""

    kind = models.CharField(max_length=20, choices=KINDS)
    steps = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "kind"], name="school_approval_path")]


class Approval(SchoolOwned):
    """One document sent for approval. The PDF is kept exactly as it was when it was sent."""

    STATES = [("waiting", "Waiting"), ("approved", "Approved"), ("rejected", "Sent back"), ("withdrawn", "Withdrawn")]
    number = models.CharField(max_length=30)
    kind = models.CharField(max_length=20, choices=KINDS)
    title = models.CharField(max_length=200)
    params = models.JSONField(default=dict)
    steps = models.JSONField(default=list)  # frozen when sent
    step = models.PositiveSmallIntegerField(default=0)
    state = models.CharField(max_length=10, choices=STATES, default="waiting", db_index=True)
    pdf = models.BinaryField()
    note = models.CharField(max_length=300, blank=True)
    sent_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="school_approval_number")]

    def __str__(self):
        return f"{self.number} {self.title}"

    @property
    def waits_for(self):
        return self.steps[self.step] if self.state == "waiting" and self.step < len(self.steps) else None


class Signature(SchoolOwned):
    """One decision. The name is kept as text, because a person may change their name or job later."""

    approval = models.ForeignKey(Approval, on_delete=models.CASCADE, related_name="signatures")
    step = models.CharField(max_length=12)
    approved = models.BooleanField()
    name = models.CharField(max_length=200)
    reason = models.CharField(max_length=300, blank=True)
    by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
