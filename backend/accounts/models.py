from django.contrib.auth.models import AbstractUser
from django.db import models

from .tenancy import SchoolOwned, ScopedManager, ScopedUserManager, current_school_id


class Role(models.TextChoices):
    PLATFORM = "platform", "Platform administrator"
    OFFICER = "officer", "Education office"
    ADMIN = "admin", "System administrator"
    PRINCIPAL = "principal", "Principal"
    DIRECTOR = "director", "Academic director"
    REGISTRAR = "registrar", "Registrar"
    TEACHER = "teacher", "Teacher"
    ACCOUNTANT = "accountant", "Accountant"
    RECEPTIONIST = "receptionist", "Receptionist"
    LIBRARIAN = "librarian", "Librarian"
    PARENT = "parent", "Parent / guardian"
    STUDENT = "student", "Student"
    AUDITOR = "auditor", "Auditor (read only)"


class User(AbstractUser):
    school = models.ForeignKey("academics.School", on_delete=models.PROTECT, null=True, blank=True, default=current_school_id, related_name="users", help_text="Empty for the platform and education offices")
    area = models.ForeignKey("network.Area", on_delete=models.PROTECT, null=True, blank=True, related_name="officers", help_text="Only for an education office: what it may see")
    theme = models.CharField(max_length=10, blank=True, help_text="Empty: the school's colours")
    phone = models.CharField(max_length=20, blank=True)
    staff_no = models.CharField(max_length=30, blank=True)
    language = models.CharField(max_length=5, default="en")
    must_change_password = models.BooleanField(default=False)
    failed_logins = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    objects = ScopedUserManager()
    all_schools = models.Manager()

    @property
    def role_set(self):
        if not hasattr(self, "_role_set"):
            self._role_set = {r.role for r in self.role_links.all()}
        return self._role_set

    def has_role(self, *roles):
        return bool(self.role_set & set(roles))

    @property
    def display_name(self):
        return self.get_full_name() or self.username


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="role_links")
    role = models.CharField(max_length=20, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "role"], name="uniq_user_role")]


class LoginEvent(models.Model):
    username = models.CharField(max_length=150)
    success = models.BooleanField()
    ip = models.GenericIPAddressField(null=True)
    device = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    """Append-only. Nothing in the application updates or deletes these rows."""

    school = models.ForeignKey("academics.School", on_delete=models.PROTECT, null=True, default=current_school_id, editable=False, related_name="+")
    objects = ScopedManager()
    all_schools = models.Manager()

    actor = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=60, db_index=True)
    entity = models.CharField(max_length=60, db_index=True)
    entity_id = models.CharField(max_length=40, blank=True)
    summary = models.CharField(max_length=300, blank=True)
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    reason = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-id"]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    read = models.BooleanField(default=False)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class Sequence(SchoolOwned):
    """Gap-free counters for student and application numbers."""

    key = models.CharField(max_length=60)
    last = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "key"], name="school_sequence_key")]

    @classmethod
    def next(cls, key):
        cls.objects.get_or_create(key=key)
        row = cls.objects.select_for_update().get(key=key)
        row.last += 1
        row.save(update_fields=["last"])
        return row.last
