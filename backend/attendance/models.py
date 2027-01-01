from django.conf import settings
from django.db import models

from accounts.tenancy import SchoolOwned

from students.models import Enrollment


class AttendanceRecord(SchoolOwned):
    STATUS = [
        ("present", "Present"), ("absent", "Absent"), ("late", "Late"), ("excused", "Excused"), ("sick", "Sick"),
        ("activity", "School activity"),
    ]
    ATTENDED = ("present", "late", "activity")

    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=10, choices=STATUS)
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["enrollment", "date"], name="one_attendance_per_day")]
