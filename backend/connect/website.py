"""The public website of each school: what visitors see, and the design the school makes itself.

A design is plain data that `clean` checks field by field. The pages show it as text, never as HTML.
"""
import re
from urllib.parse import urlsplit

from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from academics.models import GradeLevel, School
from accounts.api import audit, fail, require
from accounts.models import Role
from campuslife.models import Event
from network.views import logo_url, school_numbers

from .models import WebPage, WebPost, Website

WEB = {Role.ADMIN, Role.PRINCIPAL}
LOOKS, HEADERS, HEROES, TONES = ("modern", "formal", "friendly"), ("light", "dark", "centre"), ("photo", "split", "plain"), ("plain", "tint", "dark")
NUMBERS = ("students", "teachers", "sections", "founded")
SOCIAL = {"facebook": ("facebook.com", "fb.com"), "telegram": ("t.me", "telegram.me"), "youtube": ("youtube.com", "youtu.be"), "tiktok": ("tiktok.com",), "instagram": ("instagram.com",)}
# What each section can hold, besides its title, tone and whether it is shown.
BLOCKS = {
    "text": ("text", "image", "side"), "principal": ("name", "text", "image"), "cards": ("items",), "numbers": ("show",), "levels": ("text",), "news": ("count",), "events": (), "gallery": ("count",),
    "people": ("people",), "buttons": ("buttons",), "admission": ("text",), "faq": ("items",), "contact": ("text", "map"),
}


def default_design(school):
    """What a school starts with. Nothing here is invented: only what the school already filled in."""
    return {
        "look": "modern", "theme": "", "header": "light", "notice": "",
        "hero": {"style": "photo", "title": school.name, "text": school.motto, "image": None, "button": "Apply for a place"},
        "blocks": [{"id": kind, "type": kind, "title": title, "tone": tone, "on": True, **extra} for kind, title, tone, extra in (
            ("levels", "What we teach", "plain", {"text": ""}), ("news", "News", "tint", {"count": 6}), ("events", "Coming up", "plain", {}),
            ("gallery", "Pictures", "plain", {"count": 12}), ("admission", "Join our school", "dark", {"text": ""}), ("contact", "Where we are", "plain", {"text": "", "map": True}))],
        "links": {},
    }


def words(value, size):
    return str(value or "").replace("\x00", "").strip()[:size]


def one_of(value, choices):
    return value if value in choices else choices[0]


def whole(value, low, high):
    try:
        return min(high, max(low, int(value)))
    except (TypeError, ValueError):
        return low


def link(name, value):
    value = words(value, 200)
    if not value:
        return ""
    if "://" not in value:
        value = "https://" + value
    parts = urlsplit(value)
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    if parts.scheme != "https" or host not in SOCIAL[name] or parts.username:
        fail(f"The {name.capitalize()} link must start with https://{SOCIAL[name][0]}/")
    return value


def web_address(value):
    """A link to another website, or to a page of this system."""
    value = words(value, 300)
    if not value:
        return ""
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    if "://" not in value and not re.match(r"[a-z]+:", value, re.IGNORECASE):
        value = "https://" + value
    try:
        parts = urlsplit(value)
    except ValueError:
        parts = None
    if not parts or parts.scheme not in ("https", "http") or "." not in (parts.hostname or "") or parts.username or re.search(r"[\s\\]", value):
        fail("The address of a button must be a web address such as https://example.com")
    return value


def clean(data, school):
    """Only known fields, with known values and sizes. Pictures must be this school's own."""
    if not isinstance(data, dict):
        fail("The design could not be read.")
    pictures = set(WebPost.objects.exclude(image="").values_list("pk", flat=True))
    picture = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v in pictures else None
    hero = data.get("hero") if isinstance(data.get("hero"), dict) else {}
    links = data.get("links") if isinstance(data.get("links"), dict) else {}
    rows = data.get("blocks") if isinstance(data.get("blocks"), list) else []
    if len(rows) > 30:
        fail("A website has at most 30 sections.")
    blocks, seen = [], set()
    for row in rows:
        kind = row.get("type") if isinstance(row, dict) else None
        if kind not in BLOCKS:
            fail("There is a section that the system does not know.")
        key = words(row.get("id"), 20)
        if not re.fullmatch(r"[a-z0-9-]{1,20}", key) or key in seen:
            key = next(f"{kind}-{n}" for n in range(1, 99) if f"{kind}-{n}" not in seen)
        seen.add(key)
        block = {"id": key, "type": kind, "title": words(row.get("title"), 120), "tone": one_of(row.get("tone"), TONES), "on": row.get("on") is not False}
        for field in BLOCKS[kind]:
            value = row.get(field)
            if field == "items":
                items = [{"title": words(i.get("title"), 160), "text": words(i.get("text"), 1000)} for i in (value if isinstance(value, list) else [])[:12] if isinstance(i, dict)]
                block[field] = [i for i in items if i["title"] or i["text"]]
            elif field == "people":
                found = [{"name": words(i.get("name"), 120), "role": words(i.get("role"), 120), "image": picture(i.get("image"))} for i in (value if isinstance(value, list) else [])[:24] if isinstance(i, dict)]
                block[field] = [i for i in found if i["name"]]
            elif field == "buttons":
                found = [{"title": words(i.get("title"), 60), "url": web_address(i.get("url"))} for i in (value if isinstance(value, list) else [])[:8] if isinstance(i, dict)]
                block[field] = [i for i in found if i["title"] and i["url"]]
            elif field == "show":
                block[field] = [n for n in NUMBERS if isinstance(value, list) and n in value]
            elif field == "image":
                block[field] = picture(value)
            elif field == "side":
                block[field] = one_of(value, ("right", "left"))
            elif field == "count":
                block[field] = whole(value, 1, 24)
            elif field == "map":
                block[field] = value is not False
            else:
                block[field] = words(value, 120 if field == "name" else 5000)
        blocks.append(block)
    return {
        "look": one_of(data.get("look"), LOOKS), "theme": data.get("theme") if data.get("theme") in dict(School.THEMES) else "", "header": one_of(data.get("header"), HEADERS), "notice": words(data.get("notice"), 200),
        "hero": {"style": one_of(hero.get("style"), HEROES), "title": words(hero.get("title"), 120) or school.name, "text": words(hero.get("text"), 400), "image": picture(hero.get("image")), "button": words(hero.get("button"), 40)},
        "blocks": blocks, "links": {k: v for k in SOCIAL if (v := link(k, links.get(k)))},
    }


def address_of(school):
    """Kebele, woreda, zone and region. What is written twice shows once."""
    parts = [p.strip() for field in (school.kebele, school.woreda, school.zone, school.region) for p in field.split(",") if p.strip()]
    return ", ".join(dict.fromkeys(parts))


def site_of():
    return Website.objects.get_or_create()[0]


def is_open():
    return Website.objects.filter(on=True, allowed=True).exists()


def edits(user):
    """Someone who may see the website before visitors do: this school's administrator or principal."""
    return user.is_authenticated and user.school_id == School.get().pk and user.has_role(*WEB)


def check_open(request):
    if not is_open() and not edits(request.user):
        raise Http404


# ---------- For visitors ----------


@api_view(["GET"])
@permission_classes([AllowAny])
def public_site(request):
    """?preview=1 gives the draft to the people who make it."""
    school, mine = School.get(), edits(request.user)
    site = Website.objects.first() or Website()
    shown = site.on and site.allowed
    preview = mine and request.query_params.get("preview") == "1"
    if not shown and not mine:
        # The name only, so that the page can say what is closed.
        return Response({"closed": True, "school": {"name": school.name, "code": school.code, "theme": school.theme, "logo": logo_url(school)}, "open": school.accept_applications})
    design = (site.draft or site.live if preview else site.live) or default_design(school)
    posts = WebPost.objects.filter(published=True, date__lte=timezone.localdate())
    row = lambda p: {"id": p.pk, "title": p.title, "text": p.text, "date": p.date, "image": bool(p.image)}
    events = Event.objects.filter(audience="all", end__gte=timezone.localdate())[:6]
    # Counts of people are public only when the school chose to show them.
    wanted = {n for b in design["blocks"] if b["type"] == "numbers" and (b["on"] or preview) for n in b["show"]}
    if preview:
        wanted = set(NUMBERS)
    counts = school_numbers([school])[school.pk] if wanted - {"founded"} else {}
    numbers = {n: school.founded if n == "founded" else counts.get(n) for n in NUMBERS if n in wanted}
    banner = posts.filter(kind="banner").exclude(image="").first()
    return Response({
        "closed": False, "off": not shown, "design": design, "numbers": numbers, "banner": banner and banner.pk,
        "school": {"name": school.name, "code": school.code, "logo": logo_url(school), "theme": school.theme, "levels": school.levels_label, "latitude": school.latitude, "longitude": school.longitude, "motto": school.motto, "phone": school.phone, "email": school.email, "calendar": school.calendar,
                   "address": address_of(school)},
        "open": school.accept_applications, "menu": list(WebPage.objects.filter(published=True, in_menu=True).values("title", "slug")), "levels": list(GradeLevel.objects.values_list("name", flat=True)),
        "news": [row(p) for p in posts.filter(kind__in=["news", "event"])[:24]], "gallery": [row(p) for p in posts.filter(kind="gallery")[:24]],
        "events": [{"id": e.pk, "title": e.title, "start": e.start} for e in events],
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def public_page(request, slug):
    check_open(request)
    page = get_object_or_404(WebPage, slug=slug, published=True)
    return Response({"title": page.title, "text": page.text})


@api_view(["GET"])
@permission_classes([AllowAny])
def public_image(request, pk):
    post = get_object_or_404(WebPost.all_schools.exclude(image=""), pk=pk, published=True, school__active=True)
    inside = request.user.is_authenticated and request.user.school_id == post.school_id
    if not inside and not Website.all_schools.filter(school=post.school_id, on=True, allowed=True).exists():
        raise Http404
    try:
        response = FileResponse(post.image.open("rb"), content_type="image/png" if post.image.name.endswith(".png") else "image/jpeg")
    except FileNotFoundError:
        raise Http404
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- For the school ----------


def state(site):
    school = School.get()
    draft = site.draft or site.live or default_design(school)
    return {"on": site.on, "allowed": site.allowed, "draft": draft, "changed": bool(site.draft) and site.draft != site.live, "published_at": site.published_at, "start": default_design(school),
            "pictures": [{"id": p.pk, "title": p.title} for p in WebPost.objects.exclude(image="").filter(published=True)]}


@api_view(["GET", "PUT"])
def design(request):
    """PUT {design} saves the draft. Visitors see it after publishing."""
    require(request.user, WEB)
    site = site_of()
    if request.method == "PUT":
        site.draft = clean(request.data.get("design"), School.get())
        site.save(update_fields=["draft"])
        audit(request, "website_save", site, summary="Draft of the website")
    return Response(state(site))


@api_view(["POST"])
@transaction.atomic
def publish(request):
    require(request.user, WEB)
    site = site_of()
    # Checked again: a picture may be gone since the draft was saved.
    site.live = site.draft = clean(site.draft or site.live or default_design(School.get()), School.get())
    site.published_at = timezone.now()
    site.save()
    audit(request, "website_publish", site, summary="Design of the website")
    return Response(state(site))


@api_view(["POST"])
def switch(request):
    """{on: true | false}"""
    require(request.user, WEB)
    site = site_of()
    on = request.data.get("on") is True
    if on and not site.allowed:
        fail("The platform administrator closed this website. Ask them to allow it again.")
    site.on = on
    site.save(update_fields=["on"])
    audit(request, "website_on" if on else "website_off", site, summary="Public website")
    return Response(state(site))
