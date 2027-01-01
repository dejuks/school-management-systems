"""Adds example fees, library, front office, notices and three staff accounts to a demo school.

Use it after an update on a database that already has the demo school. Running it twice changes nothing.
"""
import datetime
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academics.models import AcademicYear, Subject, TeachingAssignment
from accounts.tenancy import UNSET, in_school
from accounts.models import User, UserRole
from campuslife.models import Book, CallLog, Enquiry, Event, Homework, Loan, Notice, PostItem, Visitor
from finance import services
from finance.models import Category, Discount, Entry, FeeHead, FeePlan, FeePlanLine, Payment
from students.models import Student


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        boss = User.objects.filter(username="principal").first()
        with in_school(boss.school if boss else UNSET):
            self.fill()

    def fill(self):
        from .setup_demo import DEMO_PASSWORD

        year = AcademicYear.objects.filter(status="active").first()
        boss = User.objects.filter(username="principal").first()
        if not settings.DEBUG or not year or not boss or not User.objects.filter(username="alemitu").exists():
            raise CommandError("This works only on the demo school, with DEBUG=1.")
        if FeeHead.objects.exists() or Book.objects.exists():
            self.stdout.write("The example fees and library are already here. Nothing was changed.")
            return
        staff = {}
        for username, first, last in [("accountant", "Tirunesh", "Abebe"), ("receptionist", "Helen", "Girma"), ("librarian", "Gadisa", "Tadesse")]:
            user = User.objects.filter(username=username).first()
            if not user:
                user = User(username=username, first_name=first, last_name=last)
                user.set_password(DEMO_PASSWORD)
                user.save()
                UserRole.objects.create(user=user, role=username)
            staff[username] = user
        self.fees(year, staff["accountant"], boss)
        self.others(year, staff, boss)
        self.stdout.write(f"Added accountant, receptionist and librarian. Password: {DEMO_PASSWORD}")

    def fees(self, year, clerk, boss):
        today = timezone.localdate()
        heads = {n: FeeHead.objects.create(name=n) for n in ("Registration", "Tuition", "Examination", "Transport")}
        students = list(Student.objects.filter(enrollments__year=year, enrollments__status="active").order_by("id"))
        Discount.objects.create(student=students[1], year=year, kind="scholarship", percent=50, head=heads["Tuition"], reason="Highest result last year", status="approved", requested_by=clerk, decided_by=boss)
        Discount.objects.create(student=students[2], year=year, kind="sibling", percent=10, reason="Second child in the school", requested_by=clerk)
        past = max(year.start_date, today - datetime.timedelta(days=45))
        first = FeePlan.objects.create(year=year, name="Semester 1 fees", due_date=past, fine_type="fixed", fine_value=100)
        for name, amount in (("Registration", 500), ("Tuition", 4500), ("Examination", 300)):
            FeePlanLine.objects.create(plan=first, head=heads[name], amount=amount)
        transport = FeePlan.objects.create(year=year, name="School bus, Semester 1", optional=True, due_date=past)
        FeePlanLine.objects.create(plan=transport, head=heads["Transport"], amount=1200)
        services.bill(first, services.eligible(first))
        methods = [m for m, _ in Payment.METHODS]
        for i, student in enumerate(students):
            if i % 5 == 4:
                continue  # every fifth family has not paid
            method = methods[i % 4]
            owed = services.total(student.enrollments.get(year=year).invoices, "balance")
            services.pay(
                student=student, amount=owed if i % 5 < 3 else Decimal(2000), method=method, key=f"demo-payment-{i}", user=clerk,
                reference="" if method == "cash" else f"DEMO{i:05d}", paid_on=max(year.start_date, today - datetime.timedelta(days=(i * 7) % 100)),
            )
        for kind, names in {"income": ["Hall rent", "Donation"], "expense": ["Electricity", "Water", "Stationery", "Repairs"]}.items():
            for n in names:
                Category.objects.create(kind=kind, name=n)
        for back in range(4):
            day = max(year.start_date, today - datetime.timedelta(days=30 * back))
            for name, title, amount in [("Electricity", "Electricity bill", 8200 + 350 * back), ("Stationery", "Paper and chalk", 5400), ("Repairs", "Desk repair", 2600 * (back % 2)), ("Hall rent", "Weekend hall rent", 6000)]:
                if amount:
                    Entry.objects.create(category=Category.objects.get(name=name), title=title, amount=amount, date=day, recorded_by=clerk)

    def others(self, year, staff, boss):
        today = timezone.localdate()
        days = lambda n: today + datetime.timedelta(days=n)
        maths, english = Subject.objects.filter(code="MAT").first(), Subject.objects.filter(code="ENG").first()
        books = [Book.objects.create(title=t, author=a, subject=s, shelf=shelf, copies=c, language=lang) for t, a, s, shelf, c, lang in [
            ("Mathematics Grade 9, student textbook", "", maths, "A1", 40, "English"), ("English Grade 10, student textbook", "", english, "A2", 35, "English"),
            ("Afaan Oromoo Grade 9, student textbook", "", None, "A3", 30, "Afaan Oromoo"), ("English dictionary", "", english, "R1", 5, "English"), ("World atlas", "", None, "R2", 3, "English")]]
        students = list(Student.objects.filter(enrollments__year=year).order_by("id")[:4])
        for i, s in enumerate(students):
            Loan.objects.create(book=books[i], student=s, issued_on=days(-20), due_on=days(-6 if i == 0 else 6), issued_by=staff["librarian"])
        Enquiry.objects.create(name="Mulu Tesfa", phone="+251900090001", child="Nahom", source="visit", date=days(-3), follow_up=today, note="Asked about Grade 9 places")
        Visitor.objects.create(name="Kebede Worku", purpose="Meeting about a child", host="Homeroom teacher", badge="V-01")
        CallLog.objects.create(direction="incoming", name="Aster Lema", phone="+251900090002", date=today, subject="Asked for the exam dates")
        PostItem.objects.create(direction="received", title="Exam guideline letter", party="Education office", date=days(-2))
        Notice.objects.create(title="Parent meeting", text="All parents are invited to the school hall on Saturday at 9:00 in the morning.", audience="all", show_from=days(-1), created_by=boss)
        Notice.objects.create(title="Mark entry deadline", text="Please enter and submit Semester 1 marks before the end of the month.", audience="staff", show_from=days(-1), created_by=boss)
        Event.objects.create(title="Parent meeting", kind="meeting", start=days(8), end=days(8))
        Event.objects.create(title="Final exams", kind="exam", start=days(20), end=days(26))
        for a in TeachingAssignment.objects.filter(section__year=year, teacher__isnull=False, section__grade_level__order=9)[:4]:
            Homework.objects.create(assignment=a, title="Exercise, end of unit 3", text="Answer questions 1 to 10 in your exercise book.", given_on=days(-1), due_on=days(3), created_by=a.teacher)
