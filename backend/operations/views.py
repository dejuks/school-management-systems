from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from academics.models import School, Section, Term
from accounts.api import OFFICE, STAFF, BaseViewSet, RolePermission, audit, fail, require
from accounts.crud import AutoSerializer, auto_serializer, crud
from accounts.models import Role, Sequence
from campuslife.views import family_enrollments
from connect.tell import Teller
from config.ethiopian import format_date
from students.access import visible_students
from students.models import Student

from . import printing
from .models import (
    Alumnus, Certificate, CertificateTemplate, Complaint, Hostel, Incident, IncidentType, Item, ItemCategory, Rider, Room, Route, StockIn,
    StockOut, Stay, Stop, Store, Supplier, Vehicle,
)

OPS = {Role.ADMIN, Role.PRINCIPAL, Role.REGISTRAR}
STOCK = {Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTANT}
DESK = OPS | {Role.RECEPTIONIST}
FAMILY = {Role.PARENT, Role.STUDENT}
VIEW = OPS | {Role.AUDITOR, Role.DIRECTOR}


# ---------- Transport ----------

VehicleViewSet = crud(Vehicle, read=VIEW, write=OPS)
RouteViewSet = crud(Route, read=VIEW, write=OPS, queryset=Route.objects.select_related("vehicle"))
StopViewSet = crud(Stop, read=VIEW, write=OPS, filters={"route": "route_id"})


class StudentRowSerializer(AutoSerializer):
    """Adds the student's number and class to any record that has a student."""

    def to_representation(self, obj):
        data = super().to_representation(obj)
        now = obj.student.enrollments.select_related("section__grade_level", "section__stream", "grade_level").order_by("-year__status", "-year__start_date")
        now = now.filter(year__status="active").first() or now.first()
        data["student_no"], data["class"] = obj.student.student_no, now and str(now.section or now.grade_level)
        return data


def student_rows(model_class, **meta):
    options = {"model": model_class, "fields": "__all__", **meta}
    return type(f"{model_class.__name__}Serializer", (StudentRowSerializer,), {"Meta": type("Meta", (), options)})


class RiderViewSet(crud(Rider, read=VIEW | FAMILY, write=OPS, serializer=student_rows(Rider), filters={"route": "stop__route_id"},
                        queryset=Rider.objects.select_related("student", "stop__route__vehicle"))):
    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        return qs if user.has_role(*VIEW) else qs.filter(student__in=family_enrollments(user).values("student"))

    def check_write(self, obj=None, data=None):
        stop = (data or {}).get("stop")
        if stop and stop.route.vehicle_id:
            others = Rider.objects.filter(stop__route__vehicle=stop.route.vehicle).exclude(pk=obj and obj.pk)
            if others.count() >= stop.route.vehicle.seats:
                fail(f"Every seat of {stop.route.vehicle} is taken.")


# ---------- Hostel ----------

HostelViewSet = crud(Hostel, read=VIEW, write=OPS)


class RoomSerializer(AutoSerializer):
    used = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Room
        fields = "__all__"


RoomViewSet = crud(Room, read=VIEW, write=OPS, serializer=RoomSerializer, unique=("hostel", "number"),
                   queryset=Room.objects.select_related("hostel").annotate(used=Count("stays", filter=Q(stays__end=None))))


class StayViewSet(crud(Stay, read=VIEW | FAMILY, write=OPS, serializer=student_rows(Stay), queryset=Stay.objects.select_related("student", "room__hostel"))):
    http_method_names = ["get", "post"]

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if not user.has_role(*VIEW):
            return qs.filter(student__in=family_enrollments(user).values("student"))
        return qs if self.request.query_params.get("all") or self.action != "list" else qs.filter(end=None)

    def check_write(self, obj=None, data=None):
        if not data:
            return
        room, student = Room.objects.select_for_update().get(pk=data["room"].pk), data["student"]
        if Stay.objects.filter(student=student, end=None).exists():
            fail(f"{student} already has a room. End that stay first.")
        if room.stays.filter(end=None).count() >= room.beds:
            fail(f"Every bed of {room} is taken.")
        if room.hostel.kind != "mixed" and room.hostel.kind != {"F": "girls", "M": "boys"}[student.sex]:
            fail(f"{room.hostel} is a hostel for {room.hostel.kind}.")

    @action(detail=True, methods=["post"])
    def leave(self, request, pk=None):
        stay = self.get_object()
        if stay.end:
            fail("This stay has already ended.")
        stay.end = timezone.localdate()
        stay.save()
        audit(request, "hostel_leave", stay, summary=f"{stay.student}, {stay.room}")
        return Response(self.get_serializer(stay).data)


# ---------- Inventory ----------

ItemCategoryViewSet = crud(ItemCategory, read=STAFF, write=STOCK)
StoreViewSet = crud(Store, read=STAFF, write=STOCK)
SupplierViewSet = crud(Supplier, read=STOCK | {Role.AUDITOR}, write=STOCK)


def in_stock(item, store=None):
    rule = {"store": store} if store else {}
    return (item.receipts.filter(**rule).aggregate(s=Sum("quantity"))["s"] or 0) - (item.issues.filter(returned_on=None, **rule).aggregate(s=Sum("quantity"))["s"] or 0)


class ItemSerializer(AutoSerializer):
    stock = serializers.SerializerMethodField()

    class Meta:
        model = Item
        fields = "__all__"

    def get_stock(self, obj):
        return in_stock(obj)


ItemViewSet = crud(Item, read=STAFF, write=STOCK, serializer=ItemSerializer)


class StockInViewSet(crud(StockIn, read=STOCK | {Role.AUDITOR}, write=STOCK)):
    def check_write(self, obj=None, data=None):
        if obj and data is None and in_stock(obj.item, obj.store) < obj.quantity:
            fail("Part of this stock is already given out, so it cannot be deleted.")

    http_method_names = ["get", "post", "delete"]


class StockOutViewSet(crud(StockOut, read=STOCK | {Role.AUDITOR}, write=STOCK)):
    http_method_names = ["get", "post"]

    def check_write(self, obj=None, data=None):
        if data:
            item = Item.objects.select_for_update().get(pk=data["item"].pk)
            left = in_stock(item, data["store"])
            if data["quantity"] > left:
                fail(f"Only {left} {item.unit} of {item} left in {data['store']}.")

    @action(detail=True, methods=["post"])
    def give_back(self, request, pk=None):
        row = self.get_object()
        if row.returned_on:
            fail("This item is already returned.")
        row.returned_on = timezone.localdate()
        row.save()
        audit(request, "item_return", row)
        return Response(self.get_serializer(row).data)


# ---------- Behaviour, complaints, alumni ----------

IncidentTypeViewSet = crud(IncidentType, read=STAFF, write={Role.PRINCIPAL, Role.DIRECTOR, Role.ADMIN})
ComplaintViewSet = crud(Complaint, read=DESK | {Role.AUDITOR}, write=DESK, filters={"status": "status"})


class IncidentViewSet(crud(Incident, read=STAFF | FAMILY, write={Role.TEACHER, Role.DIRECTOR, Role.PRINCIPAL}, serializer=student_rows(Incident),
                           queryset=Incident.objects.select_related("student", "type", "recorded_by"), filters={"student": "student_id"})):
    http_method_names = ["get", "post", "delete"]

    def get_queryset(self):
        return super().get_queryset().filter(student__in=visible_students(self.request.user))

    @transaction.atomic
    def perform_create(self, serializer):
        student = serializer.validated_data["student"]
        if not visible_students(self.request.user).filter(pk=student.pk).exists():
            raise PermissionDenied("This student is not in your classes.")
        incident = serializer.save(recorded_by=self.request.user)
        audit(self.request, "incident_add", incident)
        Teller(self.request.user).family("behaviour", student, f"{student.first_name}: {incident.type}", incident.note, "/behaviour", student_too=False, title=str(incident.type))

    def check_write(self, obj=None, data=None):
        if obj and obj.recorded_by_id != self.request.user.pk and not self.request.user.has_role(Role.PRINCIPAL, Role.DIRECTOR):
            raise PermissionDenied("Only the person who recorded this can delete it.")


@api_view(["GET"])
def behaviour_totals(request):
    require(request.user, STAFF)
    rows = Incident.objects.filter(student__in=visible_students(request.user)).values("student").annotate(points=Sum("type__points"), n=Count("id")).order_by("-points")
    people = Student.objects.in_bulk([r["student"] for r in rows])
    return Response([{"id": r["student"], "name": people[r["student"]].full_name, "student_no": people[r["student"]].student_no, "points": r["points"], "records": r["n"]} for r in rows])


class AlumnusSerializer(StudentRowSerializer):
    class Meta:
        model = Alumnus
        fields = "__all__"
        read_only_fields = ["student"]


class AlumnusViewSet(crud(Alumnus, read=VIEW | DESK, write=DESK, serializer=AlumnusSerializer, queryset=Alumnus.objects.select_related("student"), search=("student__first_name", "student__father_name", "occupation"))):
    http_method_names = ["get", "patch"]

    def get_queryset(self):
        # Graduates appear here by themselves.
        new = Student.objects.filter(status="graduated", alumnus=None)
        Alumnus.objects.bulk_create([Alumnus(student=s) for s in new], ignore_conflicts=True)
        return super().get_queryset()


# ---------- Certificates and cards ----------

CertificateTemplateViewSet = crud(CertificateTemplate, read=VIEW, write=OPS)
FIELDS = ["name", "student_no", "sex", "birth_date", "mother", "grade", "section", "year", "average", "decision", "status", "date", "school"]


def fill(text, student):
    now = student.enrollments.select_related("section__grade_level", "section__stream", "grade_level", "year").order_by("-year__start_date")
    now = now.filter(year__status="active").first() or now.first()
    result = None
    for e in student.enrollments.order_by("-year__start_date"):
        result = getattr(e, "annual_result", None)
        if result and result.state != "calculated":
            break
        result = None
    school = School.get()
    values = {
        "name": student.full_name, "student_no": student.student_no, "sex": student.get_sex_display(), "birth_date": format_date(student.birth_date, school.calendar),
        "mother": student.mother_name, "grade": now and now.grade_level, "section": now and now.section, "year": now and now.year,
        "average": result and result.average, "decision": result and result.get_decision_display(), "status": student.get_status_display(),
        "date": format_date(timezone.localdate(), school.calendar), "school": school.name,
    }
    for key in FIELDS:
        text = text.replace("{" + key + "}", str(values[key]) if values[key] not in (None, "") else "—")
    return text


class CertificateViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Certificate.objects.select_related("student", "template", "issued_by")
    serializer_class = student_rows(Certificate)
    permission_classes = [RolePermission]
    read_roles = VIEW

    def roles_for_write(self):
        return OPS

    @transaction.atomic
    def create(self, request):
        template = get_object_or_404(CertificateTemplate, pk=request.data.get("template"))
        student = get_object_or_404(Student, pk=request.data.get("student"))
        row = Certificate.objects.create(number=f"CERT-{Sequence.next('certificate'):05d}", template=template, student=student, text=fill(template.text, student), issued_on=timezone.localdate(), issued_by=request.user)
        audit(request, "certificate_issue", row, summary=f"{row.number}: {template.name}, {student}")
        return Response(self.get_serializer(row).data, status=201)

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        row = self.get_object()
        return pdf(printing.certificate(row), row.number)


def pdf(content, name):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{name}.pdf"'
    return response


@api_view(["GET"])
def id_cards(request):
    """?section= for a class, ?student= for one student, ?staff=1 for all staff."""
    require(request.user, OPS)
    p = request.query_params
    if p.get("staff"):
        from hr.views import staff_users

        people = [printing.staff_card(u) for u in staff_users().select_related("staff_profile__designation")]
    else:
        from students.models import Enrollment

        rows = Enrollment.objects.filter(year__status="active", status="active").select_related("student", "section__grade_level", "section__stream", "grade_level", "year")
        rows = rows.filter(student_id=p["student"]) if p.get("student") else rows.filter(section_id=p.get("section") or 0)
        people = [printing.student_card(e) for e in rows]
    if not people:
        fail("There is nobody to print.")
    audit(request, "id_cards", entity="IdCard", summary=f"{len(people)} cards")
    return pdf(printing.cards(people), "id-cards")


@api_view(["GET"])
def admit_cards(request):
    require(request.user, OPS | {Role.DIRECTOR})
    section = get_object_or_404(Section, pk=request.query_params.get("section"))
    term = get_object_or_404(Term, pk=request.query_params.get("term"), year=section.year)
    content = printing.admit_cards(section, term)
    audit(request, "admit_cards", section, summary=f"{section}, {term.name}")
    return pdf(content, "admit-cards")
