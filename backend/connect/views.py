import json
import sqlite3
import tempfile
import threading
import urllib.request
import uuid
from pathlib import Path

from django.conf import settings
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import close_old_connections, connection, transaction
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
from accounts.api import STAFF, BaseViewSet, Pages, RolePermission, audit, fail, require
from accounts.crud import AutoSerializer, auto_serializer, crud
from accounts.models import Role, User
from campuslife.models import Event
from students.models import Enrollment, StudentGuardian

from .models import ChatMessage, OutMessage, Task, WebPage, WebPost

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


def ready(channel):
    return bool(settings.EMAIL_HOST) if channel == "email" else bool(settings.SMS_URL)


def deliver(message):
    if message.channel == "email":
        send_mail(message.subject, message.text, settings.DEFAULT_FROM_EMAIL, [message.to])
        return
    body = {k: v.replace("{to}", message.to).replace("{text}", message.text).replace("{sender}", settings.SMS_SENDER) for k, v in settings.SMS_BODY.items()}
    request = urllib.request.Request(settings.SMS_URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.SMS_TOKEN}"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        if answer.status >= 300:
            raise RuntimeError(f"The SMS provider answered {answer.status}")


def send_batch(batch):
    for message in OutMessage.objects.filter(batch=batch, status="queued").order_by("id"):
        try:
            deliver(message)
            message.status = "sent"
        except Exception as error:  # one bad number must not stop the others
            message.status, message.error = "failed", str(error)[:300]
        message.save(update_fields=["status", "error"])


def _in_background(batch):
    close_old_connections()
    try:
        send_batch(batch)
    finally:
        connection.close()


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
        """With `preview` it only counts. Otherwise the messages are queued and sent in the background."""
        data = request.data
        channel, text, subject = data.get("channel"), str(data.get("text", "")).strip(), str(data.get("subject", "")).strip()[:160]
        if channel not in ("email", "sms"):
            fail("Choose email or SMS.")
        to = {}
        for name, email, phone in audience(data):
            address = email if channel == "email" else phone
            if address:
                to[address] = name
        per = 160 if text.isascii() else 70
        parts = 1 if channel == "email" else max(1, -(-len(text) // per))
        if data.get("preview"):
            return Response({"people": len(to), "parts": parts, "ready": ready(channel)})
        if not text or (channel == "email" and not subject):
            fail("Write the message." if not text else "Write the subject.")
        if not ready(channel):
            fail("Email is not connected. Fill EMAIL_HOST in backend/.env." if channel == "email" else "SMS is not connected. Fill SMS_URL and SMS_TOKEN in backend/.env with your SMS provider's details.")
        if not to:
            fail("Nobody in this group has " + ("an email address." if channel == "email" else "a phone number."))
        batch = uuid.uuid4().hex
        with transaction.atomic():
            OutMessage.objects.bulk_create([OutMessage(batch=batch, channel=channel, name=n[:160], to=a, subject=subject, text=text, sent_by=request.user) for a, n in to.items()])
            audit(request, f"send_{channel}", entity="OutMessage", summary=f"{len(to)} people: {subject or text[:80]}")
        threading.Thread(target=_in_background, args=(batch,), daemon=True).start()
        return Response({"people": len(to)}, status=201)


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
