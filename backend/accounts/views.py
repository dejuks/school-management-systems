from datetime import timedelta

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .api import OFFICE, STAFF, BaseViewSet, Pages, RolePermission, audit, client_ip, fail, temp_password
from .models import AuditLog, LoginEvent, Notification, Role, User, UserRole
from .tenancy import UNSET, in_school

MAX_FAILED = 5
LOCK_MINUTES = 15


def user_payload(user):
    from network.views import logo_url

    school = user.school
    return {
        "school": school and {"id": school.id, "name": school.name, "code": school.code, "logo": logo_url(school), "levels": school.levels_label, "theme": school.theme},
        "area": user.area.full_name if user.area_id else None,
        "theme": user.theme or (school.theme if school else "indigo"),
        "own_theme": user.theme,
        "id": user.id,
        "username": user.username,
        "name": user.display_name,
        "roles": sorted(user.role_set),
        "language": user.language,
        "must_change_password": user.must_change_password,
        "unread": user.notifications.filter(read=False).count(),
        "chat": user.received_messages.filter(read=False).count(),
    }


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"ok": True})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        with in_school(UNSET):  # nobody is signed in yet, so accounts of every school are searched
            return self.sign_in(request)

    def sign_in(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        account = User.objects.filter(username__iexact=username).first()
        now = timezone.now()
        if account and account.locked_until and account.locked_until > now:
            fail(f"Too many wrong passwords. Try again after {LOCK_MINUTES} minutes, or ask the administrator.")
        user = authenticate(request, username=account.username if account else username, password=password)
        LoginEvent.objects.create(
            username=username[:150],
            success=bool(user),
            ip=client_ip(request),
            device=request.META.get("HTTP_USER_AGENT", "")[:255],
        )
        if not user:
            if account:
                account.failed_logins += 1
                if account.failed_logins >= MAX_FAILED:
                    account.failed_logins = 0
                    account.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                account.save(update_fields=["failed_logins", "locked_until"])
            fail("The username or password is not correct.")
        if user.school_id and not user.school.active:
            fail("This school is closed in the system. Ask the education office.")
        user.failed_logins, user.locked_until = 0, None
        user.save(update_fields=["failed_logins", "locked_until"])
        login(request, user)
        return Response(user_payload(user))


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response({"ok": True})


@api_view(["GET", "PATCH"])
def me(request):
    if request.method == "PATCH":
        from academics.models import School

        if "language" in request.data:
            if request.data["language"] not in ("en", "am", "om"):
                fail("Choose English, Amharic or Afaan Oromo.")
            request.user.language = request.data["language"]
        if "theme" in request.data:
            if request.data["theme"] not in ("", *dict(School.THEMES)):
                fail("Choose a colour theme from the list.")
            request.user.theme = request.data["theme"]
        request.user.save(update_fields=["language", "theme"])
    return Response(user_payload(request.user))


@api_view(["POST"])
def change_password(request):
    user = request.user
    if not user.check_password(request.data.get("current", "")):
        fail("Your current password is not correct.")
    new = request.data.get("new", "")
    validate_password(new, user)
    user.set_password(new)
    user.must_change_password = False
    user.save()
    update_session_auth_hash(request, user)
    audit(request, "password_change", user)
    return Response({"ok": True})


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.ListField(child=serializers.ChoiceField(choices=Role.choices), write_only=True)
    name = serializers.CharField(source="display_name", read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "name", "email", "phone", "staff_no",
            "roles", "is_active", "last_login",
        ]
        read_only_fields = ["last_login", "is_active"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["roles"] = sorted(obj.role_set)
        return data

    def validate_roles(self, roles):
        if not roles:
            raise serializers.ValidationError("Choose at least one role.")
        if {Role.PLATFORM, Role.OFFICER} & set(roles):
            raise serializers.ValidationError("A school cannot give this role.")
        return roles

    def validate_username(self, value):
        # Usernames are shared by all schools, because there is one sign-in page.
        if User.all_schools.filter(username__iexact=value).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("This username is already used, maybe in another school. Add your school code, for example selam.boku.")
        return value

    def _set_roles(self, user, roles):
        user.role_links.exclude(role__in=roles).delete()
        for role in roles:
            UserRole.objects.get_or_create(user=user, role=role)
        user.__dict__.pop("_role_set", None)
        getattr(user, "_prefetched_objects_cache", {}).clear()

    def create(self, data):
        roles = data.pop("roles")
        self.password = temp_password()
        user = User(**data, must_change_password=True)
        user.set_password(self.password)
        user.save()
        self._set_roles(user, roles)
        return user

    def update(self, user, data):
        roles = data.pop("roles", None)
        user = super().update(user, data)
        if roles is not None:
            self._set_roles(user, roles)
        return user


def end_sessions(user):
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        if session.get_decoded().get("_auth_user_id") == str(user.pk):
            session.delete()


class UserViewSet(BaseViewSet):
    queryset = User.objects.prefetch_related("role_links").order_by("first_name", "username")
    serializer_class = UserSerializer
    read_roles = OFFICE
    write_roles = {Role.ADMIN}
    pagination_class = Pages
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        qs = super().get_queryset()
        role, q = self.request.query_params.get("role"), self.request.query_params.get("q")
        if self.action == "list":
            qs = qs.exclude(password__startswith="!")  # people without a login are not accounts
        if role:
            qs = qs.filter(role_links__role=role)
        if q:
            qs = qs.filter(
                Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(phone__icontains=q)
            )
        return qs

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        audit(request, "user_create", user, after={"username": user.username, "roles": sorted(user.role_set)})
        return Response({**serializer.data, "temporary_password": serializer.password}, status=201)

    @transaction.atomic
    def perform_update(self, serializer):
        user = serializer.instance
        before = {"roles": sorted(user.role_set)}
        roles = serializer.validated_data.get("roles")
        if user == self.request.user and roles is not None and Role.ADMIN not in roles:
            fail("You cannot remove your own administrator role.")
        user = serializer.save()
        audit(self.request, "user_update", user, before=before, after={"roles": sorted(user.role_set)})

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        user = self.get_object()
        password = temp_password()
        user.set_password(password)
        user.must_change_password, user.locked_until, user.failed_logins = True, None, 0
        user.save()
        end_sessions(user)
        audit(request, "password_reset", user)
        return Response({"temporary_password": password})

    @action(detail=True, methods=["post"], url_path="set-active")
    def set_active(self, request, pk=None):
        user = self.get_object()
        if user == request.user:
            fail("You cannot deactivate your own account.")
        user.is_active = bool(request.data.get("active"))
        user.save(update_fields=["is_active"])
        if not user.is_active:
            end_sessions(user)
        audit(request, "user_activate" if user.is_active else "user_deactivate", user)
        return Response({"is_active": user.is_active})


class AuditSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        exclude = ["actor"]

    def get_actor_name(self, obj):
        return obj.actor.display_name if obj.actor else "Public form"


class AuditViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = AuditLog.objects.select_related("actor")
    serializer_class = AuditSerializer
    permission_classes = [RolePermission]
    read_roles = {Role.ADMIN, Role.PRINCIPAL, Role.AUDITOR}
    pagination_class = Pages

    def roles_for_write(self):
        return set()

    def get_queryset(self):
        qs, params = super().get_queryset(), self.request.query_params
        if params.get("action"):
            qs = qs.filter(action=params["action"])
        if params.get("q"):
            qs = qs.filter(Q(summary__icontains=params["q"]) | Q(actor__username__icontains=params["q"]))
        return qs


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        exclude = ["user"]


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = Pages

    def get_queryset(self):
        return self.request.user.notifications.all()

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        request.user.notifications.filter(read=False).update(read=True)
        return Response({"ok": True})


@api_view(["GET"])
def dashboard(request):
    from academics.models import AcademicYear, TeachingAssignment, Section
    from assessment.models import MarkCorrection, MarkSheet
    from attendance.models import AttendanceRecord
    from students.models import Application, Enrollment

    user = request.user
    year = AcademicYear.objects.filter(status="active").first()
    data = {"year": year and {"id": year.id, "name": year.name}, "tasks": [], "stats": []}
    if not year:
        return Response(data)

    if user.has_role(*OFFICE):
        active = Enrollment.objects.filter(year=year, status="active")
        today = AttendanceRecord.objects.filter(date=timezone.localdate(), enrollment__year=year)
        marked = today.count()
        present = today.filter(status__in=["present", "late", "activity"]).count()
        data["stats"] = [
            {"label": "Active students", "value": active.count()},
            {"label": "Girls", "value": active.filter(student__sex="F").count()},
            {"label": "Boys", "value": active.filter(student__sex="M").count()},
            {"label": "Sections", "value": Section.objects.filter(year=year).count()},
            {"label": "Present today", "value": f"{round(present * 100 / marked)}%" if marked else "Not marked"},
        ]
        data["by_grade"] = list(
            active.values(name=F("grade_level__name"))
            .annotate(girls=Count("id", filter=Q(student__sex="F")), boys=Count("id", filter=Q(student__sex="M")))
            .order_by("grade_level__order")
        )
        data["sheets"] = {
            row["state"]: row["n"]
            for row in MarkSheet.objects.filter(term__year=year, term__status="open").values("state").annotate(n=Count("id"))
        }

    cards, overview = [], []

    def task(count, text, link):
        if count:
            data["tasks"].append({"count": count, "text": text, "link": link})

    from paperwork.models import Approval
    from paperwork.views import may_decide
    from students.registration import open_duties

    if user.has_role(*STAFF):
        task(sum(may_decide(a, user) for a in Approval.objects.filter(state="waiting").defer("pdf")), "documents to approve", "/approvals?state=mine")
    duties = open_duties(user) if user.has_role(Role.TEACHER) else []
    for duty in duties:
        task(duty.grades.count(), f"grades to register until {duty.period.closes:%d %b}", "/students/new")

    from campuslife.models import Event
    from campuslife.views import desk_tasks, for_audience
    from finance import services as fees
    from finance.models import Adjustment, Discount, Invoice, Payment
    from finance.views import READ as FINANCE, money_summary

    now = timezone.localdate()
    data["events"] = [
        {"id": e.id, "title": e.title, "start": e.start, "end": e.end, "kind": e.kind}
        for e in for_audience(Event.objects.filter(end__gte=now), user)[:5]
    ]
    from campuslife.models import Book, Enquiry, Loan
    from connect.models import ChatMessage
    from hr.models import LeaveRequest, StaffAttendance
    from hr.views import staff_users

    data["chat"] = ChatMessage.objects.filter(recipient=user, read=False).count()
    if user.has_role(*FINANCE):
        bills = Invoice.objects.filter(plan__year=year, cancelled=False)
        states = bills.aggregate(unpaid=Count("id", filter=Q(balance__gt=0, paid=0)), part=Count("id", filter=Q(balance__gt=0, paid__gt=0)), paid=Count("id", filter=Q(balance__lte=0)))
        cards.append(["Fees waiting for payment", states["unpaid"] + states["part"], sum(states.values()), "/fees?tab=invoices&state=open", "fees"])
        overview.append(["Fees", [["Unpaid", states["unpaid"], sum(states.values())], ["Partly paid", states["part"], sum(states.values())], ["Paid", states["paid"], sum(states.values())]]])
    if user.has_role("admin", "principal", "auditor"):
        staff = staff_users().count()
        month = LeaveRequest.objects.filter(start__lte=now, end__gte=now.replace(day=1))
        for kind, label in (("user", "Staff leave approved this month"), ("student", "Student leave approved this month")):
            mine = month.exclude(**{kind: None})
            cards.append([label, mine.filter(status="approved").count(), mine.count(), f"/leave?kind={'staff' if kind == 'user' else 'student'}", "leave"])
        cards.append(["Staff present today", StaffAttendance.objects.filter(date=now, status__in=["present", "late", "half_day"]).count(), staff, "/staff-attendance", "staff"])
        names = dict(Role.choices)
        data["people"] = [{"label": names[r["role"]], "value": r["n"], "role": r["role"]} for r in UserRole.objects.filter(user__in=User.objects.filter(is_active=True)).exclude(role__in=["parent", "student"]).values("role").annotate(n=Count("id")).order_by("role")]
    if user.has_role(*OFFICE):
        total = Enrollment.objects.filter(year=year, status="active").count()
        day = dict(AttendanceRecord.objects.filter(date=now, enrollment__year=year).values_list("status").annotate(n=Count("id")).order_by())
        cards.append(["Students present today", sum(day.get(s, 0) for s in AttendanceRecord.ATTENDED), total, "/attendance", "students"])
        overview.append(["Student attendance today", [[label, day.get(k, 0), total] for k, label in AttendanceRecord.STATUS if k != "activity"]])
    if user.has_role("admin", "principal", "registrar", "receptionist"):
        asked = dict(Enquiry.objects.values_list("status").annotate(n=Count("id")).order_by())
        count = sum(asked.values())
        cards.append(["Enquiries that applied", asked.get("applied", 0), count, "/front-office", "enquiry"])
        overview.append(["Admission enquiries", [[label, asked.get(k, 0), count] for k, label in (("open", "Open"), ("applied", "Applied"), ("closed", "Closed"))]])
    if user.has_role("admin", "principal", "librarian"):
        copies, out = Book.objects.aggregate(s=Sum("copies"))["s"] or 0, Loan.objects.filter(returned_on=None)
        overview.append(["Library", [["On loan", out.count(), copies], ["Overdue", out.filter(due_on__lt=now).count(), out.count()], ["Available", copies - out.count(), copies]]])
    data["cards"] = [dict(zip(("label", "value", "total", "link", "icon"), c)) for c in cards]
    data["overview"] = [{"title": t, "rows": [dict(zip(("label", "value", "total"), r)) for r in rows]} for t, rows in overview]
    if user.has_role("principal"):
        task(LeaveRequest.objects.filter(status="pending").exclude(user=None).exclude(user=user).count(), "staff leave requests", "/leave?kind=staff")
    for count, text, link in desk_tasks(user):
        task(count, text, link)
    if user.has_role(*FINANCE):
        good = Payment.objects.filter(reversed=False).order_by()
        open_bills = Invoice.objects.filter(balance__gt=0).order_by()
        first = (now.replace(day=1) - timedelta(days=150)).replace(day=1)
        data["finance"] = {
            "today": fees.total(good.filter(paid_on=now)), "month": fees.total(good.filter(paid_on__gte=now.replace(day=1))),
            "unpaid": fees.total(open_bills, "balance"), "overdue": fees.total(open_bills.filter(due_date__lt=now), "balance"),
            "months": money_summary(first, now)["months"],
        }
    if user.has_role("accountant"):
        task(Invoice.objects.filter(balance__gt=0, due_date__lt=now).count(), "overdue invoices", "/fees?tab=invoices&state=overdue")
    if user.has_role("principal"):
        task(Discount.objects.filter(status="pending").count(), "discounts to approve", "/fees?tab=discounts")
        task(Adjustment.objects.filter(status="pending").count(), "invoice adjustments to approve", "/fees?tab=adjustments")
    if user.has_role("registrar", "principal"):
        task(Application.objects.filter(status__in=["submitted", "under_review", "assessment"]).count(),
             "applications waiting for a decision", "/admissions")
        task(Application.objects.filter(status="offered").count(), "accepted applicants to enroll", "/admissions?status=offered")
        task(Enrollment.objects.filter(year=year, status="active", section=None).count(),
             "students without a section", "/students?unplaced=1")
    if user.has_role("principal", "director"):
        sheets = MarkSheet.objects.filter(term__year=year)
        task(sheets.filter(state="submitted").count(), "mark sheets to review", "/marks?state=submitted")
        task(sheets.filter(state="reviewed").count(), "mark sheets to approve", "/marks?state=reviewed")
        task(MarkCorrection.objects.filter(status="pending").count(), "mark correction requests", "/corrections")
    if user.has_role("teacher"):
        mine = TeachingAssignment.objects.filter(teacher=user, section__year=year)
        data["classes"] = [
            {"id": a.id, "section": a.section.label, "section_id": a.section_id, "subject": a.curriculum.subject.name}
            for a in mine.select_related("section__grade_level", "section__stream", "curriculum__subject")
        ]
        task(MarkSheet.objects.filter(assignment__in=mine, state="draft", term__status="open").count(),
             "mark sheets to complete", "/marks")
    return Response(data)
