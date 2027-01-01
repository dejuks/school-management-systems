import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from reportlab.platypus import Spacer, Table, TableStyle
from rest_framework import serializers
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import School
from accounts.api import STAFF, BaseViewSet, audit, fail, notify, require, snapshot
from accounts.crud import AutoSerializer, auto_serializer, crud
from accounts.models import Role, User
from campuslife.views import family_enrollments
from students.access import family_users, teaches_section
from students.models import Student
from students.views import parse_date

from .models import (
    Department, Designation, LeaveRequest, LeaveType, Payroll, Payslip, PayslipItem, SalaryItem, StaffAttendance, StaffProfile, TaxBand,
)

HR = {Role.ADMIN, Role.PRINCIPAL}
SALARY = {Role.PRINCIPAL, Role.ACCOUNTANT, Role.ADMIN}
DepartmentViewSet = crud(Department, read=STAFF, write=HR)
DesignationViewSet = crud(Designation, read=STAFF, write=HR)
LeaveTypeViewSet = crud(LeaveType, read=STAFF, write=HR)
TaxBandViewSet = crud(TaxBand, read=SALARY, write=SALARY)


def cents(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def staff_users():
    return User.objects.filter(is_active=True, role_links__role__in=STAFF).distinct().order_by("first_name", "last_name")


# ---------- Staff directory ----------


class SalaryItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalaryItem
        fields = ["id", "kind", "name", "amount", "taxable"]


class StaffSerializer(AutoSerializer):
    salary_items = SalaryItemSerializer(many=True, required=False)

    class Meta:
        model = StaffProfile
        fields = "__all__"
        read_only_fields = ["user"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        viewer = self.context["request"].user
        data.update(username=obj.user.username, phone=obj.user.phone, email=obj.user.email, staff_no=obj.user.staff_no,
                    roles=[r.get_role_display() for r in obj.user.role_links.all() if r.role in STAFF], is_active=obj.user.is_active)
        if not viewer.has_role(*SALARY) and viewer.pk != obj.user_id:
            for field in ("basic_salary", "salary_items", "address", "emergency_contact", "in_pension"):
                data.pop(field)
        return data

    def update(self, profile, data):
        items = data.pop("salary_items", None)
        profile = super().update(profile, data)
        if items is not None:
            profile.salary_items.all().delete()
            SalaryItem.objects.bulk_create([SalaryItem(profile=profile, **i) for i in items])
        return profile


class StaffViewSet(BaseViewSet):
    queryset = StaffProfile.objects.select_related("user", "department", "designation").prefetch_related("user__role_links", "salary_items")
    serializer_class = StaffSerializer
    read_roles, write_roles = STAFF, HR
    filters = {"department": "department_id"}
    http_method_names = ["get", "patch"]

    def get_queryset(self):
        # Every staff account has a profile; missing ones are created when the list is opened.
        have = set(StaffProfile.objects.values_list("user_id", flat=True))
        StaffProfile.objects.bulk_create([StaffProfile(user=u) for u in staff_users() if u.pk not in have], ignore_conflicts=True)
        qs = super().get_queryset()
        if self.request.query_params.get("active", "1") == "1" and self.action == "list":
            qs = qs.filter(user__is_active=True)
        for w in self.request.query_params.get("q", "").split():
            qs = qs.filter(Q(user__first_name__icontains=w) | Q(user__last_name__icontains=w) | Q(user__staff_no__icontains=w) | Q(user__phone__icontains=w))
        return qs


# ---------- Staff attendance ----------


class StaffAttendanceView(APIView):
    def get(self, request):
        require(request.user, HR | {Role.DIRECTOR, Role.AUDITOR})
        date = parse_date(request.query_params.get("date") or timezone.localdate())
        marked = {a.user_id: a for a in StaffAttendance.objects.filter(date=date)}
        away = set(LeaveRequest.objects.filter(status="approved", start__lte=date, end__gte=date).exclude(user=None).values_list("user_id", flat=True))
        return Response({"date": date, "submitted": bool(marked), "can_edit": request.user.has_role(*HR), "rows": [{
            "user": u.pk, "name": u.display_name, "status": marked[u.pk].status if u.pk in marked else None, "leave": u.pk in away,
        } for u in staff_users()]})

    @transaction.atomic
    def put(self, request):
        require(request.user, HR)
        date = parse_date(request.data.get("date"))
        if date > timezone.localdate():
            fail("Attendance cannot be recorded for a future date.")
        allowed = set(staff_users().values_list("pk", flat=True))
        for row in request.data.get("rows", []):
            if row.get("user") not in allowed or row.get("status") not in dict(StaffAttendance.STATUS):
                fail("Choose a status for every staff member.")
            StaffAttendance.objects.update_or_create(user_id=row["user"], date=date, defaults={"status": row["status"]})
        audit(request, "staff_attendance", entity="StaffAttendance", summary=str(date))
        return Response({"saved": True})


# ---------- Leave ----------


class LeaveSerializer(AutoSerializer):
    days = serializers.IntegerField(read_only=True)

    class Meta:
        model = LeaveRequest
        fields = "__all__"
        read_only_fields = ["user", "status", "answer", "requested_by", "decided_by"]

    def validate(self, data):
        if data["end"] < data["start"]:
            raise serializers.ValidationError({"end": "The last day comes before the first day."})
        return data


def may_decide(user, leave):
    if leave.requested_by_id == user.pk or leave.user_id == user.pk:
        return False
    if leave.user_id:
        return user.has_role(Role.PRINCIPAL)
    if user.has_role(Role.PRINCIPAL, Role.DIRECTOR):
        return True
    now = leave.student.enrollments.filter(status="active", section__homeroom_teacher=user).exists()
    return now and user.has_role(Role.TEACHER)


class LeaveViewSet(BaseViewSet):
    """?kind=staff or ?kind=student. Families ask for their child, staff ask for themselves."""

    queryset = LeaveRequest.objects.select_related("user", "student", "type", "requested_by", "decided_by")
    serializer_class = LeaveSerializer
    read_roles = write_roles = STAFF | {Role.PARENT, Role.STUDENT}
    filters = {"status": "status"}
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        kind = self.request.query_params.get("kind")
        if kind:
            qs = qs.exclude(**{"user" if kind == "staff" else "student": None})
        rule = Q(user=user) | Q(student__in=family_enrollments(user).values("student"))
        if user.has_role(Role.PRINCIPAL, Role.ADMIN, Role.AUDITOR):
            return qs
        if user.has_role(Role.DIRECTOR):
            rule |= Q(user=None)
        if user.has_role(Role.TEACHER):
            rule |= Q(student__enrollments__section__homeroom_teacher=user, student__enrollments__status="active")
        return qs.filter(rule).distinct()

    def list(self, request, *args, **kwargs):
        rows = list(self.get_queryset()[:300])
        data = self.get_serializer(rows, many=True).data
        for row, leave in zip(data, rows):
            row["can_decide"] = leave.status == "pending" and may_decide(request.user, leave)
        return Response(data)

    @transaction.atomic
    def perform_create(self, serializer):
        user, data = self.request.user, serializer.validated_data
        student = data.get("student")
        if student:
            if not family_enrollments(user).filter(student=student).exists():
                raise PermissionDenied("You can only ask for your own child.")
            leave = serializer.save(requested_by=user, type=None)
            people = {e.section.homeroom_teacher for e in student.enrollments.filter(status="active").select_related("section__homeroom_teacher") if e.section and e.section.homeroom_teacher}
        else:
            if not user.has_role(*STAFF):
                fail("Choose the child.")
            if not data.get("type"):
                fail("Choose the type of leave.")
            if data["type"].days_per_year:
                year = data["start"].year
                used = sum(l.days for l in LeaveRequest.objects.filter(user=user, type=data["type"], start__year=year).exclude(status="rejected"))
                asked = (data["end"] - data["start"]).days + 1
                if used + asked > data["type"].days_per_year:
                    fail(f"You have {max(0, data['type'].days_per_year - used)} days of {data['type']} left this year.")
            leave = serializer.save(requested_by=user, user=user)
            people = set(User.objects.filter(role_links__role=Role.PRINCIPAL, is_active=True))
        notify(people, f"Leave request: {leave.student or leave.user.display_name}", f"{leave.start} to {leave.end}. {leave.reason}", f"/leave?kind={'student' if student else 'staff'}")
        audit(self.request, "leave_request", leave, after=snapshot(leave), summary=f"{leave.student or leave.user.display_name}")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, pk=None):
        leave = LeaveRequest.objects.select_for_update().get(pk=self.get_object().pk)
        if leave.status != "pending":
            fail("This request is already decided.")
        if not may_decide(request.user, leave):
            raise PermissionDenied("You cannot decide this request.")
        leave.status = "approved" if request.data.get("approve") else "rejected"
        leave.answer, leave.decided_by = str(request.data.get("answer", ""))[:300], request.user
        leave.save()
        notify([leave.requested_by], f"Leave {leave.status}: {leave.start} to {leave.end}", leave.answer, f"/leave?kind={'student' if leave.student_id else 'staff'}")
        audit(request, f"leave_{leave.status}", leave, reason=leave.answer, summary=f"{leave.student or leave.user.display_name}")
        return Response(self.get_serializer(leave).data)


# ---------- Payroll ----------


def income_tax(income, bands):
    """Progressive monthly tax: each band's rate applies only to the part inside it."""
    tax, limits = Decimal(0), [b.above for b in bands[1:]] + [None]
    for band, top in zip(bands, limits):
        if income <= band.above:
            break
        part = (income if top is None else min(income, top)) - band.above
        tax += part * band.rate / 100
    return cents(tax)


def compute_slip(slip, bands, school):
    items = list(slip.items.all())
    extra = [i for i in items if i.kind == "allowance"]
    slip.allowances = sum((i.amount for i in extra), Decimal(0))
    slip.gross = slip.basic + slip.allowances
    pensioned = getattr(slip.user, "staff_profile", None) is None or slip.user.staff_profile.in_pension
    slip.pension = cents(slip.basic * school.pension_staff / 100) if pensioned else Decimal(0)
    slip.employer_pension = cents(slip.basic * school.pension_employer / 100) if pensioned else Decimal(0)
    taxed = slip.basic + sum((i.amount for i in extra if i.taxable), Decimal(0))
    slip.tax = income_tax(taxed - slip.pension if school.pension_before_tax else taxed, bands)
    slip.deductions = sum((i.amount for i in items if i.kind == "deduction"), Decimal(0))
    slip.net = slip.gross - slip.tax - slip.pension - slip.deductions
    if slip.net < 0:
        fail(f"The deductions of {slip.user.display_name} are more than the salary.")
    slip.save()


class SlipSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="user.display_name", read_only=True)
    items = serializers.SerializerMethodField()

    class Meta:
        model = Payslip
        fields = "__all__"

    def get_items(self, obj):
        return [{"id": i.pk, "kind": i.kind, "name": i.name, "amount": i.amount, "taxable": i.taxable} for i in obj.items.all()]


class PayrollViewSet(BaseViewSet):
    queryset = Payroll.objects.select_related("prepared_by", "approved_by")
    serializer_class = auto_serializer(Payroll, read_only_fields=["status", "prepared_by", "approved_by", "paid_on"])
    read_roles, write_roles = SALARY, {Role.ACCOUNTANT}
    action_roles = {"approve": {Role.PRINCIPAL}}
    http_method_names = ["get", "post", "delete"]

    def check_write(self, obj=None, data=None):
        if obj and obj.status != "draft":
            fail("This payroll is already approved.")

    def retrieve(self, request, *args, **kwargs):
        run = self.get_object()
        slips = run.slips.select_related("user").prefetch_related("items")
        total = {k: slips.aggregate(s=Sum(k))["s"] or 0 for k in ("gross", "tax", "pension", "employer_pension", "deductions", "net")}
        return Response({**self.get_serializer(run).data, "slips": SlipSerializer(slips, many=True).data, "total": total})

    @transaction.atomic
    def perform_create(self, serializer):
        month = serializer.validated_data["month"].replace(day=1)
        if Payroll.objects.filter(month=month).exists():
            fail("The payroll of this month already exists.")
        if month > timezone.localdate():
            fail("This month has not started yet.")
        bands, school = list(TaxBand.objects.all()), School.get()
        if not bands:
            fail("Add the income tax table first.")
        people = StaffProfile.objects.filter(user__is_active=True, basic_salary__gt=0).select_related("user").prefetch_related("salary_items")
        if not people:
            fail("No staff member has a salary yet. Enter salaries in the staff directory.")
        run = serializer.save(month=month, prepared_by=self.request.user)
        for p in people:
            slip = Payslip.objects.create(payroll=run, user=p.user, basic=p.basic_salary)
            PayslipItem.objects.bulk_create([PayslipItem(slip=slip, kind=i.kind, name=i.name, amount=i.amount, taxable=i.taxable) for i in p.salary_items.all()])
            compute_slip(slip, bands, school)
        audit(self.request, "payroll_create", run, after={"staff": len(people)})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def item(self, request, pk=None):
        """Add or remove one line on one payslip while the payroll is a draft."""
        run = Payroll.objects.select_for_update().get(pk=self.get_object().pk)
        self.check_write(obj=run)
        slip = get_object_or_404(run.slips, pk=request.data.get("slip"))
        if request.data.get("remove"):
            get_object_or_404(slip.items, pk=request.data["remove"]).delete()
        else:
            checked = SalaryItemSerializer(data=request.data)
            checked.is_valid(raise_exception=True)
            PayslipItem.objects.create(slip=slip, **checked.validated_data)
        compute_slip(slip, list(TaxBand.objects.all()), School.get())
        audit(request, "payslip_change", run, after={k: v for k, v in request.data.items()}, summary=f"{slip.user.display_name}, {run}")
        return Response(SlipSerializer(slip).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def approve(self, request, pk=None):
        run = Payroll.objects.select_for_update().get(pk=self.get_object().pk)
        self.check_write(obj=run)
        if run.prepared_by_id == request.user.pk:
            raise PermissionDenied("Another person must approve the payroll you prepared.")
        run.status, run.approved_by = "approved", request.user
        run.save()
        audit(request, "payroll_approve", run)
        return Response(self.get_serializer(run).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def pay(self, request, pk=None):
        """Mark as paid, and write the cost into Expenses so nothing is typed twice."""
        from finance.models import Category, Entry

        run = Payroll.objects.select_for_update().get(pk=self.get_object().pk)
        if run.status != "approved":
            fail("The principal must approve this payroll first.")
        run.status, run.paid_on = "paid", timezone.localdate()
        run.save()
        sums = run.slips.aggregate(g=Sum("gross"), e=Sum("employer_pension"))
        category, _ = Category.objects.get_or_create(kind="expense", name="Salaries")
        Entry.objects.create(category=category, title=f"Salaries, {run}", amount=sums["g"] + sums["e"], date=run.paid_on, recorded_by=request.user, note="From payroll, with the employer's pension share")
        notify([s.user for s in run.slips.select_related("user")], f"Salary of {run} is paid", "Open your payslip.", "/payslips")
        audit(request, "payroll_pay", run, after={"amount": sums["g"] + sums["e"]})
        return Response(self.get_serializer(run).data)


@api_view(["GET"])
def my_payslips(request):
    slips = Payslip.objects.filter(user=request.user).exclude(payroll__status="draft").select_related("payroll", "user").prefetch_related("items").order_by("-payroll__month")
    return Response([{**SlipSerializer(s).data, "month": s.payroll.month, "status": s.payroll.get_status_display()} for s in slips])


@api_view(["GET"])
def payslip_pdf(request, pk):
    from assessment.pdf import GRID, SHADE, WIDTH, P, _build, facts, heading, signatures
    from finance.receipts import birr

    slip = get_object_or_404(Payslip.objects.select_related("payroll", "user"), pk=pk)
    if not request.user.has_role(*SALARY) and (slip.user_id != request.user.pk or slip.payroll.status == "draft"):
        raise PermissionDenied("You can only open your own payslips.")
    profile = getattr(slip.user, "staff_profile", None)
    story = heading(School.get(), f"Payslip, {slip.payroll}")
    story.append(facts([("Name", slip.user.display_name, "Staff number", slip.user.staff_no), ("Position", profile and profile.designation, "Department", profile and profile.department)]))
    rows = [[P("Earnings", "head"), P("Birr", "headc"), P("Deductions", "head"), P("Birr", "headc")]]
    left = [("Basic salary", slip.basic), *[(i.name, i.amount) for i in slip.items.all() if i.kind == "allowance"]]
    right = [("Income tax", slip.tax), ("Pension, own share", slip.pension), *[(i.name, i.amount) for i in slip.items.all() if i.kind == "deduction"]]
    for n in range(max(len(left), len(right))):
        a, b = left[n] if n < len(left) else ("", None), right[n] if n < len(right) else ("", None)
        rows.append([P(a[0]), P(birr(a[1]) if a[1] is not None else "", "num"), P(b[0]), P(birr(b[1]) if b[1] is not None else "", "num")])
    rows.append([P("Gross", "bold"), P(birr(slip.gross), "numb"), P("Net pay", "bold"), P(birr(slip.net), "numb")])
    table = Table(rows, colWidths=[WIDTH * w for w in (0.32, 0.18, 0.32, 0.18)])
    table.setStyle(TableStyle([*GRID, ("BACKGROUND", (0, -1), (-1, -1), SHADE)]))
    story += [Spacer(1, 8), table, Spacer(1, 6), P(f"The school also pays {birr(slip.employer_pension)} Birr into the pension fund.", "small"), *signatures("Prepared by", "Received by")]
    response = HttpResponse(_build(story, "Payslip"), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="payslip-{slip.pk}.pdf"'
    return response
