"""Loads a small, fictional school so every screen has something to show.

    python manage.py setup_demo          first-time setup with demo students

For real use, run `python manage.py setup_platform` instead, then create the schools on screen.
"""
import datetime
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academics import curriculum
from academics.models import (
    AcademicYear, Campus, Curriculum, GradeLevel, GradingScale, School, Section, Stream, Subject,
    TeachingAssignment, Term, TimetableSlot,
)
from accounts.models import User, UserRole
from assessment import engine
from assessment.models import AssessmentType, Mark, MarkSheet, PromotionRule, TermResult
from attendance.models import AttendanceRecord
from students.models import Application, Student
from students.services import create_family_logins, enroll, link_guardian, next_application_no, next_student_no

DEMO_PASSWORD = "School@2019"
CORE = ["AFO", "AMH", "ENG", "MAT", "PHY", "CHE", "BIO", "GEO", "HIS", "CIT", "ICT"]
NATURAL, SOCIAL = ["AFO", "ENG", "MAT", "PHY", "CHE", "BIO", "ICT"], ["AFO", "ENG", "MAT", "GEO", "HIS", "ECO", "ICT"]
GIRLS = ["Chaltu", "Lensa", "Hana", "Meron", "Bontu", "Sara", "Ayantu", "Tigist", "Kidist", "Ifnan"]
BOYS = ["Abdi", "Dawit", "Gemechu", "Yonas", "Lelisa", "Samuel", "Firaol", "Natnael", "Robel", "Kenna"]
FATHERS = ["Tolosa", "Bekele", "Girma", "Alemu", "Dinka", "Hailu", "Mohammed", "Regassa", "Tesfaye", "Wakjira"]
TEACHERS = [("alemitu", "Alemitu", "Fikadu"), ("bikila", "Bikila", "Negash"), ("selam", "Selamawit", "Desta"), ("daniel", "Daniel", "Worku")]


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--single", action="store_true", help="Only one school, without the city office and the other example schools")

    @transaction.atomic
    def handle(self, *args, single=False, **options):
        if User.objects.exists():
            raise CommandError("This database already has users. Use a new database for the setup.")
        if not settings.DEBUG:
            raise CommandError("Demo accounts have a known password, so they are only allowed with DEBUG=1. Use setup_platform.")
        self.basics()
        self.demo()
        if not single:
            from django.core.management import call_command

            call_command("setup_platform", stdout=self.stdout)
            call_command("add_demo_schools", stdout=self.stdout)
        self.stdout.write(f"Demo school ready. Every demo account uses the password {DEMO_PASSWORD}")
        self.stdout.write("admin, principal, director, registrar, alemitu (teacher), parent, student, accountant, receptionist, librarian")

    def user(self, username, first, last, roles, password=DEMO_PASSWORD, must_change=False):
        user = User(username=username, first_name=first, last_name=last, must_change_password=must_change)
        user.set_password(password)
        user.save()
        UserRole.objects.bulk_create([UserRole(user=user, role=r) for r in roles])
        return user

    def basics(self):
        """One school with its levels, subjects and marking, but no year yet."""
        self.school = School.objects.create(name="Demo Secondary School", code="DSS", ownership="private")
        curriculum.basics(self.school)
        self.campus = Campus.objects.get()
        self.streams = {s.name: s for s in Stream.objects.all()}
        self.subjects = {code: Subject.objects.create(name=curriculum.SUBJECTS[code], code=code) for code in curriculum.BY_STAGE["secondary"]}
        self.scale = GradingScale.objects.get(name="Default scale")

    def demo(self):
        rnd = random.Random(7)
        self.user("admin", "System", "Administrator", ["admin"])
        self.user("principal", "Gutama", "Lemma", ["principal"])
        self.user("director", "Rahel", "Mekonnen", ["director"])
        self.user("registrar", "Obse", "Jaleta", ["registrar"])
        teachers = [self.user(u, f, l, ["teacher"]) for u, f, l in TEACHERS]

        # The current school year, so attendance and terms line up with today's date.
        today = timezone.localdate()
        start_year = today.year if today.month >= 9 else today.year - 1
        year = AcademicYear.objects.create(
            name=f"{start_year - 7} E.C.", start_date=datetime.date(start_year, 9, 14), end_date=datetime.date(start_year + 1, 7, 7),
            status="active", grading_scale=self.scale)
        terms = [
            Term.objects.create(year=year, name="Semester 1", sequence=1, start_date=year.start_date, end_date=datetime.date(start_year + 1, 1, 31), weight=50),
            Term.objects.create(year=year, name="Semester 2", sequence=2, start_date=datetime.date(start_year + 1, 2, 8), end_date=year.end_date, weight=50),
        ]
        for i, (name, kind, out_of, weight) in enumerate([("Test 1", "test", 10, 10), ("Assignment", "assignment", 10, 10), ("Mid exam", "mid", 50, 30), ("Final exam", "final", 100, 50)], 1):
            AssessmentType.objects.create(year=year, name=name, kind=kind, max_mark=out_of, weight=weight, sequence=i)
        PromotionRule.objects.create(year=year)

        sections = []
        for n in (9, 10, 11, 12):
            grade = GradeLevel.objects.get(order=n)
            groups = [(None, CORE, "A"), (None, CORE, "B")] if n < 11 else [(self.streams["Natural Science"], NATURAL, "A"), (self.streams["Social Science"], SOCIAL, "B")]
            made = {}
            for stream, codes, name in groups:
                for code in codes:
                    key = (stream and stream.id, code)
                    if key not in made:
                        made[key] = Curriculum.objects.create(
                            year=year, grade_level=grade, stream=stream, subject=self.subjects[code], weekly_periods=5 if code in ("MAT", "ENG") else 3)
                section = Section.objects.create(year=year, grade_level=grade, campus=self.campus, stream=stream, name=name, capacity=45, room=f"{n}{name}", homeroom_teacher=teachers[len(sections) % 4])
                sections.append(section)
                for i, code in enumerate(codes):
                    TeachingAssignment.objects.create(section=section, curriculum=made[(stream and stream.id, code)], teacher=teachers[(i + len(sections)) % 4])
        self.timetable(year)

        phone = 0
        for section in sections:
            for i in range(10):
                phone += 1
                female = i % 2 == 0
                father, grandfather = rnd.choice(FATHERS), rnd.choice(FATHERS)
                student = Student.objects.create(
                    student_no=next_student_no(), first_name=(GIRLS if female else BOYS)[i], father_name=father, grandfather_name=grandfather,
                    sex="F" if female else "M", birth_date=datetime.date(start_year - 6 - section.grade_level.order, rnd.randint(1, 12), rnd.randint(1, 28)), address="Adama")
                link_guardian(student, name=f"{father} {grandfather}", phone=f"0900{phone:06d}", relationship="father", primary=True)
                enroll(student, year, section.grade_level, section=section)

        # One family to sign in with: a parent with a Grade 9 and a Grade 12 child.
        first = sections[0].enrollments.order_by("id").first().student
        last = sections[-1].enrollments.order_by("id").last().student
        create_family_logins(first)
        for user, name in ((first.user, "student"), (first.guardian_links.first().guardian.user, "parent")):
            user.username, user.must_change_password = name, False
            user.set_password(DEMO_PASSWORD)
            user.save()
        link_guardian(last, name="", phone=first.guardian_links.first().guardian.phone, relationship="uncle_aunt")

        self.attendance(sections, teachers, rnd, today)
        engine.prepare_sheets(terms[0])
        self.marks(sections, terms[0], teachers, rnd)
        from django.core.management import call_command

        call_command("add_demo_office", stdout=self.stdout)
        call_command("add_demo_more", stdout=self.stdout)
        for first_name, father, status in [("Hawi", "Dinka", "submitted"), ("Bereket", "Alemu", "under_review"), ("Milki", "Regassa", "offered")]:
            Application.objects.create(
                application_no=next_application_no(year), year=year, grade_level=GradeLevel.objects.get(order=9), first_name=first_name, father_name=father,
                sex="F" if first_name != "Bereket" else "M", birth_date=datetime.date(start_year - 15, 4, 12), guardian_name=father, guardian_phone=f"+25190009{phone:04d}",
                previous_school="Goda Primary School", previous_average=78, status=status, online=True)
            phone += 1

    def timetable(self, year):
        busy = set()
        for a in TeachingAssignment.objects.filter(section__year=year).select_related("curriculum", "section"):
            left = a.curriculum.weekly_periods
            for period in range(1, 8):
                for day in range(1, 6):
                    if left and ("s", a.section_id, day, period) not in busy and ("t", a.teacher_id, day, period) not in busy:
                        busy |= {("s", a.section_id, day, period), ("t", a.teacher_id, day, period)}
                        TimetableSlot.objects.create(assignment=a, day=day, period=period)
                        left -= 1

    def attendance(self, sections, teachers, rnd, today):
        records, day = [], max(sections[0].year.start_date, today - datetime.timedelta(days=30))
        while day < min(today, sections[0].year.end_date):
            if day.weekday() < 5:
                for section in sections:
                    for e in section.enrollments.all():
                        status = rnd.choices(["present", "absent", "late", "sick"], [92, 4, 3, 1])[0]
                        records.append(AttendanceRecord(enrollment=e, date=day, status=status, recorded_by=section.homeroom_teacher))
            day += datetime.timedelta(days=1)
        AttendanceRecord.objects.bulk_create(records)

    def marks(self, sections, term, teachers, rnd):
        """Grade 9 is still being marked, Grade 10 waits for review, Grades 11 and 12 are published."""
        for section in sections:
            order = section.grade_level.order
            ability = {e.id: rnd.gauss(70, 13) for e in section.enrollments.all()}
            for sheet in MarkSheet.objects.filter(term=term, assignment__section=section):
                assessments = list(sheet.assessments.all())
                marks = []
                for a in assessments[:3] if order == 9 else assessments:
                    for pk, level in ability.items():
                        value = min(100, max(15, rnd.gauss(level, 8)))
                        marks.append(Mark(assessment=a, enrollment_id=pk, score=round(value * float(a.max_mark) / 100 * 2) / 2, updated_by=sheet.assignment.teacher))
                Mark.objects.bulk_create(marks)
                sheet.state = "draft" if order == 9 else "submitted" if order == 10 else "published"
                if order > 9:
                    sheet.submitted_by = sheet.assignment.teacher
                sheet.save()
                engine.compute_sheet(MarkSheet.objects.get(pk=sheet.pk))
            engine.compute_term(section, term)
            if order >= 11:
                TermResult.objects.filter(term=term, enrollment__section=section).update(published=True, conduct="A")
