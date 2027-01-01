"""Adds example staff salaries, buses, hostel, stock, online exam, lessons and website to a demo school. Safe to run twice."""
import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academics.models import AcademicYear, TeachingAssignment
from accounts.tenancy import UNSET, in_school
from accounts.models import User
from connect.models import Task, WebPage, WebPost, Website
from hr.models import Department, Designation, LeaveRequest, LeaveType, SalaryItem, StaffProfile
from learning.models import Course, CourseLesson, LiveClass, OnlineExam, Question, Topic
from operations.models import Complaint, Hostel, Incident, IncidentType, Item, ItemCategory, Rider, Room, Route, Stay, StockIn, StockOut, Stop, Store, Supplier, Vehicle
from students.models import House, Student, StudentCategory


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        boss = User.objects.filter(username="principal").first()
        with in_school(boss.school if boss else UNSET):
            self.fill()

    def fill(self):
        year, boss, teacher = AcademicYear.objects.filter(status="active").first(), User.objects.filter(username="principal").first(), User.objects.filter(username="alemitu").first()
        if not settings.DEBUG or not year or not boss or not teacher:
            raise CommandError("This works only on the demo school, with DEBUG=1.")
        if Vehicle.objects.exists() or Department.objects.exists():
            self.stdout.write("The example data of the new modules is already here. Nothing was changed.")
            return
        now, today = timezone.now(), timezone.localdate()
        days = lambda n: today + datetime.timedelta(days=n)
        students = list(Student.objects.filter(enrollments__year=year, enrollments__status="active").order_by("id"))
        for name in ("Day student", "Boarding student"):
            StudentCategory.objects.create(name=name)
        for name in ("Abbay", "Awash"):
            House.objects.create(name=name)

        office, teaching = Department.objects.create(name="Administration"), Department.objects.create(name="Teaching staff")
        jobs = {n: Designation.objects.create(name=n) for n in ("Principal", "Academic director", "Registrar", "Teacher", "Accountant", "Receptionist", "Librarian")}
        pay = {"principal": ("Principal", 21000), "director": ("Academic director", 17500), "registrar": ("Registrar", 10500), "accountant": ("Accountant", 11000), "receptionist": ("Receptionist", 6500), "librarian": ("Librarian", 7000),
               "alemitu": ("Teacher", 12000), "bikila": ("Teacher", 11500), "selam": ("Teacher", 12500), "daniel": ("Teacher", 9800)}
        for n, (username, (job, salary)) in enumerate(pay.items(), 1):
            user = User.objects.filter(username=username).first()
            if user:
                profile, _ = StaffProfile.objects.get_or_create(user=user)
                profile.department, profile.designation, profile.basic_salary, profile.joined_on = teaching if job == "Teacher" else office, jobs[job], salary, year.start_date
                profile.save()
                User.objects.filter(pk=user.pk, staff_no="").update(staff_no=f"ST-{n:03d}")
                if username in ("principal", "director"):
                    SalaryItem.objects.create(profile=profile, kind="allowance", name="Position allowance", amount=2000)
        annual = LeaveType.objects.create(name="Annual leave", days_per_year=16)
        LeaveType.objects.create(name="Sick leave")
        LeaveRequest.objects.create(user=teacher, type=annual, start=days(10), end=days(11), reason="Family visit", requested_by=teacher)

        bus = Vehicle.objects.create(plate="OR 3-12345", model="Toyota Coaster", seats=28, driver="Tola Bayisa", driver_phone="0900100100", inspection_until=days(120))
        route = Route.objects.create(name="Adama, Bole road", vehicle=bus, fare=400)
        stops = [Stop.objects.create(route=route, name=n, pickup=datetime.time(7, m), drop=datetime.time(16, m + 10)) for n, m in (("Posta Bet", 5), ("Franko", 20), ("Kebele 04", 35))]
        for i, s in enumerate(students[:6]):
            Rider.objects.create(student=s, stop=stops[i % 3])
        girls, boys = Hostel.objects.create(name="Girls' hostel", kind="girls"), Hostel.objects.create(name="Boys' hostel", kind="boys")
        rooms = {"F": Room.objects.create(hostel=girls, number="101", type="Shared", beds=4, cost=900), "M": Room.objects.create(hostel=boys, number="201", type="Shared", beds=4, cost=900)}
        for s in students[20:24]:
            Stay.objects.create(student=s, room=rooms[s.sex], start=max(year.start_date, days(-60)))

        store, supplier = Store.objects.create(name="Main store"), Supplier.objects.create(name="Adama Stationery")
        kind = ItemCategory.objects.create(name="Stationery")
        for name, unit, quantity, price, low in (("Chalk", "box", 40, 120, 10), ("Printing paper", "ream", 25, 650, 5), ("Exercise book", "piece", 300, 35, 50)):
            item = Item.objects.create(name=name, category=kind, unit=unit, low_level=low)
            StockIn.objects.create(item=item, store=store, supplier=supplier, quantity=quantity, price=price, date=days(-20))
        StockOut.objects.create(item=Item.objects.get(name="Chalk"), store=store, staff=teacher, quantity=3, date=days(-2))

        good, late = IncidentType.objects.create(name="Helped a classmate", points=5), IncidentType.objects.create(name="Came without homework", points=-3)
        IncidentType.objects.create(name="Fighting", points=-20)
        Incident.objects.create(student=students[0], type=good, date=days(-3), recorded_by=teacher)
        Incident.objects.create(student=students[1], type=late, date=days(-2), recorded_by=teacher)
        Complaint.objects.create(name="Almaz Bekele", about="Noise near the gate", date=days(-4), assigned_to="Front office")

        mine = TeachingAssignment.objects.filter(section=students[0].enrollments.get(year=year).section, curriculum__subject__code="MAT").first() or TeachingAssignment.objects.filter(teacher=teacher).first()
        subject, grade = mine.curriculum.subject, mine.section.grade_level
        questions = [Question.objects.create(subject=subject, grade_level=grade, text=t, options=o, correct=c, marks=m, created_by=mine.teacher) for t, o, c, m in [
            ("What is 15% of 200?", ["15", "20", "30", "45"], [2], 2), ("Which numbers are prime?", ["2", "9", "11", "15"], [0, 2], 3),
            ("A triangle has three sides.", ["True", "False"], [0], 1), ("Solve: 3x = 21", ["x = 6", "x = 7", "x = 8"], [1], 2)]]
        exam = OnlineExam.objects.create(assignment=mine, title="Practice quiz", instructions="Choose the right answers. Some questions have more than one.", opens=now - datetime.timedelta(days=1), closes=now + datetime.timedelta(days=14), minutes=15, published=True)
        exam.questions.set(questions)
        for i, (lesson, title) in enumerate((("Number systems", "Prime numbers"), ("Number systems", "Percentages"), ("Equations", "Linear equations"))):
            Topic.objects.create(assignment=mine, lesson=lesson, title=title, planned_on=days(-14 + 10 * i), taught_on=days(-13) if i == 0 else None)
        LiveClass.objects.create(title="Revision class", assignment=mine, starts=now + datetime.timedelta(days=2), minutes=40, link="https://meet.google.com/", created_by=mine.teacher)
        course = Course.objects.create(title="Algebra basics", description="Short lessons to repeat at home.", grade_level=grade, subject=subject, published=True, created_by=mine.teacher)
        CourseLesson.objects.create(course=course, order=1, title="What is a variable?", text="A variable is a letter that stands for a number we do not know yet.\n\nIn x + 3 = 5, the letter x stands for 2.")
        CourseLesson.objects.create(course=course, order=2, title="Solving an equation", text="Do the same thing on both sides until the letter is alone.\n\n3x = 21\nx = 21 / 3\nx = 7")

        Task.objects.create(user=boss, title="Check the exam timetable", due=days(3))
        Website.objects.create(on=True)
        WebPage.objects.create(title="About us", slug="about", order=1, text="Write here who you are: when the school started, its values and its results.")
        WebPage.objects.create(title="Contact", slug="contact", order=2, text="Write here your address, phone number and office hours.")
        WebPost.objects.create(kind="news", title="Semester 1 exams are coming", text="The exam timetable is on the notice board and in the student accounts.", date=today)
        self.stdout.write("Added examples for staff, transport, hostel, inventory, online exams, lessons and the website.")
