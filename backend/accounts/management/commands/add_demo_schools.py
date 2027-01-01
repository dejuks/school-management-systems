"""Adds example schools of every kind (kindergarten only, 1-6, 1-8, KG-8, rural), an education office and public exams.

Works only beside the demo school. Safe to run twice.
"""
import datetime
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academics import curriculum
from academics.models import Curriculum, GradeLevel, School, Section, TeachingAssignment, Term
from accounts.models import Role, User, UserRole
from accounts.tenancy import in_school
from assessment import engine
from assessment.models import Mark, MarkSheet
from network.models import Area, Candidate, PublicExam
from network.views import record_result
from students.models import Enrollment, Student
from students.services import enroll, link_guardian, next_student_no

# name, code, who owns it, lowest level, highest level, woreda, its parent, latitude, longitude, colours
SCHOOLS = [
    ("Little Stars Kindergarten", "STARS", "private", -1, 0, "Woreda 08", "Bole", 8.5467, 39.2831, "coral"),
    ("Goda Primary School", "GODA", "government", 1, 6, "Lume", "East Shewa", 8.5931, 39.1214, "green"),
    ("Boku Primary and Middle School", "BOKU", "government", 1, 8, "Woreda 05", "Boku", 8.5206, 39.2512, "teal"),
    ("Rift Valley Academy", "RIFT", "private", -1, 8, "Woreda 11", "Dabe", 8.5609, 39.2702, "plum"),
]


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        from .setup_demo import DEMO_PASSWORD

        if not settings.DEBUG or not User.all_schools.filter(username="alemitu").exists() or not Area.objects.filter(name="Boku").exists():
            raise CommandError("This works only beside the demo school, with DEBUG=1, after setup_platform.")
        if School.objects.filter(code="STARS").exists():
            self.stdout.write("The example schools are already here. Nothing was changed.")
            return
        self.password, rnd = DEMO_PASSWORD, random.Random(11)
        first = User.all_schools.get(username="alemitu").school
        if not first.area_id:
            first.area = Area.objects.get(kind="woreda", name="Woreda 02")
            first.latitude, first.longitude = first.latitude or 8.5411, first.longitude or 39.2705
            first.save()
        with in_school(None):
            self.account("cityoffice", "Adama City", "Education Office", Role.OFFICER, None, Area.objects.get(kind="city", name="Adama"))
            self.account("zoneoffice", "East Shewa", "Education Office", Role.OFFICER, None, Area.objects.get(kind="zone", name="East Shewa"))
        ec, _, end = curriculum.school_year_dates()
        exams = {}
        for grade, name, state in ((6, f"Grade 6 exam {ec} E.C.", "results"), (8, f"Grade 8 exam {ec} E.C.", "results"), (12, f"Grade 12 national exam {ec} E.C.", "registration")):
            exams[grade] = PublicExam.objects.create(grade=grade, ec_year=ec, name=name, subjects=exam_subjects(grade), state=state, starts=end - datetime.timedelta(days=28), ends=end - datetime.timedelta(days=25))
        for row in SCHOOLS:
            self.school(row, rnd, exams)
        with in_school(first):
            for e in Enrollment.objects.filter(grade_level__order=12, status="active", year__status="active"):
                Candidate.objects.create(exam=exams[12], student=e.student, enrollment=e, registration_no=f"{ec}{e.pk:06d}")
        self.stdout.write(f"Added four example schools, cityoffice, zoneoffice and the exams. Password of every demo account: {DEMO_PASSWORD}")
        self.stdout.write("School administrators: stars.admin, goda.admin, boku.admin, rift.admin. Teachers: stars.teacher, goda.teacher, boku.teacher, rift.teacher")

    def account(self, username, first, last, role, school, area=None):
        user = User(username=username, first_name=first, last_name=last, school=school, area=area)
        user.set_password(self.password)
        user.save()
        UserRole.objects.create(user=user, role=role)
        return user

    def school(self, row, rnd, exams):
        from .setup_demo import BOYS, FATHERS, GIRLS

        name, code, ownership, low, high, woreda, parent, lat, lng, theme = row
        school = School.objects.create(name=name, code=code, ownership=ownership, from_level=low, to_level=high, theme=theme, latitude=lat, longitude=lng,
                                       area=Area.objects.get(kind="woreda", name=woreda, parent__name=parent))
        with in_school(school):
            year = curriculum.start_school(school)
            prefix = code.lower()
            self.account(f"{prefix}.admin", name.split()[0], "Administrator", Role.ADMIN, school)
            self.account(f"{prefix}.principal", rnd.choice(GIRLS), rnd.choice(FATHERS), Role.PRINCIPAL, school)
            teacher = self.account(f"{prefix}.teacher", rnd.choice(GIRLS), rnd.choice(FATHERS), Role.TEACHER, school)
            phone = 0
            for grade in GradeLevel.objects.all():
                section = Section.objects.create(year=year, grade_level=grade, name="A", capacity=50, homeroom_teacher=teacher)
                TeachingAssignment.objects.bulk_create([TeachingAssignment(section=section, curriculum=c, teacher=teacher) for c in Curriculum.objects.filter(year=year, grade_level=grade)])
                for i in range(6):
                    phone += 1
                    female, father = i % 2 == 0, rnd.choice(FATHERS)
                    student = Student.objects.create(
                        student_no=next_student_no(), first_name=rnd.choice(GIRLS if female else BOYS), father_name=father, grandfather_name=rnd.choice(FATHERS), sex="F" if female else "M",
                        birth_date=datetime.date(year.start_date.year - 6 - grade.order, rnd.randint(1, 12), rnd.randint(1, 28)), address=woreda)
                    link_guardian(student, name=f"{father} {rnd.choice(FATHERS)}", phone=f"09{school.pk:02d}{phone:06d}", relationship="father", primary=True)
                    e = enroll(student, year, grade, section=section)
                    if grade.order in (6, 8):
                        c = Candidate.objects.create(exam=exams[grade.order], student=student, enrollment=e, registration_no=f"{code}{grade.order}{i + 1:03d}")
                        if i < 5:
                            level = rnd.randint(42, 88)
                            record_result(c, c.exam, c.exam.papers(), {p["name"]: min(100, max(0, level + rnd.randint(-10, 10))) for p in c.exam.papers()}, False)
                            c.save()
            term = Term.objects.get(year=year, sequence=1)
            engine.prepare_sheets(term)
            kg = MarkSheet.objects.filter(assignment__section__grade_level__order__lt=1).select_related("assignment__section__grade_level", "term__year")
            for sheet in kg:  # letters, as the teacher would pick them
                letters = engine.letter_choices(engine.scale_for(sheet.assignment.section.grade_level, year))
                item = sheet.assessments.get()
                for e in engine.sheet_enrollments(sheet):
                    Mark.objects.create(assessment=item, enrollment=e, score=rnd.choice(letters[:3])["percent"], updated_by=teacher)
                engine.compute_sheet(sheet)
            for section in Section.objects.filter(grade_level__order__lt=1):
                engine.compute_term(section, term)


def exam_subjects(grade):
    from network.views import curriculum_names, national_subjects

    return national_subjects() if grade == 12 else curriculum_names(grade)
