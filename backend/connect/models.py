"""Chat, to-do list, email and SMS, and the public website."""
from django.conf import settings
from django.db import models

from accounts.tenancy import SchoolOwned

from campuslife.models import upload_path

USER = settings.AUTH_USER_MODEL


class ChatMessage(SchoolOwned):
    sender = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="sent_messages")
    recipient = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="received_messages")
    text = models.TextField(max_length=2000)
    at = models.DateTimeField(auto_now_add=True)
    read = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["recipient", "read"])]


class Task(SchoolOwned):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="tasks", editable=False)
    title = models.CharField(max_length=200)
    due = models.DateField(null=True, blank=True)
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["done", "due", "id"]

    def __str__(self):
        return self.title


class OutMessage(SchoolOwned):
    """One email or SMS to one person. Also the log."""

    STATUS = [("queued", "Waiting"), ("sent", "Sent"), ("failed", "Failed")]
    batch = models.CharField(max_length=32, db_index=True)
    channel = models.CharField(max_length=5, choices=[("email", "Email"), ("sms", "SMS")])
    name = models.CharField(max_length=160)
    to = models.CharField(max_length=254)
    subject = models.CharField(max_length=160, blank=True)
    text = models.TextField()
    status = models.CharField(max_length=6, choices=STATUS, default="queued", db_index=True)
    error = models.CharField(max_length=300, blank=True)
    sent_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class WebPage(SchoolOwned):
    title = models.CharField(max_length=120)
    slug = models.SlugField()
    text = models.TextField()
    order = models.PositiveSmallIntegerField(default=1)
    in_menu = models.BooleanField(default=True)
    published = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "slug"], name="school_webpage_slug")]
        ordering = ["order", "title"]

    def __str__(self):
        return self.title


class WebPost(SchoolOwned):
    kind = models.CharField(max_length=7, choices=[("news", "News"), ("event", "Event"), ("gallery", "Gallery picture"), ("banner", "Banner picture")])
    title = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    date = models.DateField()
    image = models.FileField(upload_to=upload_path, blank=True)
    published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.title
