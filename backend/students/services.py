"""Enrollment steps shared by the API, the CSV import and the demo data."""
from django.db.models import Count, Q

from accounts.api import fail, temp_password
from accounts.models import Sequence, User, UserRole
from academics.models import School, Section

from .models import Application, Enrollment, Guardian, Student, StudentEvent, StudentGuardian, normalize_phone


def next_student_no():
    school = School.get()
    return f"{school.code}-{Sequence.next('student'):05d}"


def next_application_no(year):
    return f"APP-{year.start_date.year}-{Sequence.next(f'application-{year.id}'):04d}"


def log_event(student, kind, text, user=None):
    StudentEvent.objects.create(student=student, kind=kind, text=text[:300], by=user if user and user.pk else None)


def possible_duplicates(first_name, father_name, birth_date, phone="", exclude_application=None):
    """Same name with the same birth date, or same first name under the same guardian phone."""
    phone = normalize_phone(phone)
    rule = Q(first_name__iexact=first_name, father_name__iexact=father_name, birth_date=birth_date)
    students = Student.objects.filter(
        rule | (Q(first_name__iexact=first_name, guardian_links__guardian__phone=phone) if phone else Q(pk__in=[]))
    ).distinct()
    applications = Application.objects.filter(
        rule | (Q(first_name__iexact=first_name, guardian_phone=phone) if phone else Q(pk__in=[]))
    ).exclude(status__in=["rejected", "withdrawn", "enrolled"])
    if exclude_application:
        applications = applications.exclude(pk=exclude_application)
    return [
        {"type": "student", "id": s.id, "number": s.student_no, "name": s.full_name} for s in students[:5]
    ] + [{"type": "application", "id": a.id, "number": a.application_no, "name": a.full_name} for a in applications[:5]]


def link_guardian(student, *, name, phone, relationship, email="", primary=False, portal_access=True):
    phone = normalize_phone(phone)
    if not phone:
        fail("Enter the guardian's phone number.")
    guardian, created = Guardian.objects.get_or_create(phone=phone, defaults={"full_name": name, "email": email})
    if primary:
        student.guardian_links.update(is_primary=False)
    link, _ = StudentGuardian.objects.get_or_create(
        student=student, guardian=guardian,
        defaults={"relationship": relationship, "is_primary": primary, "portal_access": portal_access},
    )
    return link


def create_login(person, username, role, first_name, last_name="", phone=""):
    """Portal account with a one-time password. Returns None when one already exists."""
    if person.user_id:
        return None
    if User.all_schools.filter(username__iexact=username).exists():
        # A parent with children in two schools has one account in each.
        username = f"{username}.{School.get().code.lower()}"
        if User.all_schools.filter(username__iexact=username).exists():
            fail(f"The username {username} is already used by another account.")
    password = temp_password()
    user = User(username=username, first_name=first_name[:150], last_name=last_name[:150], phone=phone, must_change_password=True)
    user.set_password(password)
    user.save()
    UserRole.objects.create(user=user, role=role)
    person.user = user
    person.save(update_fields=["user"])
    return {"role": role, "name": user.display_name, "username": username, "password": password}


def create_family_logins(student):
    made = [create_login(student, student.student_no, "student", student.first_name, student.father_name)]
    for link in student.guardian_links.filter(portal_access=True).select_related("guardian"):
        g = link.guardian
        made.append(create_login(g, g.phone, "parent", g.full_name, phone=g.phone))
    return [m for m in made if m]


def free_places(section):
    return section.capacity - section.enrollments.filter(status__in=["active", "completed"]).count()


def find_section(year, grade_level, stream=None, prefer_name=None):
    """The preferred section if it has room, otherwise the emptiest one with room."""
    sections = Section.objects.filter(year=year, grade_level=grade_level)
    if grade_level.uses_streams:
        if not stream:
            return None
        sections = sections.filter(stream=stream)
    sections = sections.annotate(n=Count("enrollments", filter=Q(enrollments__status__in=["active", "completed"])))
    open_sections = [s for s in sections if s.n < s.capacity]
    for section in open_sections:
        if section.name == prefer_name:
            return section
    return min(open_sections, key=lambda s: s.n, default=None)


def check_section(section, year, grade_level, moving=None):
    if section.year_id != year.id or section.grade_level_id != grade_level.id:
        fail(f"{section} is not a section of {grade_level} in {year}.")
    if (not moving or moving.section_id != section.id) and free_places(section) <= 0:
        fail(f"{section} is full ({section.capacity} students). Choose another section or raise its capacity.")


def enroll(student, year, grade_level, *, section=None, stream=None, entry="new", enrolled_on=None, user=None):
    if year.status == "closed":
        fail(f"{year} is closed.")
    if Enrollment.objects.filter(student=student, year=year).exists():
        fail(f"{student} is already enrolled in {year}.")
    if section:
        check_section(section, year, grade_level)
        stream = section.stream or stream
    enrolled_on = enrolled_on or year.start_date
    if not (year.start_date <= enrolled_on <= year.end_date):
        fail(f"The enrollment date must be inside {year}.")
    enrollment = Enrollment.objects.create(
        student=student, year=year, grade_level=grade_level, section=section, stream=stream, entry=entry,
        enrolled_on=enrolled_on,
    )
    log_event(student, "enrolled", f"{enrollment.get_entry_display()}: {section or grade_level}, {year}", user)
    return enrollment
