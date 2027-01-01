from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from academics.models import GradeLevel, School, Section, Term
from accounts.api import OFFICE, STAFF, Pages, audit, fail, notify, require
from accounts.models import Role, Sequence, User
from accounts.tenancy import in_school
from assessment import pdf as cards
from network.views import my_schools
from operations import printing
from operations.models import Certificate
from students.access import teaches_section, visible_students

from . import papers as make
from .models import KINDS, STEPS, Approval, ApprovalPath, Signature

LABELS, STEP_NAMES = dict(KINDS), dict(STEPS)
NEEDS = {  # what the person chooses: class (or a whole grade), semester, teacher, student, certificate
    "class_list": ["class"], "mark_roster": ["class"], "exam_result": ["class", "term"], "exam_schedule": ["class", "term"], "exam_sheet": ["class", "term"], "mark_sheet": ["class", "term"],
    "timetable": ["class"], "teacher_timetable": ["teacher"], "report_cards": ["class"], "transcript": ["student"], "certificate": ["certificate"],
}
MARKS = {"mark_roster", "exam_result", "report_cards"}  # only the homeroom teacher and the office
OFFICIAL = {"mark_roster", "report_cards", "transcript", "certificate"}


def default_steps(kind, school):
    """Government schools also send the official papers to their education office."""
    if kind in ("exam_sheet", "mark_sheet", "teacher_timetable"):
        return []
    steps = ["principal"] if kind in ("class_list", "certificate") else ["director", "principal"]
    return [*steps, "office"] if school.ownership == "government" and school.area_id and kind in OFFICIAL else steps


def path_of(kind, school=None):
    row = ApprovalPath.objects.filter(kind=kind).first()
    return row.steps if row else default_steps(kind, school or School.get())


def sections_for(user, kind, p):
    """The chosen class, or every class of a grade."""
    rows = Section.objects.select_related("year", "grade_level", "stream", "homeroom_teacher")
    if p.get("section"):
        rows = [get_object_or_404(rows, pk=p["section"])]
    elif p.get("grade"):
        grade = get_object_or_404(GradeLevel, pk=p["grade"])
        rows = list(rows.filter(grade_level=grade, year_id=p.get("year") or 0))
        if not rows:
            fail(f"{grade} has no sections in this year.")
    else:
        fail("Choose the class.")
    if not user.has_role(*OFFICE):
        for s in rows:
            if not user.has_role(Role.TEACHER) or not (s.homeroom_teacher_id == user.pk if kind in MARKS else teaches_section(user, s)):
                raise PermissionDenied("Only the homeroom teacher and the school office can open this." if kind in MARKS else "This is not one of your classes.")
    return rows


def build(user, kind, p):
    """(title, pdf) of a document this person may see."""
    require(user, STAFF)
    if kind not in NEEDS:
        fail("There is no such document.")
    for key in ("section", "grade", "year", "term", "teacher", "student", "certificate"):
        if p.get(key) not in (None, "") and not str(p[key]).isdigit():
            fail("Choose from the list.")
    if kind == "teacher_timetable":
        if str(p.get("teacher") or user.pk) != str(user.pk):
            require(user, OFFICE)
        from academics.models import AcademicYear

        teacher = get_object_or_404(User, pk=p.get("teacher") or user.pk)
        year = AcademicYear.objects.filter(pk=p["year"]).first() if p.get("year") else AcademicYear.objects.filter(status="active").first()
        if not year:
            fail("There is no active school year.")
        return f"{LABELS[kind]}, {teacher.display_name}", make.teacher_timetable(teacher, year)
    if kind == "transcript":
        require(user, OFFICE)
        student = get_object_or_404(visible_students(user), pk=p.get("student") or 0)
        return f"{LABELS[kind]}, {student.full_name}", cards.transcript(student)
    if kind == "certificate":
        require(user, OFFICE)
        row = get_object_or_404(Certificate.objects.select_related("student", "template"), pk=p.get("certificate") or 0)
        return f"{row.template.title}, {row.student.full_name}", printing.certificate(row)
    sections = sections_for(user, kind, p)
    who = str(sections[0]) if p.get("section") else f"{sections[0].grade_level}, all sections"
    title = f"{LABELS[kind]}, {who}, {sections[0].year}"
    if kind == "report_cards":
        rows = [e for s in sections for e in s.enrollments.filter(status__in=["active", "completed"], term_results__published=True).distinct().select_related("student", "section__grade_level", "year", "grade_level")]
        if not rows:
            fail("No results are published for this class yet.")
        return title, cards.report_cards(rows)
    if "term" in NEEDS[kind]:
        term = get_object_or_404(Term, pk=p.get("term") or 0, year=sections[0].year)
        return f"{title}, {term.name}", getattr(make, kind)(sections, term)
    return title, getattr(make, kind)(sections)


def as_pdf(content, name):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{name}.pdf"'
    return response


@api_view(["GET"])
def papers(request):
    """The documents this person can make, with the steps each of them goes through."""
    require(request.user, STAFF)
    office, teacher, school = request.user.has_role(*OFFICE), request.user.has_role(Role.TEACHER), School.get()
    if not office and not teacher:
        return Response([])
    rows = []
    for kind, label in KINDS:
        if not office and kind in ("transcript", "certificate"):
            continue
        rows.append({"id": kind, "name": label, "needs": NEEDS[kind], "steps": [STEP_NAMES[s] for s in path_of(kind, school)]})
    return Response(rows)


@api_view(["GET"])
def paper(request, kind):
    title, content = build(request.user, kind, request.query_params)
    audit(request, "print", entity="Document", summary=title)
    return as_pdf(content, kind.replace("_", "-"))


@api_view(["GET", "PUT"])
def steps(request):
    """Which steps each kind of document goes through. PUT {kind, steps: [...]} or {kind, steps: null} for the usual ones."""
    require(request.user, OFFICE if request.method == "GET" else {Role.ADMIN, Role.PRINCIPAL})
    school = School.get()
    if request.method == "PUT":
        kind, chosen = request.data.get("kind"), request.data.get("steps")
        if kind not in LABELS:
            fail("Choose the document.")
        before = path_of(kind, school)
        if chosen is None:
            ApprovalPath.objects.filter(kind=kind).delete()
        else:
            if not isinstance(chosen, list) or len(set(map(str, chosen))) != len(chosen) or any(s not in STEP_NAMES for s in chosen):
                fail("Choose the steps from the list, each of them once.")
            if "office" in chosen and not school.area_id:
                fail("Choose the school's place in School profile first. It decides which education office approves.")
            ApprovalPath.objects.update_or_create(kind=kind, defaults={"steps": [s for s, _ in STEPS if s in chosen]})
        audit(request, "approval_path", entity="ApprovalPath", before={"steps": before}, after={"steps": path_of(kind, school)}, summary=LABELS[kind])
    own = {p.kind for p in ApprovalPath.objects.all()}
    return Response({"steps": [{"id": a, "name": b} for a, b in STEPS], "government": school.ownership == "government", "office": bool(school.area_id),
                     "rows": [{"kind": k, "name": label, "steps": path_of(k, school), "changed": k in own} for k, label in KINDS], "can_edit": request.user.has_role(Role.ADMIN, Role.PRINCIPAL)})


# ---------- Approval ----------


def row_of(approval, user, full=False):
    now = approval.waits_for
    row = {
        "id": approval.pk, "number": approval.number, "kind": approval.kind, "kind_label": approval.get_kind_display(), "title": approval.title, "state": approval.state, "state_label": approval.get_state_display(),
        "school": approval.school.name, "sent_by": approval.sent_by.display_name, "sent_at": approval.sent_at, "done_at": approval.done_at, "note": approval.note,
        "waits_for": now and now["label"], "can_decide": may_decide(approval, user), "can_withdraw": approval.state == "waiting" and approval.sent_by_id == user.pk,
    }
    if full or approval.state == "rejected":
        signs = list(Signature.all_schools.filter(approval=approval).order_by("id"))  # an office looks from outside the school
        row["path"] = [{"label": s["label"], "sign": next(({"name": x.name, "approved": x.approved, "reason": x.reason, "at": x.at} for x in signs if x.step == s["step"]), None), "now": s == now} for s in approval.steps]
        row["reason"] = next((x.reason for x in signs if not x.approved), "")
    return row


def may_decide(approval, user):
    now = approval.waits_for
    if not now or approval.sent_by_id == user.pk:
        return False
    if now["step"] == "office":
        return user.has_role(Role.OFFICER)  # the list already holds only schools of the officer's area
    return user.school_id == approval.school_id and user.has_role(now["step"])


def deciders(approval):
    step = approval.waits_for["step"]
    if step != "office":
        return User.objects.filter(is_active=True, role_links__role=step).distinct()
    path = approval.school.area.path if approval.school.area_id else ""
    return [u for u in User.all_schools.filter(is_active=True, role_links__role=Role.OFFICER).exclude(area=None).select_related("area") if path.startswith(u.area.path)]


def tell_next(approval):
    if approval.waits_for:
        notify(deciders(approval), f"To approve: {approval.title}", f"{approval.number}, sent by {approval.sent_by.display_name}", f"/approvals?id={approval.pk}")


class ApprovalViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    pagination_class = Pages

    def get_queryset(self):
        """A school sees its own documents. An office sees only what a school of its area sent up to it."""
        user = self.request.user
        if user.school_id is None:
            if not user.has_role(Role.OFFICER):
                return Approval.all_schools.none()
            rows = Approval.all_schools.filter(school__in=my_schools(user))
            reached = [a.pk for a in rows.defer("pdf") if any(s["step"] == "office" for s in a.steps[:a.step + 1]) and a.state != "withdrawn"
                       and (a.state != "rejected" or a.steps[a.step]["step"] == "office")]
            rows = rows.filter(pk__in=reached)
        elif user.has_role(*OFFICE):
            rows = Approval.objects.all()
        elif user.has_role(*STAFF):
            rows = Approval.objects.filter(sent_by=user)
        else:
            return Approval.objects.none()
        return rows.select_related("school__area", "sent_by").defer("pdf").order_by("-id")

    def list(self, request):
        rows, p = self.get_queryset(), request.query_params
        if p.get("state") == "mine":
            rows = [a for a in rows.filter(state="waiting") if may_decide(a, request.user)]
        elif p.get("state"):
            rows = rows.filter(state=p["state"])
        if p.get("kind") and not isinstance(rows, list):
            rows = rows.filter(kind=p["kind"])
        page = self.paginate_queryset(rows)
        return self.get_paginated_response([row_of(a, request.user) for a in page])

    def retrieve(self, request, pk=None):
        return Response(row_of(self.get_object(), request.user, full=True))

    @transaction.atomic
    def create(self, request):
        """{kind, note, and the same choices as the document itself}"""
        user, data = request.user, request.data
        if user.school_id is None:
            raise PermissionDenied("Documents are sent by a school.")
        kind, school = data.get("kind"), School.get()
        params = {k: str(data[k]) for k in ("section", "grade", "year", "term", "teacher", "student", "certificate") if data.get(k)}
        title, content = build(user, kind, params)
        chosen = path_of(kind, school)
        if not chosen:
            fail("This kind of document needs no approval in your school.")
        if Approval.objects.filter(kind=kind, title=title[:200], state="waiting").exists():
            fail("This document is already waiting for approval.")
        # The sender does not approve their own work: a step that is the sender's own counts as done by sending.
        left = [s for s in chosen if s == "office" or not user.has_role(s)]
        approval = Approval.objects.create(
            number=f"{school.code}-D{Sequence.next('approval'):05d}", kind=kind, title=title[:200], params=params, steps=[{"step": s, "label": STEP_NAMES[s]} for s in chosen],
            pdf=content, note=str(data.get("note") or "")[:300], sent_by=user,
        )
        for s in chosen:
            if s not in left:
                Signature.objects.create(approval=approval, step=s, approved=True, name=user.display_name, by=user)
        self.move(approval)
        audit(request, "approval_send", approval, after={"steps": chosen})
        return Response(row_of(approval, user, full=True), status=201)

    @staticmethod
    def move(approval):
        """To the first step nobody signed yet, or to the end."""
        signed = {s.step for s in approval.signatures.all() if s.approved}
        approval.step = next((i for i, s in enumerate(approval.steps) if s["step"] not in signed), len(approval.steps))
        if approval.step == len(approval.steps):
            approval.state, approval.done_at = "approved", timezone.now()
            notify([approval.sent_by], f"Approved: {approval.title}", approval.number, f"/approvals?id={approval.pk}")
        approval.save(update_fields=["step", "state", "done_at"])
        tell_next(approval)

    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        """{approve: true} or {approve: false, reason}"""
        found = self.get_object()
        with in_school(found.school_id), transaction.atomic():
            approval = Approval.objects.select_for_update().get(pk=found.pk)
            if not may_decide(approval, request.user):
                raise PermissionDenied("This document does not wait for you.")
            good, reason = request.data.get("approve") is True, str(request.data.get("reason") or "").strip()[:300]
            if not good and not reason:
                fail("Write what must be corrected.")
            step = approval.waits_for["step"]
            Signature.objects.create(approval=approval, step=step, approved=good, name=request.user.display_name, reason=reason, by=request.user)
            if good:
                self.move(approval)
            else:
                approval.state, approval.done_at = "rejected", timezone.now()
                approval.save(update_fields=["state", "done_at"])
                notify([approval.sent_by], f"Sent back: {approval.title}", reason, f"/approvals?id={approval.pk}")
            audit(request, "approval_yes" if good else "approval_no", approval, reason=reason, summary=f"{approval}, {STEP_NAMES[step]}")
            return Response(row_of(approval, request.user, full=True))

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def withdraw(self, request, pk=None):
        approval = self.get_object()
        if approval.state != "waiting" or approval.sent_by_id != request.user.pk:
            fail("Only the sender can take back a document that still waits.")
        approval.state, approval.done_at = "withdrawn", timezone.now()
        approval.save(update_fields=["state", "done_at"])
        audit(request, "approval_withdraw", approval)
        return Response(row_of(approval, request.user, full=True))

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        approval = self.get_object()
        with in_school(approval.school_id):
            content = make.signed(approval, approval.school) if approval.state == "approved" else bytes(approval.pdf)
            audit(request, "approval_open", approval)
        return as_pdf(content, approval.number)
