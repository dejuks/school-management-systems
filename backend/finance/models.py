from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned

from academics.models import AcademicYear, GradeLevel
from students.models import Enrollment, Student

USER = settings.AUTH_USER_MODEL
POSITIVE = [MinValueValidator(Decimal("0.01"))]


def money(**kwargs):
    return models.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class FeeHead(SchoolOwned):
    name = models.CharField(max_length=80)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="school_feehead_name")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class FeePlan(SchoolOwned):
    """One billing round, for example "Semester 1 tuition, Grade 9". Its prices freeze once it is billed."""

    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="fee_plans")
    name = models.CharField(max_length=100)
    grade_level = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    kind = models.CharField(max_length=12, default="other", choices=[("registration", "Registration fee"), ("monthly", "Monthly fee"), ("other", "Other fee")])
    bill_on = models.DateField(null=True, blank=True, help_text="Monthly fees are billed by themselves from this day")
    last_day = models.DateField(null=True, blank=True, help_text="The end of the month. Students who join later do not pay this month")
    optional = models.BooleanField(default=False, help_text="Billed to chosen students only, for example transport")
    due_date = models.DateField()
    fine_type = models.CharField(max_length=8, default="none", choices=[("none", "No fine"), ("fixed", "Fixed amount"), ("percent", "Percent of the unpaid amount")])
    fine_value = money(default=0, validators=[MinValueValidator(Decimal("0"))])

    class Meta:
        ordering = ["-year__start_date", "due_date", "name"]

    def __str__(self):
        return f"{self.name}, {self.year}"


class FeePlanLine(SchoolOwned):
    plan = models.ForeignKey(FeePlan, on_delete=models.CASCADE, related_name="lines")
    head = models.ForeignKey(FeeHead, on_delete=models.PROTECT)
    amount = money(validators=POSITIVE)


class Discount(SchoolOwned):
    """A standing discount for one student in one year. Used on invoices issued after it is approved."""

    KINDS = [("scholarship", "Scholarship"), ("sibling", "Brother or sister"), ("staff", "Staff child"), ("hardship", "Hardship"), ("other", "Other")]
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="discounts")
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    kind = models.CharField(max_length=12, choices=KINDS)
    percent = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("100"))])
    head = models.ForeignKey(FeeHead, on_delete=models.PROTECT, null=True, blank=True)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, default="pending", choices=[("pending", "Waiting"), ("approved", "Approved"), ("rejected", "Rejected")])
    requested_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.student}: {self.percent}% {self.get_kind_display()}"


class Invoice(SchoolOwned):
    """Issued invoices are never edited. Changes are adjustments with a reason and an approval."""

    number = models.CharField(max_length=30)
    plan = models.ForeignKey(FeePlan, on_delete=models.PROTECT, related_name="invoices")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="invoices")
    issued_on = models.DateField()
    due_date = models.DateField()
    cancelled = models.BooleanField(default=False)
    cancel_reason = models.CharField(max_length=300, blank=True)
    gross = money(default=0)
    discount = money(default=0)
    fine = money(default=0)
    adjusted = money(default=0)
    paid = money(default=0)
    balance = money(default=0, db_index=True)

    class Meta:
        ordering = ["due_date", "id"]
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="school_invoice_number"), models.UniqueConstraint(fields=["plan", "enrollment"], name="uniq_plan_student")]

    def __str__(self):
        return self.number


class InvoiceLine(SchoolOwned):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    head = models.ForeignKey(FeeHead, on_delete=models.PROTECT)
    amount = money()
    discount = money(default=0)


class Adjustment(SchoolOwned):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="adjustments")
    kind = models.CharField(max_length=6, choices=[("credit", "Reduce"), ("debit", "Increase")])
    amount = money(validators=POSITIVE)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, default="pending", choices=[("pending", "Waiting"), ("approved", "Approved"), ("rejected", "Rejected")])
    requested_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class Payment(SchoolOwned):
    METHODS = [("cash", "Cash"), ("bank", "Bank deposit or transfer"), ("telebirr", "Telebirr"), ("cbe_birr", "CBE Birr"), ("pos", "Card machine (POS)"), ("cheque", "Cheque")]
    receipt_no = models.CharField(max_length=30)
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="payments")
    amount = money(validators=POSITIVE)
    method = models.CharField(max_length=10, choices=METHODS)
    reference = models.CharField(max_length=80, blank=True)
    paid_on = models.DateField(db_index=True)
    payer = models.CharField(max_length=160, blank=True)
    note = models.CharField(max_length=200, blank=True)
    request_key = models.CharField(max_length=40, help_text="Stops a double click from making two receipts")
    received_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    reversed = models.BooleanField(default=False)
    reversal_reason = models.CharField(max_length=300, blank=True)
    reversed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["school", "receipt_no"], name="school_payment_receipt_no"), models.UniqueConstraint(fields=["school", "request_key"], name="school_payment_request_key"), 
            models.UniqueConstraint(fields=["school", "method", "reference"], condition=models.Q(reversed=False) & ~models.Q(reference=""), name="uniq_payment_reference")
        ]

    def __str__(self):
        return self.receipt_no


class Allocation(SchoolOwned):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="allocations")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="allocations")
    amount = money(validators=POSITIVE)


class Category(SchoolOwned):
    kind = models.CharField(max_length=8, choices=[("income", "Income"), ("expense", "Expense")])
    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["school", "kind", "name"], name="uniq_category")]

    def __str__(self):
        return self.name


class Entry(SchoolOwned):
    """Income other than fees, and expenses. Wrong entries are voided, not deleted."""

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="entries")
    title = models.CharField(max_length=160)
    amount = money(validators=POSITIVE)
    date = models.DateField(db_index=True)
    party = models.CharField(max_length=160, blank=True, help_text="Who paid, or who was paid")
    reference = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=300, blank=True)
    voided = models.BooleanField(default=False, editable=False)
    void_reason = models.CharField(max_length=300, blank=True, editable=False)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", editable=False)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.title}: {self.amount}"
