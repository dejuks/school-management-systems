import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from academics.models import AcademicYear, GradeLevel, School
from academics.views import YearScoped, ensure_open, model_serializer, ro
from accounts.api import STAFF, BaseViewSet, Pages, RolePermission, audit, csv_response, fail, require, snapshot
from accounts.models import Role
from config.ethiopian import months_between
from connect.tell import Teller
from students.access import family_users
from students.models import Student
from students.views import parse_date

from . import receipts, services
from .models import Adjustment, Category, Discount, Entry, FeeHead, FeePlan, FeePlanLine, Invoice, Payment

READ = {Role.ACCOUNTANT, Role.PRINCIPAL, Role.ADMIN, Role.AUDITOR}
WRITE = {Role.ACCOUNTANT}
APPROVE = {Role.PRINCIPAL}


def parse_amount(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount != amount.quantize(Decimal("0.01")):
            raise InvalidOperation
    except InvalidOperation:
        fail("Enter the amount in Birr, with at most two decimals.")
    if not 0 < amount < 10**9:
        fail("The amount must be more than zero.")
    return amount


def need_reason(request):
    reason = str(request.data.get("reason", "")).strip()[:300]
    if not reason:
        fail("Write the reason.")
    return reason


class FeeHeadViewSet(BaseViewSet):
    queryset = FeeHead.objects.all()
    serializer_class = model_serializer(FeeHead)
    read_roles, write_roles = READ, WRITE


class PlanLineSerializer(serializers.ModelSerializer):
    head_name = ro("head.name")

    class Meta:
        model = FeePlanLine
        fields = ["head", "head_name", "amount"]


class PlanSerializer(serializers.ModelSerializer):
    lines = PlanLineSerializer(many=True)
    grade_name = ro("grade_level.name")
    kind_label = ro("get_kind_display")
    year_name = ro("year.name")
    billed = serializers.IntegerField(read_only=True, default=0)
    unpaid = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, default=0)
    waiting = serializers.SerializerMethodField()

    class Meta:
        model = FeePlan
        fields = "__all__"

    def get_waiting(self, obj):
        return 0 if obj.optional else services.eligible(obj).count()

    def validate_lines(self, lines):
        if not lines:
            raise serializers.ValidationError("Add at least one fee.")
        if len({l["head"].pk for l in lines}) != len(lines):
            raise serializers.ValidationError("The same fee appears twice.")
        return lines

    def _lines(self, plan, lines):
        plan.lines.all().delete()
        FeePlanLine.objects.bulk_create([FeePlanLine(plan=plan, **l) for l in lines])

    def create(self, data):
        lines = data.pop("lines")
        plan = FeePlan.objects.create(**data)
        self._lines(plan, lines)
        return plan

    def update(self, plan, data):
        lines = data.pop("lines", None)
        plan = super().update(plan, data)
        if lines is not None:
            self._lines(plan, lines)
        return plan


class FeePlanViewSet(YearScoped):
    queryset = FeePlan.objects.select_related("year", "grade_level").prefetch_related("lines__head").annotate(
        billed=Count("invoices", filter=Q(invoices__cancelled=False)), unpaid=Sum("invoices__balance")
    )
    serializer_class = PlanSerializer
    read_roles, write_roles = READ, WRITE
    filters = {"year": "year_id"}

    def check_write(self, obj=None, data=None):
        super().check_write(obj, data)
        if obj and obj.invoices.exists():
            fail("Invoices are already issued from this plan, so it cannot change. Use an adjustment on the invoice, or make a new plan.")

    @action(detail=False, methods=["get", "post"])
    @transaction.atomic
    def monthly(self, request):
        """GET: the months of a year. POST: one plan for every chosen month and grade, billed by itself when the month starts."""
        data = request.query_params if request.method == "GET" else request.data
        require(request.user, WRITE)
        if School.get().ownership == "government":
            fail("This is a government school, which does not take a monthly fee. A school that does can change its type in School profile.")
        year = get_object_or_404(AcademicYear, pk=data.get("year"))
        months = months_between(year.start_date, year.end_date, "gregorian" if data.get("calendar") == "gregorian" else "ethiopian")
        if request.method == "GET":
            return Response([{"id": k, "name": n, "start": a, "end": b} for k, n, a, b in months])
        ensure_open(year)
        chosen = [m for m in months if m[0] in set(data.get("months") or [])]
        try:
            day = int(data.get("due_day"))
        except (TypeError, ValueError):
            day = 0
        if not chosen:
            fail("Choose the months.")
        if not 1 <= day <= 30:
            fail("The last day to pay is a day of the month, 1 to 30.")
        grades = [None] if not data.get("grades") else list(GradeLevel.objects.filter(pk__in=data["grades"]))
        before = (Teller().rules["fee_due"].days or 0) + 1
        made = 0
        for _, name, start, end in chosen:
            due = min(start + datetime.timedelta(day - 1), end)
            for grade in grades:
                title = f"{str(data.get('name') or 'Monthly fee').strip()[:60]}, {name}"
                if FeePlan.objects.filter(year=year, grade_level=grade, name=title, kind="monthly").exists():
                    continue
                form = PlanSerializer(data={
                    "year": year.pk, "name": title, "grade_level": grade and grade.pk, "due_date": due, "kind": "monthly", "last_day": end,
                    "bill_on": min(start, due - datetime.timedelta(before)), "fine_type": data.get("fine_type") or "none", "fine_value": data.get("fine_value") or 0, "lines": data.get("lines") or [],
                }, context=self.get_serializer_context())
                form.is_valid(raise_exception=True)
                form.save()
                made += 1
        if not made:
            fail("These months already have this fee.")
        audit(request, "create", entity="FeePlan", summary=f"{made} monthly fee plans, {year}")
        return Response({"plans": made}, status=201)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def bill(self, request, pk=None):
        plan = self.get_object()
        students = services.eligible(plan)
        chosen = request.data.get("student")
        if chosen:
            students = students.filter(student_id=chosen)
        elif plan.optional:
            fail("This plan is for chosen students. Bill it from the student's fee page.")
        made = services.bill(plan, students)
        if not made:
            fail("There is no student left to bill with this plan.")
        teller = Teller(request.user)
        for invoice in made:
            services.tell_new(teller, invoice)
        audit(request, "fees_bill", plan, after={"invoices": len(made), "amount": sum(i.balance for i in made)})
        return Response({"invoices": len(made)})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def fines(self, request, pk=None):
        plan = self.get_object()
        count = services.add_fines(plan)
        audit(request, "fees_fine", plan, after={"invoices": count})
        return Response({"invoices": count})


class DiscountSerializer(serializers.ModelSerializer):
    student_name = ro("student.full_name")
    student_no = ro("student.student_no")
    year_name = ro("year.name")
    head_name = ro("head.name")
    kind_label = ro("get_kind_display")
    status_label = ro("get_status_display")
    requested_name = ro("requested_by.display_name")

    class Meta:
        model = Discount
        fields = "__all__"
        read_only_fields = ["status", "requested_by", "decided_by"]


def decide(request, obj, entity):
    """Shared approval step: the principal decides, never on their own request."""
    require(request.user, APPROVE, "Only the principal can decide this.")
    if obj.status != "pending":
        fail("This is already decided.")
    if obj.requested_by_id == request.user.id:
        raise PermissionDenied("Another person must decide on your own request.")
    obj.status = "approved" if request.data.get("approve") else "rejected"
    obj.decided_by = request.user
    obj.save()
    audit(request, f"{entity}_{obj.status}", obj, after=snapshot(obj), reason=obj.reason)


class DiscountViewSet(YearScoped):
    queryset = Discount.objects.select_related("student", "year", "head", "requested_by")
    serializer_class = DiscountSerializer
    read_roles, write_roles = READ, WRITE
    action_roles = {"decide": APPROVE}
    filters = {"student": "student_id", "status": "status", "year": "year_id"}
    http_method_names = ["get", "post"]

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        obj = serializer.save(requested_by=self.request.user)
        audit(self.request, "discount_request", obj, after=snapshot(obj), reason=obj.reason)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, pk=None):
        obj = Discount.objects.select_for_update().get(pk=self.get_object().pk)
        decide(request, obj, "discount")
        return Response(self.get_serializer(obj).data)


class AdjustmentSerializer(serializers.ModelSerializer):
    invoice_number = ro("invoice.number")
    student = serializers.IntegerField(source="invoice.enrollment.student_id", read_only=True)
    student_name = ro("invoice.enrollment.student.full_name")
    kind_label = ro("get_kind_display")
    status_label = ro("get_status_display")
    requested_name = ro("requested_by.display_name")

    class Meta:
        model = Adjustment
        fields = "__all__"
        read_only_fields = ["status", "requested_by", "decided_by"]


class AdjustmentViewSet(BaseViewSet):
    queryset = Adjustment.objects.select_related("invoice__enrollment__student", "requested_by")
    serializer_class = AdjustmentSerializer
    read_roles, write_roles = READ, WRITE
    action_roles = {"decide": APPROVE}
    filters = {"status": "status"}
    http_method_names = ["get", "post"]

    @transaction.atomic
    def perform_create(self, serializer):
        invoice = serializer.validated_data["invoice"]
        if invoice.cancelled:
            fail("This invoice is cancelled.")
        obj = serializer.save(requested_by=self.request.user)
        audit(self.request, "adjustment_request", obj, after=snapshot(obj), reason=obj.reason, summary=f"{invoice.number}: {obj.kind} {obj.amount}")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, pk=None):
        obj = Adjustment.objects.select_for_update().get(pk=self.get_object().pk)
        invoice = Invoice.objects.select_for_update().get(pk=obj.invoice_id)
        if request.data.get("approve") and obj.kind == "credit" and obj.amount > invoice.balance:
            fail(f"Only {invoice.balance} Birr is unpaid on this invoice, so it cannot be reduced by {obj.amount}.")
        decide(request, obj, "adjustment")
        services.refresh(invoice)
        services.use_credit(invoice.enrollment.student)
        return Response(self.get_serializer(obj).data)


class InvoiceSerializer(serializers.ModelSerializer):
    student = serializers.IntegerField(source="enrollment.student_id", read_only=True)
    student_name = ro("enrollment.student.full_name")
    student_no = ro("enrollment.student.student_no")
    section_label = ro("enrollment.section.label")
    grade_name = ro("enrollment.grade_level.name")
    plan_name = ro("plan.name")
    year_name = ro("plan.year.name")
    state = serializers.SerializerMethodField()
    lines = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        exclude = ["enrollment"]

    def get_state(self, obj):
        if obj.cancelled:
            return "cancelled"
        if obj.balance <= 0:
            return "paid"
        if obj.due_date < timezone.localdate():
            return "overdue"
        return "partly_paid" if obj.paid else "unpaid"

    def get_lines(self, obj):
        return [{"head": l.head.name, "amount": l.amount, "discount": l.discount} for l in obj.lines.all()]


INVOICES = Invoice.objects.select_related(
    "enrollment__student", "enrollment__section__grade_level", "enrollment__section__stream", "enrollment__grade_level", "plan__year"
).prefetch_related("lines__head")


class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = INVOICES
    serializer_class = InvoiceSerializer
    permission_classes = [RolePermission]
    read_roles = READ
    pagination_class = Pages

    def roles_for_write(self):
        return APPROVE if self.action == "cancel" else WRITE

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        for param, field in {"section": "enrollment__section_id", "plan": "plan_id", "year": "plan__year_id"}.items():
            if p.get(param, "").isdigit():
                qs = qs.filter(**{field: p[param]})
        if p.get("state") == "open":
            qs = qs.filter(balance__gt=0)
        elif p.get("state") == "overdue":
            qs = qs.filter(balance__gt=0, due_date__lt=timezone.localdate())
        elif p.get("state") == "paid":
            qs = qs.filter(balance__lte=0, cancelled=False)
        for word in p.get("q", "").split():
            qs = qs.filter(Q(number__icontains=word) | Q(enrollment__student__first_name__icontains=word)
                           | Q(enrollment__student__father_name__icontains=word) | Q(enrollment__student__student_no__icontains=word))
        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data["unpaid_total"] = services.total(self.get_queryset().order_by(), "balance")
        return response

    @action(detail=False, methods=["get"])
    def export(self, request):
        rows = [["Invoice", "Student number", "Student", "Class", "Fee plan", "Due date", "Amount", "Discount", "Fine", "Adjusted", "Paid", "Balance"]]
        for i in self.get_queryset():
            e = i.enrollment
            rows.append([i.number, e.student.student_no, e.student.full_name, str(e.section or e.grade_level), i.plan.name, i.due_date, i.gross, i.discount, i.fine, i.adjusted, i.paid, i.balance])
        audit(request, "export", entity="Invoice", summary=f"Invoices, {len(rows) - 1} rows")
        return csv_response("invoices.csv", rows)

    @action(detail=False, methods=["post"])
    def remind(self, request):
        """One message per family with the total overdue amount."""
        owed = {}
        for i in INVOICES.filter(balance__gt=0, due_date__lt=timezone.localdate()):
            student, amount = owed.get(i.enrollment.student_id, (i.enrollment.student, Decimal(0)))
            owed[i.enrollment.student_id] = (student, amount + i.balance)
        reached, teller = 0, Teller(request.user)
        for student, amount in owed.values():
            users = [u for u in family_users(student) if u.pk != student.user_id]
            due = min(i.due_date for i in INVOICES.filter(balance__gt=0, enrollment__student=student))
            teller.family("fee_late", student, f"Overdue fees for {student.first_name}: {amount} Birr", "Please pay at the finance office.", f"/family/{student.pk}?tab=fees",
                          student_too=False, amount=amount, date=f"{due:%d/%m/%Y}")
            reached += bool(users)
        audit(request, "fees_remind", entity="Invoice", summary=f"{len(owed)} students overdue, {reached} families notified")
        return Response({"students": len(owed), "reached": reached})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        invoice = Invoice.objects.select_for_update().get(pk=self.get_object().pk)
        reason = need_reason(request)
        if invoice.cancelled:
            fail("This invoice is already cancelled.")
        if invoice.paid > 0:
            fail("This invoice has payments. Reverse them first, or use an adjustment.")
        before = snapshot(invoice)
        invoice.cancelled, invoice.cancel_reason = True, reason
        services.refresh(invoice)
        audit(request, "invoice_cancel", invoice, before=before, after=snapshot(invoice), reason=reason)
        return Response(self.get_serializer(invoice).data)


class PaymentSerializer(serializers.ModelSerializer):
    student_name = ro("student.full_name")
    student_no = ro("student.student_no")
    method_label = ro("get_method_display")
    received_name = ro("received_by.display_name")
    used_on = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        exclude = ["request_key", "received_by", "reversed_by"]

    def get_used_on(self, obj):
        return [{"invoice": a.invoice.number, "plan": a.invoice.plan.name, "amount": a.amount} for a in obj.allocations.all()]


PAYMENTS = Payment.objects.select_related("student", "received_by").prefetch_related("allocations__invoice__plan")


def date_range(params):
    today = timezone.localdate()
    start = parse_date(params["from"]) if params.get("from") else today.replace(day=1)
    end = parse_date(params["to"]) if params.get("to") else today
    if end < start:
        fail("The last day must come after the first day.")
    return start, end


class PaymentViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = PAYMENTS
    serializer_class = PaymentSerializer
    permission_classes = [RolePermission]
    read_roles = READ
    pagination_class = Pages

    def roles_for_write(self):
        return APPROVE if self.action == "reverse" else WRITE

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        if self.action != "list":
            return qs
        if p.get("q"):
            for w in p["q"].split():
                qs = qs.filter(Q(receipt_no__icontains=w) | Q(reference__icontains=w) | Q(student__first_name__icontains=w) | Q(student__father_name__icontains=w) | Q(student__student_no__icontains=w))
        else:
            start, end = date_range(p)
            qs = qs.filter(paid_on__range=(start, end))
        return qs.filter(method=p["method"]) if p.get("method") else qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        good = self.get_queryset().filter(reversed=False).order_by()
        names = dict(Payment.METHODS)
        response.data["total"] = services.total(good)
        response.data["by_method"] = [{"method": names[r["method"]], "amount": r["s"], "count": r["n"]} for r in good.values("method").annotate(s=Sum("amount"), n=Count("id"))]
        return response

    @transaction.atomic
    def create(self, request):
        data = request.data
        student = get_object_or_404(Student, pk=data.get("student"))
        if data.get("method") not in dict(Payment.METHODS):
            fail("Choose how the money was paid.")
        key = str(data.get("key", "")).strip()[:40]
        if len(key) < 8:
            fail("Open the page again before you save this payment.")
        day = parse_date(data.get("paid_on") or timezone.localdate())
        if day > timezone.localdate():
            fail("The payment date is in the future.")
        invoice = data.get("invoice") or None
        if invoice:
            invoice = get_object_or_404(Invoice, pk=invoice, enrollment__student=student).pk
        payment, created = services.pay(
            student=student, amount=parse_amount(data.get("amount")), method=data["method"], key=key, user=request.user,
            reference=str(data.get("reference", "")).strip()[:80], paid_on=day, payer=str(data.get("payer", ""))[:160],
            note=str(data.get("note", ""))[:200], invoice=invoice,
        )
        if created:
            audit(request, "payment", payment, after={"student": student.student_no, "amount": payment.amount, "method": payment.method, "reference": payment.reference})
            Teller(request.user).family("payment", student, f"Payment received: {payment.amount} Birr", f"Receipt {payment.receipt_no} for {student.first_name}.", f"/family/{student.pk}?tab=fees",
                                        amount=payment.amount, number=payment.receipt_no)
        return Response({**PaymentSerializer(PAYMENTS.get(pk=payment.pk)).data, "credit": services.credit_of(student)}, status=201 if created else 200)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def reverse(self, request, pk=None):
        payment = Payment.objects.select_for_update().get(pk=self.get_object().pk)
        reason = need_reason(request)
        services.reverse(payment, request.user, reason)
        audit(request, "payment_reverse", payment, before={"amount": payment.amount}, after={"reversed": True}, reason=reason)
        return Response(self.get_serializer(PAYMENTS.get(pk=payment.pk)).data)


def fee_student(request, pk):
    """Finance staff see every student. Families see their own, if their access is not blocked."""
    students = Student.objects.all()
    if not request.user.has_role(*READ):
        students = students.filter(
            Q(user=request.user) | Q(guardian_links__guardian__user=request.user, guardian_links__portal_access=True)
        ).distinct()
    return get_object_or_404(students, pk=pk)


@api_view(["GET"])
def student_account(request, pk):
    student = fee_student(request, pk)
    invoices = INVOICES.filter(enrollment__student=student)
    siblings = []
    if request.user.has_role(*READ):
        family = Student.objects.filter(guardian_links__guardian__student_links__student=student).exclude(pk=student.pk).distinct()
        siblings = [{"id": s.pk, "name": s.full_name, "balance": services.total(Invoice.objects.filter(enrollment__student=s), "balance")} for s in family]
    current = student.enrollments.filter(status="active").order_by("year__start_date").first()
    return Response({
        "student": {"id": student.pk, "name": student.full_name, "student_no": student.student_no, "class": str(current.section or current.grade_level) if current else None,
                    "guardian": next((l.guardian.full_name for l in student.guardian_links.select_related("guardian")), "")},
        "invoices": InvoiceSerializer(invoices, many=True).data,
        "payments": PaymentSerializer(PAYMENTS.filter(student=student), many=True).data,
        "balance": services.total(invoices.order_by(), "balance"),
        "credit": services.credit_of(student),
        "siblings": siblings,
        "can_collect": request.user.has_role(*WRITE),
        "can_approve": request.user.has_role(*APPROVE),
    })


@api_view(["GET"])
def receipt(request, pk):
    payment = get_object_or_404(PAYMENTS, pk=pk)
    fee_student(request, payment.student_id)
    return receipts.response(payment)


# ---------- Income and expenses ----------


class CategoryViewSet(BaseViewSet):
    queryset = Category.objects.all()
    serializer_class = model_serializer(Category, kind_label=ro("get_kind_display"))
    read_roles, write_roles = READ, WRITE
    filters = {"kind": "kind"}


class EntryViewSet(BaseViewSet):
    queryset = Entry.objects.select_related("category", "recorded_by")
    serializer_class = model_serializer(Entry, category_name=ro("category.name"), kind=ro("category.kind"), recorded_name=ro("recorded_by.display_name"))
    read_roles, write_roles = READ, WRITE
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        if self.action == "list":
            qs = qs.filter(date__range=date_range(p))
            if p.get("kind"):
                qs = qs.filter(category__kind=p["kind"])
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        if serializer.validated_data["date"] > timezone.localdate():
            fail("The date is in the future.")
        obj = serializer.save(recorded_by=self.request.user)
        audit(self.request, "ledger_add", obj, after=snapshot(obj))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def void(self, request, pk=None):
        entry = Entry.objects.select_for_update().get(pk=self.get_object().pk)
        reason = need_reason(request)
        if entry.voided:
            fail("This entry is already voided.")
        entry.voided, entry.void_reason = True, reason
        entry.save()
        audit(request, "ledger_void", entry, reason=reason)
        return Response(self.get_serializer(entry).data)


def money_summary(start, end):
    """Fees, other income and expenses per month and per category."""
    fees = Payment.objects.filter(reversed=False, paid_on__range=(start, end)).order_by()
    entries = Entry.objects.filter(voided=False, date__range=(start, end)).order_by()
    months = {}
    day = start.replace(day=1)
    while day <= end:
        months[day] = {"month": day, "fees": Decimal(0), "income": Decimal(0), "expense": Decimal(0)}
        day = (day + datetime.timedelta(days=32)).replace(day=1)
    for row in fees.annotate(m=TruncMonth("paid_on")).values("m").annotate(s=Sum("amount")):
        months[row["m"]]["fees"] += row["s"]
    for row in entries.annotate(m=TruncMonth("date")).values("m", "category__kind").annotate(s=Sum("amount")):
        months[row["m"]][row["category__kind"]] += row["s"]
    heads = [{"kind": r["category__kind"], "name": r["category__name"], "amount": r["s"]} for r in entries.values("category__kind", "category__name").annotate(s=Sum("amount"))]
    totals = {k: sum((m[k] for m in months.values()), Decimal(0)) for k in ("fees", "income", "expense")}
    return {"months": list(months.values()), "categories": sorted(heads, key=lambda h: -h["amount"]), **totals, "net": totals["fees"] + totals["income"] - totals["expense"]}


@api_view(["GET"])
def report(request):
    require(request.user, READ)
    start, end = date_range(request.query_params)
    if (end - start).days > 1100:
        fail("Choose at most three years.")
    return Response({"from": start, "to": end, **money_summary(start, end)})
