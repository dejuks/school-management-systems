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

    STATUS = [("queued", "Waiting"), ("sending", "Sending"), ("phone", "With the phone"), ("sent", "Sent"), ("failed", "Failed")]
    batch = models.CharField(max_length=32, db_index=True)
    channel = models.CharField(max_length=5, choices=[("email", "Email"), ("sms", "SMS")])
    name = models.CharField(max_length=160)
    to = models.CharField(max_length=254)
    subject = models.CharField(max_length=160, blank=True)
    text = models.TextField()
    status = models.CharField(max_length=8, choices=STATUS, default="queued", db_index=True)
    error = models.CharField(max_length=300, blank=True)
    sent_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")  # empty: sent by a rule
    event = models.CharField(max_length=12, blank=True)
    remote_id = models.CharField(max_length=64, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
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


class Website(SchoolOwned):
    """The design of a school's public website. Visitors see `live`; the school works on `draft`. See connect/website.py."""

    on = models.BooleanField(default=False)
    allowed = models.BooleanField(default=True)  # the platform can close a website
    draft = models.JSONField(default=dict)
    live = models.JSONField(default=dict)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="one_website_per_school")]


class WebPost(SchoolOwned):
    kind = models.CharField(max_length=7, choices=[("news", "News"), ("event", "Event"), ("gallery", "Gallery picture"), ("banner", "Banner picture"), ("design", "Picture of the design")])
    title = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    date = models.DateField()
    image = models.FileField(upload_to=upload_path, blank=True)
    published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.title


class MessageRule(SchoolOwned):
    """What a school sends to parents for one kind of event. Without a row the defaults of connect.tell.EVENTS count."""

    event = models.CharField(max_length=12)
    app = models.BooleanField(default=True)
    sms = models.BooleanField(default=False)
    email = models.BooleanField(default=False)
    days = models.PositiveSmallIntegerField(null=True, blank=True)
    everyone = models.BooleanField(default=False)
    text = models.CharField(max_length=480, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "event"], name="school_message_rule")]


class SmsSender(SchoolOwned):
    """How this school sends SMS. One row per school."""

    WAYS = [("off", "No SMS"), ("phone", "Our phone, on the school's network"), ("cloud", "Our phone, over the internet"), ("provider", "SMS company")]
    way = models.CharField(max_length=8, choices=WAYS, default="off")
    address = models.CharField(max_length=60, blank=True)
    username = models.CharField(max_length=80, blank=True)
    password = models.CharField(max_length=120, blank=True)
    sim = models.PositiveSmallIntegerField(null=True, blank=True)
    pause = models.PositiveSmallIntegerField(default=6)
    daily_limit = models.PositiveIntegerField(default=300)
    from_hour = models.PositiveSmallIntegerField(default=7)
    to_hour = models.PositiveSmallIntegerField(default=20)
    both_parents = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True)  # the messenger program is alive
    error = models.CharField(max_length=300, blank=True)
    retry_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school"], name="one_sender_per_school")]


class Told(SchoolOwned):
    """Remembers that a reminder went out, so that it never goes out twice."""

    key = models.CharField(max_length=120)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "key"], name="school_told_once")]
