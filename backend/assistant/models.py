"""The AI helper: the choice of each school, and a count of its use. What was written is never stored here."""
from django.conf import settings
from django.db import models

from accounts.tenancy import SchoolOwned


class AiSetting(SchoolOwned):
    on = models.BooleanField(default=False)
    monthly_limit = models.PositiveIntegerField(default=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="one_ai_setting_per_school")]


class AiUse(SchoolOwned):
    KINDS = [("message", "Message or notice"), ("comments", "Report card comments"), ("questions", "Exam questions"), ("website", "Website design")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=10, choices=KINDS)
    counts = models.BooleanField(default=True)  # off when the service did no work
    model = models.CharField(max_length=60, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["school", "at"])]
