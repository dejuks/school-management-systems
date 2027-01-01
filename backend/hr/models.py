from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import Subject
from students.models import Student

USER = settings.AUTH_USER_MODEL
NOT_NEGATIVE = [MinValueValidator(Decimal("0"))]


def money(**kwargs):
    return models.DecimalField(max_digits=12, decimal_places=2, validators=NOT_NEGATIVE, **kwargs)


class Named(SchoolOwned):
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="%(app_label)s_%(class)s_name")]
        abstract = True
        ordering = ["name"]

    def __str__(self):
        return self.name


class Department(Named):
    pass


class Designation(Named):
    pass


class LeaveType(Named):
    days_per_year = models.PositiveSmallIntegerField(default=0, help_text="0 means no limit")


class StaffProfile(SchoolOwned):
    CONTRACTS = [("permanent", "Permanent"), ("contract", "Contract"), ("part_time", "Part time")]
    user = models.OneToOneField(USER, on_delete=models.PROTECT, related_name="staff_profile")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, null=True, blank=True)
    designation = models.ForeignKey(Designation, on_delete=models.PROTECT, null=True, blank=True)
    sex = models.CharField(max_length=1, choices=[("F", "Female"), ("M", "Male")], blank=True)
    joined_on = models.DateField(null=True, blank=True)
    contract = models.CharField(max_length=10, choices=CONTRACTS, default="permanent")
    qualification = models.CharField(max_length=160, blank=True)
    address = models.CharField(max_length=200, blank=True)
    emergency_contact = models.CharField(max_length=160, blank=True)
    basic_salary = money(default=0)
    in_pension = models.BooleanField(default=True)

    class Meta:
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self):
        return self.user.display_name


class Teacher(SchoolOwned):
    """The teaching record of a person. It is not the login: a teacher can be here without an account."""

    EDUCATION = [("certificate", "Certificate"), ("diploma", "Diploma"), ("degree", "First degree"), ("masters", "Master's degree"), ("phd", "Doctorate"), ("other", "Other")]
    STATUS = [("active", "Teaching"), ("study", "On study leave"), ("left", "Left the school")]
    user = models.OneToOneField(USER, on_delete=models.PROTECT, related_name="teacher")
    birth_date = models.DateField(null=True, blank=True)
    education = models.CharField(max_length=12, choices=EDUCATION, blank=True)
    field_of_study = models.CharField(max_length=120, blank=True)
    graduated_from = models.CharField(max_length=160, blank=True)
    licence_no = models.CharField(max_length=40, blank=True)
    experience_years = models.PositiveSmallIntegerField(default=0, help_text="Years of teaching before this school", validators=[MaxValueValidator(60)])
    subjects = models.ManyToManyField(Subject, blank=True, help_text="What the teacher is trained to teach")
    max_periods = models.PositiveSmallIntegerField(default=30, help_text="Most periods in a week", validators=[MaxValueValidator(60)])
    status = models.CharField(max_length=8, choices=STATUS, default="active")
    left_on = models.DateField(null=True, blank=True)
    left_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self):
        return self.user.display_name


class SalaryItem(SchoolOwned):
    """A standing allowance or deduction that goes on every payslip."""

    profile = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="salary_items")
    kind = models.CharField(max_length=9, choices=[("allowance", "Allowance"), ("deduction", "Deduction")])
    name = models.CharField(max_length=80)
    amount = money()
    taxable = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class TaxBand(SchoolOwned):
    """Monthly employment income tax. Edit when the law changes."""

    above = money(help_text="Income above this amount")
    rate = models.DecimalField(max_digits=5, decimal_places=2, validators=[*NOT_NEGATIVE, MaxValueValidator(Decimal(100))])

    class Meta:
        ordering = ["above"]

    def __str__(self):
        return f"Above {self.above}: {self.rate}%"


class StaffAttendance(SchoolOwned):
    STATUS = [("present", "Present"), ("late", "Late"), ("absent", "Absent"), ("half_day", "Half day"), ("leave", "On leave")]
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="staff_attendance")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=8, choices=STATUS)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "date"], name="uniq_staff_day")]


class LeaveRequest(SchoolOwned):
    """Leave of a staff member, or of a student (asked by the family)."""

    user = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="leave_requests")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, null=True, blank=True, related_name="leave_requests")
    type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, null=True, blank=True)
    start = models.DateField()
    end = models.DateField()
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, default="pending", choices=[("pending", "Waiting"), ("approved", "Approved"), ("rejected", "Rejected")])
    answer = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=models.Q(user=None) ^ models.Q(student=None), name="leave_has_one_person")]

    @property
    def days(self):
        return (self.end - self.start).days + 1


class Payroll(SchoolOwned):
    month = models.DateField(help_text="First day of the month")
    status = models.CharField(max_length=8, default="draft", choices=[("draft", "Draft"), ("approved", "Approved"), ("paid", "Paid")])
    prepared_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    paid_on = models.DateField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "month"], name="school_payroll_month")]
        ordering = ["-month"]

    def __str__(self):
        return f"{self.month:%B %Y}"


class Payslip(SchoolOwned):
    payroll = models.ForeignKey(Payroll, on_delete=models.CASCADE, related_name="slips")
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="payslips")
    basic = money()
    allowances = money(default=0)
    gross = money(default=0)
    tax = money(default=0)
    pension = money(default=0)
    employer_pension = money(default=0)
    deductions = money(default=0)
    net = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ["user__first_name", "user__last_name"]
        constraints = [models.UniqueConstraint(fields=["payroll", "user"], name="uniq_payslip")]


class PayslipItem(SchoolOwned):
    slip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name="items")
    kind = models.CharField(max_length=9, choices=[("allowance", "Allowance"), ("deduction", "Deduction")])
    name = models.CharField(max_length=80)
    amount = money()
    taxable = models.BooleanField(default=True)
