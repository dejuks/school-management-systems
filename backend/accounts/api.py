"""Shared API building blocks: roles, auditing, base viewset, errors."""
import csv
import datetime
import decimal
import ipaddress
import secrets

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.forms.models import model_to_dict
from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler

from .models import AuditLog, Notification, Role

STAFF = {Role.ADMIN, Role.PRINCIPAL, Role.DIRECTOR, Role.REGISTRAR, Role.TEACHER, Role.AUDITOR,
         Role.ACCOUNTANT, Role.RECEPTIONIST, Role.LIBRARIAN}
OFFICE = {Role.ADMIN, Role.PRINCIPAL, Role.DIRECTOR, Role.REGISTRAR, Role.AUDITOR}
ACADEMIC = {Role.PRINCIPAL, Role.DIRECTOR}
CONFIG = {Role.ADMIN, Role.PRINCIPAL, Role.DIRECTOR}
REGISTRY = {Role.REGISTRAR, Role.PRINCIPAL}  # student records; in the registration period also teachers with a duty (students/registration.py)


def require(user, roles, message="Your role does not allow this action."):
    if not user.has_role(*roles):
        raise PermissionDenied(message)


def client_ip(request):
    """Next.js runs on the same machine and passes the visitor's address on."""
    if request is None:  # a daily job, not a person
        return None
    address = request.META.get("REMOTE_ADDR") or None
    if address in ("127.0.0.1", "::1"):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[-1].strip().removeprefix("::ffff:")
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            pass
    return address


def _json(value):
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime.date, datetime.datetime, datetime.time)):
        return value.isoformat()
    return str(value)


def snapshot(obj):
    return _json(model_to_dict(obj))


def audit(request, action, obj=None, before=None, after=None, reason="", summary="", entity=""):
    user = getattr(request, "user", None)
    AuditLog.objects.create(
        actor=user if user and user.is_authenticated else None,
        action=action,
        entity=entity or (obj._meta.object_name if obj is not None else ""),
        entity_id=str(obj.pk) if obj is not None else "",
        summary=(summary or (str(obj) if obj is not None else ""))[:300],
        before=_json(before),
        after=_json(after),
        reason=reason or "",
        ip=client_ip(request),
    )


def notify(users, title, body="", link=""):
    Notification.objects.bulk_create(
        [Notification(user=u, title=title[:160], body=body, link=link) for u in {u.pk: u for u in users if u}.values()]
    )


def temp_password():
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(10))


class RolePermission(BasePermission):
    def has_permission(self, request, view):
        roles = view.read_roles if request.method in ("GET", "HEAD", "OPTIONS") else view.roles_for_write()
        return request.user.is_authenticated and request.user.has_role(*roles)


class Pages(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 500


class BaseViewSet(viewsets.ModelViewSet):
    """CRUD with role checks, `?field=` filters and an audit entry for every write."""

    permission_classes = [RolePermission]
    read_roles = STAFF
    write_roles = CONFIG
    action_roles = {}
    filters = {}
    pagination_class = None
    # Fields that must be unique together, counting empty values as equal (databases usually do not).
    unique_fields = ()

    def roles_for_write(self):
        return self.action_roles.get(self.action, self.write_roles)

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "list":
            for param, field in self.filters.items():
                value = self.request.query_params.get(param)
                if value not in (None, ""):
                    if field.endswith("_id") and not value.isdigit():
                        raise ValidationError({param: "Must be a number."})
                    qs = qs.filter(**{field: value})
        return qs

    def check_write(self, obj=None, data=None):
        """Hook: raise if this record may not change (for example, a closed year)."""

    def check_unique(self, serializer):
        for rule in serializer.Meta.model._meta.constraints:
            fields = list(getattr(rule, "fields", ()))
            if "school" in fields and not getattr(rule, "condition", None):
                data, obj = serializer.validated_data, serializer.instance
                others = [f for f in fields if f != "school"]
                wanted = {f: data.get(f, getattr(obj, f, None)) for f in others}
                if set(others) & set(data) and serializer.Meta.model.objects.filter(**wanted).exclude(pk=getattr(obj, "pk", None)).exists():
                    raise ValidationError({others[0]: "This is already used in your school."})
        if not self.unique_fields:
            return
        data, obj = serializer.validated_data, serializer.instance
        wanted = {f: data[f] if f in data else getattr(obj, f, None) for f in self.unique_fields}
        same = serializer.Meta.model.objects.filter(**{(f if v is not None else f"{f}__isnull"): (v if v is not None else True) for f, v in wanted.items()})
        if same.exclude(pk=getattr(obj, "pk", None)).exists():
            fail("A record with the same details already exists.")

    @transaction.atomic
    def perform_create(self, serializer):
        self.check_write(data=serializer.validated_data)
        self.check_unique(serializer)
        obj = serializer.save()
        audit(self.request, "create", obj, after=snapshot(obj))

    @transaction.atomic
    def perform_update(self, serializer):
        self.check_write(obj=serializer.instance, data=serializer.validated_data)
        self.check_unique(serializer)
        before = snapshot(serializer.instance)
        obj = serializer.save()
        audit(self.request, "update", obj, before=before, after=snapshot(obj))

    @transaction.atomic
    def perform_destroy(self, instance):
        self.check_write(obj=instance)
        audit(self.request, "delete", instance, before=snapshot(instance))
        instance.delete()


def exception_handler(exc, context):
    if isinstance(exc, ProtectedError):
        return Response(
            {"detail": "This record is already used by other records, so it cannot be deleted."},
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, IntegrityError):
        return Response({"detail": "A record with the same details already exists."}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError({"detail": " ".join(exc.messages)})
    return drf_handler(exc, context)


def fail(message):
    raise ValidationError({"detail": message})


def csv_response(filename, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")  # lets Excel read Amharic text
    writer = csv.writer(response)
    for row in rows:
        # A leading = + - @ would run as a formula in Excel.
        writer.writerow(
            ["'" + c if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else ("" if c is None else c) for c in row]
        )
    return response
