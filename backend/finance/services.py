"""Billing and payment rules. Balances change only through these functions."""
import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from accounts.api import fail
from accounts.models import Sequence
from config.ethiopian import months_between
from students.models import Enrollment, Student

from .models import Allocation, Discount, FeePlan, FeePlanLine, Invoice, InvoiceLine, Payment

ZERO = Decimal("0.00")


def cents(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def total(queryset, field="amount"):
    return queryset.aggregate(s=Sum(field))["s"] or ZERO


def refresh(invoice):
    """Work the balance out again from the lines, adjustments and payments behind it."""
    approved = invoice.adjustments.filter(status="approved")
    invoice.gross, invoice.discount = total(invoice.lines), total(invoice.lines, "discount")
    invoice.adjusted = total(approved.filter(kind="debit")) - total(approved.filter(kind="credit"))
    invoice.paid = total(invoice.allocations.filter(payment__reversed=False))
    owed = invoice.gross - invoice.discount + invoice.fine + invoice.adjusted
    invoice.balance = ZERO if invoice.cancelled else owed - invoice.paid
    invoice.save()
    return invoice


def unused(payment):
    return ZERO if payment.reversed else payment.amount - total(payment.allocations)


def credit_of(student):
    """Money received that is not used on any invoice yet."""
    return sum((unused(p) for p in student.payments.filter(reversed=False)), ZERO)


def allocate(payment, first=None):
    """Use a payment on the chosen invoice first, then on the oldest due invoices."""
    left = unused(payment)
    open_invoices = list(Invoice.objects.select_for_update().filter(enrollment__student=payment.student, cancelled=False, balance__gt=0))
    open_invoices.sort(key=lambda i: (i.pk != first, i.due_date, i.pk))
    for invoice in open_invoices:
        if left <= 0:
            break
        part = min(left, invoice.balance)
        Allocation.objects.create(payment=payment, invoice=invoice, amount=part)
        refresh(invoice)
        left -= part
    return left


def use_credit(student):
    for payment in student.payments.filter(reversed=False).order_by("id"):
        if unused(payment) > 0:
            allocate(payment)


def eligible(plan):
    students = Enrollment.objects.filter(year=plan.year, status="active").exclude(invoices__plan=plan)
    if plan.grade_level_id:
        students = students.filter(grade_level=plan.grade_level)
    if plan.kind == "monthly" and plan.last_day:
        # Nobody pays for a month that ended before they came to the school.
        end = timezone.make_aware(datetime.datetime.combine(plan.last_day + datetime.timedelta(1), datetime.time()))
        students = students.filter(enrolled_on__lte=plan.last_day, student__created_at__lt=end)
    return students


def bill_registration(enrollment):
    """Called after every registration: the registration fee, and the fee of the present month."""
    today = timezone.localdate()
    plans = FeePlan.objects.filter(year=enrollment.year, optional=False, lines__isnull=False).filter(
        Q(kind="registration") | Q(kind="monthly", bill_on__lte=today, last_day__gte=today)
    ).filter(Q(grade_level=None) | Q(grade_level=enrollment.grade_level)).distinct().order_by("due_date", "id")
    if enrollment.year.status == "closed":
        return []
    return [i for plan in plans for i in bill(plan, Enrollment.objects.filter(pk=enrollment.pk), not_before=today)]


def copy_plans(old, new):
    """Last year's fees for the next year: the same prices, in the matching months. Returns how many."""
    shift, made = new.start_date - old.start_date, 0
    pairs = []
    for calendar in ("ethiopian", "gregorian"):
        pairs += list(zip(months_between(old.start_date, old.end_date, calendar), months_between(new.start_date, new.end_date, calendar)))
    months = {(a[1], a[3]): (b, a) for a, b in pairs}  # by name and last day
    for plan in FeePlan.objects.filter(year=old).prefetch_related("lines"):
        lines = list(plan.lines.all())
        found = next(((b, a) for (name, last), (b, a) in months.items() if plan.kind == "monthly" and last == plan.last_day and plan.name.endswith(name)), None)
        if plan.kind == "monthly" and not found:
            continue
        plan._prefetched_objects_cache = {}
        plan.pk, plan.year, plan._state.adding = None, new, True
        if found:
            b, a = found
            plan.name = plan.name[:-len(a[1])] + b[1]
            early, due = a[2] - plan.bill_on, plan.due_date - a[2]
            plan.due_date, plan.last_day, plan.bill_on = min(b[2] + due, b[3]), b[3], b[2] - early
        else:
            plan.due_date = plan.due_date + shift
        plan.save()
        FeePlanLine.objects.bulk_create([FeePlanLine(plan=plan, head=l.head, amount=l.amount) for l in lines])
        made += 1
    return made


def tell_new(teller, invoice):
    student = invoice.enrollment.student
    if invoice.balance > 0:
        teller.family("fee_new", student, f"New invoice: {invoice.plan.name}", f"{invoice.number}, {invoice.balance} Birr to pay before {invoice.due_date}.",
                      f"/family/{student.pk}?tab=fees", fee=invoice.plan.name, amount=invoice.balance, date=f"{invoice.due_date:%d/%m/%Y}", number=invoice.number)


def bill(plan, enrollments, not_before=None):
    """Issue one invoice per student. A student never gets the same plan twice."""
    if plan.year.status == "closed":
        fail(f"{plan.year} is closed.")
    lines = list(plan.lines.select_related("head"))
    if not lines:
        fail("This fee plan has no prices yet.")
    made = []
    for enrollment in enrollments.select_related("student"):
        Student.objects.select_for_update().get(pk=enrollment.student_id)
        invoice = Invoice.objects.create(
            number=f"INV-{plan.year.start_date.year}-{Sequence.next(f'invoice-{plan.year_id}'):05d}", plan=plan,
            enrollment=enrollment, issued_on=timezone.localdate(), due_date=max(plan.due_date, not_before or plan.due_date),
        )
        discounts = list(Discount.objects.filter(student=enrollment.student, year=plan.year, status="approved"))
        for line in lines:
            percent = min(Decimal(100), sum((d.percent for d in discounts if d.head_id in (None, line.head_id)), ZERO))
            InvoiceLine.objects.create(invoice=invoice, head=line.head, amount=line.amount, discount=cents(line.amount * percent / 100))
        refresh(invoice)
        use_credit(enrollment.student)
        made.append(invoice)
    return made


def add_fines(plan):
    """Add the plan's late fine, once, to every overdue unpaid invoice."""
    if plan.fine_type == "none" or plan.fine_value <= 0:
        fail("This fee plan has no late fine.")
    if timezone.localdate() <= plan.due_date:
        fail("The due date has not passed yet.")
    count = 0
    for invoice in Invoice.objects.select_for_update().filter(plan=plan, cancelled=False, balance__gt=0, fine=0):
        invoice.fine = plan.fine_value if plan.fine_type == "fixed" else cents(invoice.balance * plan.fine_value / 100)
        refresh(invoice)
        count += 1
    return count


def pay(*, student, amount, method, key, user, reference="", paid_on=None, payer="", note="", invoice=None):
    """Record money received. Returns (payment, created). Sending the same key again returns the first receipt."""
    student = Student.objects.select_for_update().get(pk=student.pk)
    before = Payment.objects.filter(request_key=key).first()
    if before:
        return before, False
    if method != "cash" and not reference:
        fail("Enter the transaction reference from the bank or the mobile money message.")
    if reference and Payment.objects.filter(method=method, reference__iexact=reference, reversed=False).exists():
        fail("This transaction reference is already used on another receipt.")
    payment = Payment.objects.create(
        receipt_no=f"RCT-{Sequence.next('receipt'):06d}", student=student, amount=amount, method=method, reference=reference,
        paid_on=paid_on or timezone.localdate(), payer=payer, note=note, request_key=key, received_by=user,
    )
    allocate(payment, first=invoice)
    return payment, True


def reverse(payment, user, reason):
    if payment.reversed:
        fail("This receipt is already reversed.")
    payment.reversed, payment.reversed_by, payment.reversal_reason = True, user, reason
    payment.save()
    for invoice in Invoice.objects.select_for_update().filter(pk__in=payment.allocations.values("invoice")):
        refresh(invoice)
    use_credit(payment.student)
