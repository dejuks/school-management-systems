"""Who may see which student. Every student-related view goes through here."""
from django.db.models import Q

from accounts.api import OFFICE

from .models import Enrollment, Student


def only_teaches(user):
    """A teacher without an office role: sees the assigned classes and nothing else."""
    return user.has_role("teacher") and not user.has_role(*OFFICE)


def taught(user):
    """Enrollments in the classes this teacher has now. A closed year no longer counts."""
    return Enrollment.objects.filter(Q(section__assignments__teacher=user) | Q(section__homeroom_teacher=user), status__in=["active", "completed"]).exclude(year__status="closed")


def visible_students(user):
    if user.has_role(*OFFICE):
        return Student.objects.all()
    rule = Q(pk__in=[])
    if user.has_role("teacher"):
        rule |= Q(pk__in=set(taught(user).values_list("student_id", flat=True)))  # a few classes: a list is faster than nested queries
    if user.has_role("parent"):
        rule |= Q(guardian_links__guardian__user=user, guardian_links__portal_access=True)
    if user.has_role("student"):
        rule |= Q(user=user)
    return Student.objects.filter(pk__in=Student.objects.filter(rule).values("pk"))


def visible_enrollments(user):
    return Enrollment.objects.filter(student__in=visible_students(user))


def sees_unpublished(user):
    """Families only ever see published results (FR-059)."""
    return user.has_role(*OFFICE)


def family_users(student):
    users = [link.guardian.user for link in student.guardian_links.filter(portal_access=True).select_related("guardian__user")]
    return [u for u in [*users, student.user] if u]


def teaches_section(user, section):
    return section.homeroom_teacher_id == user.id or section.assignments.filter(teacher=user).exists()
