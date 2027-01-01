import datetime
import re
import sqlite3
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from academics.models import School
from network.views import logo_url
from accounts.api import STAFF, Pages, RolePermission, audit, fail, require, snapshot
from accounts.crud import AutoSerializer, auto_serializer, crud
from accounts.models import Role, User
from campuslife.models import Event
from students.models import Enrollment, StudentGuardian

from . import phone
from .jobs import finish
from .models import ChatMessage, MessageRule, OutMessage, SmsSender, Task, WebPage, WebPost
from .phone import number
from .tell import EVENTS, default_rule, fill, parts, rules
from .tell import parts as count_parts

SENDERS = {Role.ADMIN, Role.PRINCIPAL, Role.REGISTRAR}
WEB = {Role.ADMIN, Role.PRINCIPAL}


# ---------- Chat: staff with staff, and staff with parents. Students have no chat. ----------


def contacts(user):
    people = User.objects.filter(is_active=True).exclude(pk=user.pk)
    staff = Q(role_links__role__in=STAFF)
    if user.has_role(Role.PRINCIPAL, Role.DIRECTOR, Role.REGISTRAR, Role.ADMIN):
        rule = staff | Q(role_links__role=Role.PARENT)
    elif user.has_role(*STAFF):
        rule = staff
        if user.has_role(Role.TEACHER):
            mine = Enrollment.objects.filter(status="active").filter(Q(section__assignments__teacher=user) | Q(section__homeroom_teacher=user))
            rule |= Q(guardian__student_links__in=StudentGuardian.objects.filter(portal_access=True, student__in=mine.values("student")))
    elif user.has_role(Role.PARENT):
        sections = Enrollment.objects.filter(status="active", student__guardian_links__guardian__user=user, student__guardian_links__portal_access=True).values("section")
        rule = Q(assignments__section__in=sections) | Q(homerooms__in=sections) | Q(role_links__role__in=[Role.PRINCIPAL, Role.REGISTRAR, Role.DIRECTOR])
    else:
        return User.objects.none()
    return people.filter(rule).distinct().order_by("first_name", "last_name")


@api_view(["GET", "POST"])
def chat(request):
    """GET: people, or ?with=<id> for one conversation. POST {to, text}."""
    user = request.user
    if not user.has_role(*STAFF, Role.PARENT):
        return Response({"detail": "Chat is for staff and parents."}, status=403)
    if request.method == "POST":
        other = get_object_or_404(contacts(user), pk=request.data.get("to"))
        text = str(request.data.get("text", "")).strip()
        if not text or len(text) > 2000:
            fail("Write a message of at most 2000 letters.")
        ChatMessage.objects.create(sender=user, recipient=other, text=text)
        return Response({"ok": True}, status=201)
    if request.query_params.get("with"):
        other = get_object_or_404(User, pk=request.query_params["with"])
        rows = ChatMessage.objects.filter(Q(sender=user, recipient=other) | Q(sender=other, recipient=user))
        rows.filter(recipient=user, read=False).update(read=True)
        last = list(rows.order_by("-id")[:200])[::-1]
        return Response({"name": other.display_name, "can_write": contacts(user).filter(pk=other.pk).exists(), "messages": [{"id": m.pk, "mine": m.sender_id == user.pk, "text": m.text, "at": m.at} for m in last]})
    unread = dict(ChatMessage.objects.filter(recipient=user, read=False).values_list("sender").annotate(n=Count("id")).order_by())
    last = {}
    for a, b, n in ChatMessage.objects.filter(Q(sender=user) | Q(recipient=user)).values_list("sender", "recipient").annotate(n=Max("id")).order_by():
        other = b if a == user.pk else a
        last[other] = max(n, last.get(other, 0))
    people = {u.pk: u for u in contacts(user).prefetch_related("role_links")} | {u.pk: u for u in User.objects.filter(pk__in=last).prefetch_related("role_links")}
    return Response([{"id": u.pk, "name": u.display_name, "role": ", ".join(r.get_role_display() for r in u.role_links.all()), "unread": unread.get(u.pk, 0), "last": last.get(u.pk, 0)}
                     for u in sorted(people.values(), key=lambda u: (-last.get(u.pk, 0), u.display_name))])


# ---------- To-do list ----------


class TaskViewSet(crud(Task, read=STAFF | {Role.PARENT, Role.STUDENT}, write=STAFF | {Role.PARENT, Role.STUDENT})):
    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        serializer.save()

    def perform_destroy(self, instance):
        instance.delete()


# ---------- Email and SMS ----------


def sms_sender():
    return SmsSender.objects.get_or_create(defaults={"way": "provider" if settings.SMS_URL else "off"})[0]


def ready(channel):
    return bool(settings.EMAIL_HOST) if channel == "email" else phone.ready(sms_sender())


def audience(data):
    """[(name, email, phone)] for staff, or for the guardians of everyone, a grade or a section."""
    if data.get("audience") == "staff":
        people = User.objects.filter(is_active=True, role_links__role__in=STAFF).distinct()
        return [(u.display_name, u.email, u.phone) for u in people]
    rows = Enrollment.objects.filter(status="active", year__status="active")
    if data.get("audience") == "section":
        rows = rows.filter(section_id=data.get("section") or 0)
    elif data.get("audience") == "grade":
        rows = rows.filter(grade_level_id=data.get("grade_level") or 0)
    elif data.get("audience") != "families":
        fail("Choose who receives the message.")
    links = StudentGuardian.objects.filter(student__in=rows.values("student"), portal_access=True).select_related("guardian")
    return list({l.guardian_id: (l.guardian.full_name, l.guardian.email, l.guardian.phone) for l in links}.values())


class OutMessageViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = OutMessage.objects.select_related("sent_by")
    serializer_class = auto_serializer(OutMessage)
    permission_classes = [RolePermission]
    read_roles = SENDERS | {Role.AUDITOR}
    pagination_class = Pages

    def roles_for_write(self):
        return SENDERS

    @action(detail=False, methods=["get"])
    def channels(self, request):
        return Response({"email": ready("email"), "sms": ready("sms")})

    def create(self, request):
        """With `preview` it only counts. Otherwise the messages are queued, and the messenger program sends them."""
        data = request.data
        channel, text, subject = data.get("channel"), str(data.get("text", "")).strip(), str(data.get("subject", "")).strip()[:160]
        if channel not in ("email", "sms"):
            fail("Choose email or SMS.")
        to = {}
        for name, email, mobile in audience(data):
            address = email if channel == "email" else number(mobile)
            if address:
                to[address] = name
        text = text[:1000]
        parts = 1 if channel == "email" else count_parts(text)
        if data.get("preview"):
            return Response({"people": len(to), "parts": parts, "ready": ready(channel)})
        if not text or (channel == "email" and not subject):
            fail("Write the message." if not text else "Write the subject.")
        if not ready(channel):
            fail("Email is not connected. Fill EMAIL_HOST in backend/.env." if channel == "email" else "SMS is not connected. Connect the school's phone first.")
        if not to:
            fail("Nobody in this group has " + ("an email address." if channel == "email" else "a phone number."))
        batch = uuid.uuid4().hex
        with transaction.atomic():
            OutMessage.objects.bulk_create([OutMessage(batch=batch, channel=channel, name=n[:160], to=a, subject=subject, text=text, sent_by=request.user) for a, n in to.items()])
            audit(request, f"send_{channel}", entity="OutMessage", summary=f"{len(to)} people: {subject or text[:80]}")
        return Response({"people": len(to)}, status=201)


# ---------- What parents are told, and the phone that sends it ----------


class SenderSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=120, trim_whitespace=False)
    has_password = serializers.SerializerMethodField()

    class Meta:
        model = SmsSender
        fields = ["way", "address", "username", "password", "has_password", "sim", "pause", "daily_limit", "from_hour", "to_hour", "both_parents"]
        extra_kwargs = {"pause": {"min_value": 2, "max_value": 300}, "daily_limit": {"min_value": 1, "max_value": 5000}, "from_hour": {"max_value": 23}, "to_hour": {"min_value": 1, "max_value": 24},
                        "sim": {"min_value": 1, "max_value": 3}}

    def get_has_password(self, obj):
        return bool(obj.password)

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f))
        if get("way") == "provider" and not settings.SMS_URL:
            fail("No SMS company is set up on this server. SMS_URL in backend/.env is empty.")
        if get("way") == "phone":
            try:
                data["address"] = phone.check_address(get("address"))
            except ValueError as error:
                raise serializers.ValidationError({"address": str(error)})
            if not settings.PHONE_ON_NETWORK:
                fail("This server is not in the school, so it cannot reach a phone on the school's network. Choose the phone over the internet.")
        if get("way") in ("phone", "cloud") and not get("username"):
            raise serializers.ValidationError({"username": "Write the user name the app shows."})
        moved = (get("way"), data.get("address", self.instance.address)) != (self.instance.way, self.instance.address)
        if moved and get("way") in ("phone", "cloud") and not data.get("password"):
            # The saved password is never handed to a new address.
            raise serializers.ValidationError({"password": "Write the password the app shows."})
        if not data.get("password"):
            data.pop("password", None)
        if get("from_hour") >= get("to_hour"):
            raise serializers.ValidationError({"to_hour": "The evening hour comes after the morning hour."})
        return data


@api_view(["GET", "PUT"])
def sender_settings(request):
    require(request.user, SENDERS if request.method == "GET" else WEB)
    sender = sms_sender()
    if request.method == "PUT":
        form = SenderSerializer(sender, data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        sender = form.save(error="", retry_at=None)
        audit(request, "sms_sender", sender, after={"way": sender.way, "address": sender.address, "username": sender.username})
    today = OutMessage.objects.filter(channel="sms", sent_at__date=timezone.localdate()).count()
    return Response({**SenderSerializer(sender).data, "ready": phone.ready(sender), "provider": bool(settings.SMS_URL), "on_network": settings.PHONE_ON_NETWORK,
                     "running": bool(sender.last_seen and (timezone.now() - sender.last_seen).total_seconds() < 90), "error": sender.error,
                     "waiting": OutMessage.objects.filter(channel="sms", status="queued").count(), "sent_today": today})


@api_view(["POST"])
def sender_test(request):
    """One SMS at once, so that a mistake in the address or the password shows here."""
    require(request.user, WEB)
    sender, to = sms_sender(), phone.number(request.data.get("to"))
    if not phone.ready(sender):
        fail("Save the phone's details first.")
    if not to:
        fail("Write a phone number such as 0911223344.")
    if OutMessage.objects.filter(event="test", at__gt=timezone.now() - datetime.timedelta(minutes=1)).count() >= 3:
        fail("Wait a minute before the next test.")
    message = OutMessage.objects.create(batch=uuid.uuid4().hex, channel="sms", event="test", name="Test", to=to, text=f"{School.get().name}: this is a test message.", status="sending", sent_by=request.user)
    try:
        status, remote_id = phone.send(sender, to, message.text)
    except (phone.Unreachable, phone.Refused, ValueError) as error:
        finish(message, "failed", str(error))
        return Response({"ok": False, "message": str(error)})
    finish(message, status, remote_id=remote_id)
    SmsSender.objects.filter(pk=sender.pk).update(error="", retry_at=None)
    return Response({"ok": True, "message": "The phone took the message. Check that it arrives." if status == "phone" else "The SMS company took the message."})


@api_view(["GET", "PUT"])
def message_rules(request):
    """GET: every event with the school's choice. PUT {event, app, sms, email, days, everyone, text}."""
    require(request.user, SENDERS if request.method == "GET" else WEB)
    if request.method == "PUT":
        event = request.data.get("event")
        if event not in EVENTS:
            fail("Choose the event.")
        rule = MessageRule.objects.filter(event=event).first() or default_rule(event)
        before = snapshot(rule)
        for field in ("app", "sms", "email", "everyone"):
            if field in request.data:
                setattr(rule, field, request.data[field] is True)
        if EVENTS[event][2] and "days" in request.data:
            try:
                rule.days = int(request.data["days"])
            except (TypeError, ValueError):
                rule.days = -1
            if not 0 <= rule.days <= 60:
                fail("The number of days is between 0 and 60.")
        if "text" in request.data:
            text = str(request.data["text"] or "").strip()[:480]
            rule.text = "" if text == EVENTS[event][5] else text
        rule.save()
        audit(request, "message_rule", rule, before=before, after=snapshot(rule), summary=EVENTS[event][0])
    saved, example = rules(), {"school": School.get().name, "student": "Hana", "class": "Grade 7 A", "number": "0001", "status": "absent", "date": "12/01/2027", "fee": "Monthly fee, Tir 2019", "amount": "1500.00",
                               "exam": "Final exam", "list": "Mathematics 12/01 08:30, English 13/01 08:30", "term": "Semester 1", "average": "87.5", "rank": "4", "result": "Promoted", "title": "Parents' meeting", "note": "At 9 in the school hall."}
    rows = []
    for event, (label, when, days, everyone, _, text) in EVENTS.items():
        rule = saved[event]
        sample = fill(rule.text or text, example)
        rows.append({"event": event, "label": label, "when": when, "days_label": days and days[1], "everyone_label": everyone, "app": rule.app, "sms": rule.sms, "email": rule.email, "days": rule.days,
                     "everyone": rule.everyone, "text": rule.text or text, "words": re.findall(r"\{(\w+)\}", text), "sample": sample, "parts": parts(sample)})
    return Response({"rules": rows, "sms": ready("sms"), "email": ready("email"), "can_edit": request.user.has_role(*WEB)})


# ---------- Public website ----------

WebPageViewSet = crud(WebPage, read=WEB, write=WEB)


class WebPostSerializer(AutoSerializer):
    has_image = serializers.SerializerMethodField()

    class Meta:
        model = WebPost
        exclude = ["image"]

    def get_has_image(self, obj):
        return bool(obj.image)


class WebPostViewSet(crud(WebPost, read=WEB, write=WEB, serializer=WebPostSerializer, filters={"kind": "kind"})):
    http_method_names = ["get", "post", "delete"]

    @transaction.atomic
    def perform_create(self, serializer):
        upload, extra = self.request.FILES.get("image"), {}
        if upload:
            head = upload.read(4)
            upload.seek(0)
            if not (head.startswith(b"\xff\xd8\xff") or head == b"\x89PNG") or upload.size > 5 * 1024 * 1024:
                fail("The picture must be a JPG or PNG file, up to 5 MB.")
            upload.name = "picture" + (".png" if head == b"\x89PNG" else ".jpg")
            extra["image"] = upload
        elif serializer.validated_data["kind"] in ("gallery", "banner"):
            fail("Choose a picture.")
        audit(self.request, "web_post_add", serializer.save(**extra))


@api_view(["GET"])
@permission_classes([AllowAny])
def public_site(request):
    school = School.get()
    posts = WebPost.objects.filter(published=True, date__lte=timezone.localdate())
    row = lambda p: {"id": p.pk, "title": p.title, "text": p.text, "date": p.date, "image": bool(p.image)}
    events = Event.objects.filter(audience="all", end__gte=timezone.localdate())[:6]
    return Response({
        "school": {"name": school.name, "code": school.code, "logo": logo_url(school), "theme": school.theme, "levels": school.levels_label, "latitude": school.latitude, "longitude": school.longitude, "motto": school.motto, "phone": school.phone, "email": school.email, "calendar": school.calendar, "address": ", ".join(p for p in (school.kebele, school.woreda, school.zone, school.region) if p)},
        "open": school.accept_applications, "menu": list(WebPage.objects.filter(published=True, in_menu=True).values("title", "slug")),
        "banner": [row(p) for p in posts.filter(kind="banner")[:1]], "news": [row(p) for p in posts.filter(kind__in=["news", "event"])[:12]], "gallery": [row(p) for p in posts.filter(kind="gallery")[:24]],
        "events": [{"id": e.pk, "title": e.title, "start": e.start} for e in events],
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def public_page(request, slug):
    page = get_object_or_404(WebPage, slug=slug, published=True)
    return Response({"title": page.title, "text": page.text})


@api_view(["GET"])
@permission_classes([AllowAny])
def public_image(request, pk):
    post = get_object_or_404(WebPost.all_schools.exclude(image=""), pk=pk, published=True, school__active=True)
    response = FileResponse(post.image.open("rb"), content_type="image/png" if post.image.name.endswith(".png") else "image/jpeg")
    response["Cache-Control"] = "public, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- Backup ----------


@api_view(["GET"])
def backup(request):
    """The whole database, so every school: only for the platform."""
    require(request.user, {Role.PLATFORM})
    database = settings.DATABASES["default"]
    if "sqlite" not in database["ENGINE"]:
        fail("This system uses PostgreSQL. Make the backup on the server with pg_dump.")
    target = Path(tempfile.mkdtemp()) / "backup.sqlite3"
    source, copy = sqlite3.connect(database["NAME"]), sqlite3.connect(target)
    with copy:
        source.backup(copy)  # safe while people are working
    source.close()
    copy.close()
    audit(request, "backup", entity="Database", summary="Backup downloaded")
    handle = open(target, "rb")
    return FileResponse(handle, as_attachment=True, filename=f"school-backup-{timezone.localdate()}.sqlite3")
