from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from academics.models import AcademicYear, GradeLevel, Section, Term
from academics.views import YearScoped, ensure_open, model_serializer, ro
from accounts.api import ACADEMIC, OFFICE, STAFF, audit, csv_response, fail, notify, require, snapshot
from accounts.models import Role
from attendance.views import attendance_counts
from connect.tell import Teller
from finance.services import bill_registration
from students.access import family_users, sees_unpublished, visible_enrollments, visible_students
from students.models import Enrollment
from students.services import enroll, find_section, log_event

from . import engine, pdf
from .models import (
    AnnualResult, Assessment, AssessmentType, ExamSlot, Mark, MarkCorrection, MarkSheet, PromotionRule, SubjectResult,
    TermResult,
)


def parse_mark(status, value, assessment, who):
    """Validate one mark. Returns (status, score)."""
    if status in ("absent", "exempt"):
        return status, None
    if status != "scored":
        fail(f"{who}: choose scored, absent or exempt.")
    try:
        value = Decimal(str(value))
        if not value.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        fail(f"{who}: the mark for {assessment.name} is not a number.")
    if value < 0 or value > assessment.max_mark:
        fail(f"{who}: {assessment.name} must be between 0 and {assessment.max_mark.normalize():f}.")
    if value != value.quantize(Decimal("0.01")):
        fail(f"{who}: use at most two decimals.")
    return "scored", value


# ---------- Assessment plan, promotion rules, exam timetable ----------


class AssessmentTypeViewSet(YearScoped):
    queryset = AssessmentType.objects.select_related("grade_level", "subject", "year")
    serializer_class = model_serializer(AssessmentType, grade_name=ro("grade_level.name"), subject_name=ro("subject.name"))
    filters = {"year": "year_id"}

    def check_write(self, obj=None, data=None):
        super().check_write(obj, data)
        if data is None:
            return
        get = lambda f: data[f] if f in data else getattr(obj, f, None)
        others = AssessmentType.objects.filter(year=get("year"), grade_level=get("grade_level"), subject=get("subject"))
        if obj:
            others = others.exclude(pk=obj.pk)
        if sum(t.weight for t in others) + get("weight") > 100:
            fail("The weights of this plan cannot add up to more than 100%.")


class PromotionRuleViewSet(YearScoped):
    unique_fields = ("year", "grade_level")
    queryset = PromotionRule.objects.select_related("grade_level", "year").prefetch_related("must_pass")
    serializer_class = model_serializer(PromotionRule, grade_name=ro("grade_level.name"))
    filters = {"year": "year_id"}


class ExamSerializer(serializers.ModelSerializer):
    section_label = ro("assignment.section.label")
    subject_name = ro("assignment.curriculum.subject.name")
    invigilator_name = ro("invigilator.display_name")
    term_name = ro("term.name")

    class Meta:
        model = ExamSlot
        fields = "__all__"

    def validate(self, data):
        get = lambda f: data.get(f, getattr(self.instance, f, None))
        term, assignment, start, end = get("term"), get("assignment"), get("start"), get("end")
        if assignment.section.year_id != term.year_id:
            raise serializers.ValidationError({"detail": "The class and the term belong to different years."})
        if end <= start:
            raise serializers.ValidationError({"end": "The exam must end after it starts."})
        if not term.start_date <= get("date") <= term.end_date:
            raise serializers.ValidationError({"date": f"The exam must be inside {term.name}."})
        clashes = ExamSlot.objects.filter(date=get("date"), start__lt=end, end__gt=start).exclude(
            pk=getattr(self.instance, "pk", None)
        )
        for other in clashes.select_related("assignment__section__grade_level", "assignment__curriculum__subject"):
            if other.assignment.section_id == assignment.section_id:
                raise serializers.ValidationError(
                    {"detail": f"{assignment.section} already has {other.assignment.curriculum.subject} at this time."})
            if get("room") and other.room == get("room"):
                raise serializers.ValidationError({"detail": f"Room {other.room} is already used at this time."})
            if get("invigilator") and other.invigilator_id == get("invigilator").id:
                raise serializers.ValidationError({"detail": "This invigilator already has another exam at this time."})
        return data


class ExamSlotViewSet(YearScoped):
    queryset = ExamSlot.objects.select_related(
        "term__year", "assignment__section__grade_level", "assignment__section__stream", "assignment__curriculum__subject",
        "invigilator",
    )
    serializer_class = ExamSerializer
    read_roles = STAFF | {Role.PARENT, Role.STUDENT}
    filters = {"term": "term_id", "section": "assignment__section_id"}

    def year_of(self, source):
        return source.term.year

    def get_queryset(self):
        qs = super().get_queryset()
        if not self.request.user.has_role(*STAFF):
            qs = qs.filter(assignment__section__in=visible_enrollments(self.request.user).values("section"))
        return qs


# ---------- Mark sheets ----------


class SheetSerializer(serializers.ModelSerializer):
    section = serializers.IntegerField(source="assignment.section_id", read_only=True)
    section_label = ro("assignment.section.label")
    subject_name = ro("assignment.curriculum.subject.name")
    teacher_name = ro("assignment.teacher.display_name")
    term_name = ro("term.name")
    year_name = ro("term.year.name")
    term_status = ro("term.status")
    state_label = ro("get_state_display")

    class Meta:
        model = MarkSheet
        fields = ["id", "term", "term_name", "term_status", "year_name", "section", "section_label", "subject_name",
                  "teacher_name", "state", "state_label", "return_reason", "updated_at"]


class SheetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Draft -> submitted (teacher) -> reviewed (director) -> approved (principal) -> published (whole section)."""

    serializer_class = SheetSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user, params = self.request.user, self.request.query_params
        qs = MarkSheet.objects.select_related(
            "term__year", "assignment__section__grade_level", "assignment__section__stream", "assignment__section__year",
            "assignment__curriculum__subject", "assignment__teacher",
        )
        if not user.has_role(*OFFICE):
            qs = qs.filter(assignment__teacher=user) if user.has_role(Role.TEACHER) else qs.none()
        for param, field in {"term": "term_id", "section": "assignment__section_id", "year": "term__year_id"}.items():
            if params.get(param, "").isdigit():
                qs = qs.filter(**{field: params[param]})
        if params.get("state"):
            qs = qs.filter(state=params["state"])
        return qs

    def is_owner(self, sheet):
        return self.request.user.has_role(Role.TEACHER) and sheet.assignment.teacher_id == self.request.user.id

    def locked(self, pk):
        """The sheet, held so two people cannot change its state at once."""
        self.get_object()
        return MarkSheet.objects.select_for_update().get(pk=pk)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def prepare(self, request):
        require(request.user, ACADEMIC | {Role.ADMIN})
        term = get_object_or_404(Term.objects.select_related("year"), pk=request.data.get("term"))
        ensure_open(term.year)
        if term.status == "closed":
            fail(f"{term.name} is closed.")
        if not term.year.grading_scale_id:
            fail("Choose a grading scale for this year first.")
        groups = {}
        for t in AssessmentType.objects.filter(year=term.year):
            key = (t.grade_level_id, t.subject_id)
            groups[key] = groups.get(key, 0) + t.weight
        if not groups:
            fail("Create the assessment plan first.")
        if any(total != 100 for total in groups.values()):
            fail("Every assessment plan must add up to 100%. Check the plan first.")
        created = engine.prepare_sheets(term)
        audit(request, "sheets_prepare", term, after={"created": created})
        return Response({"created": created, "total": term.sheets.count()})

    @action(detail=True, methods=["get"])
    def grid(self, request, pk=None):
        sheet = self.get_object()
        assessments = list(sheet.assessments.all())
        marks = {}
        for m in Mark.objects.filter(assessment__sheet=sheet):
            marks.setdefault(m.enrollment_id, {})[m.assessment_id] = {"status": m.status, "score": m.score}
        results = {r.enrollment_id: r for r in sheet.results.all()}
        rows = []
        for e in engine.sheet_enrollments(sheet):
            r = results.get(e.id)
            rows.append({
                "enrollment": e.id, "student_no": e.student.student_no, "name": e.student.full_name, "sex": e.student.sex,
                "marks": marks.get(e.id, {}),
                "result": r and {"status": r.status, "earned": r.earned, "total": r.total, "letter": r.letter, "passed": r.passed},
            })
        user, state = request.user, sheet.state
        own = sheet.assignment.teacher_id == user.id
        editable = self.is_owner(sheet) and state == "draft" and sheet.term.status == "open" and sheet.term.year.status != "closed"
        return Response({
            "sheet": SheetSerializer(sheet).data,
            "marking": sheet.assignment.section.grade_level.marking,
            "letters": engine.letter_choices(engine.scale_for(sheet.assignment.section.grade_level, sheet.term.year)),
            "pass_mark": getattr(engine.scale_for(sheet.assignment.section.grade_level, sheet.term.year), "pass_mark", None),
            "assessments": [{"id": a.id, "name": a.name, "max_mark": a.max_mark, "weight": a.weight} for a in assessments],
            "rows": rows,
            "can": {
                "edit": editable,
                "submit": editable,
                "review": state == "submitted" and user.has_role(*ACADEMIC) and not own,
                "approve": state == "reviewed" and user.has_role(Role.PRINCIPAL) and not own,
                "return": state in ("submitted", "reviewed", "approved") and user.has_role(*ACADEMIC),
                "correct": state == "published" and (own or user.has_role(*ACADEMIC)) and sheet.term.year.status != "closed",
            },
        })

    @action(detail=True, methods=["put"])
    @transaction.atomic
    def marks(self, request, pk=None):
        sheet = self.locked(pk)
        if not self.is_owner(sheet):
            raise PermissionDenied("Only the teacher assigned to this class can enter its marks.")
        ensure_open(sheet.term.year)
        if sheet.state != "draft" or sheet.term.status == "closed":
            fail("This mark sheet is no longer open for entry.")
        assessments = {a.id: a for a in sheet.assessments.all()}
        students = {e.id: e.student for e in engine.sheet_enrollments(sheet)}
        old = {(m.assessment_id, m.enrollment_id): m for m in Mark.objects.filter(assessment__sheet=sheet)}
        changes = []
        for cell in request.data.get("marks", []):
            assessment, student = assessments.get(cell.get("assessment")), students.get(cell.get("enrollment"))
            if not assessment or not student:
                fail("A mark does not belong to this sheet.")
            key = (assessment.id, cell["enrollment"])
            before = old.get(key)
            if cell.get("status") in (None, ""):
                if before:
                    before.delete()
                    changes.append([student.student_no, assessment.name, before.status, before.score, None])
                continue
            status, value = parse_mark(cell["status"], cell.get("score"), assessment, student.full_name)
            if before and (before.status, before.score) == (status, value):
                continue
            Mark.objects.update_or_create(
                assessment=assessment, enrollment_id=cell["enrollment"],
                defaults={"status": status, "score": value, "updated_by": request.user},
            )
            changes.append([student.student_no, assessment.name, before and before.status, before and before.score, value if value is not None else status])
        if changes:
            engine.compute_sheet(sheet)
            engine.compute_term(sheet.assignment.section, sheet.term)
            audit(request, "marks_save", sheet, after={"changes": changes})
        return Response({"saved": len(changes)})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def move(self, request, pk=None):
        sheet = self.locked(pk)
        ensure_open(sheet.term.year)
        step, user, before = request.data.get("step"), request.user, sheet.state
        reason = str(request.data.get("reason", "")).strip()
        own = sheet.assignment.teacher_id == user.id
        if step == "submit":
            if not self.is_owner(sheet):
                raise PermissionDenied("Only the teacher assigned to this class can submit it.")
            self._from(sheet, "draft")
            self._check_complete(sheet)
            sheet.state, sheet.submitted_by, sheet.return_reason = "submitted", user, ""
        elif step in ("review", "approve"):
            require(user, ACADEMIC if step == "review" else {Role.PRINCIPAL})
            if own:
                raise PermissionDenied("You teach this class, so another person must check its marks.")
            self._from(sheet, "submitted" if step == "review" else "reviewed")
            if step == "review":
                sheet.state, sheet.reviewed_by = "reviewed", user
            else:
                sheet.state, sheet.approved_by = "approved", user
        elif step == "return":
            require(user, ACADEMIC)
            if sheet.state not in ("submitted", "reviewed", "approved"):
                fail("This mark sheet cannot be returned now.")
            if not reason:
                fail("Tell the teacher what to correct.")
            sheet.state, sheet.return_reason = "draft", reason
            sheet.submitted_by = sheet.reviewed_by = sheet.approved_by = None
            notify([sheet.assignment.teacher], f"Mark sheet returned: {sheet}", reason, f"/marks/{sheet.pk}")
        else:
            fail("Unknown step.")
        sheet.save()
        audit(request, f"sheet_{step}", sheet, before={"state": before}, after={"state": sheet.state}, reason=reason)
        return Response(SheetSerializer(sheet).data)

    @staticmethod
    def _from(sheet, state):
        if sheet.state != state:
            fail(f"This mark sheet is {sheet.get_state_display().lower()}, so this step is not possible.")

    @staticmethod
    def _check_complete(sheet):
        assessments = list(sheet.assessments.all())
        if sum(a.weight for a in assessments) != 100:
            fail("The assessment weights of this sheet do not add up to 100%.")
        students = list(engine.sheet_enrollments(sheet))
        if not students:
            fail("There are no students in this mark sheet.")
        done = set(Mark.objects.filter(assessment__sheet=sheet).values_list("assessment_id", "enrollment_id"))
        missing = [f"{e.student.full_name} ({a.name})" for e in students for a in assessments if (a.id, e.id) not in done]
        if missing:
            more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
            fail(f"Marks are missing for {', '.join(missing[:5])}{more}. Enter a mark, or choose absent or exempt.")


class CorrectionSerializer(serializers.ModelSerializer):
    student_name = ro("enrollment.student.full_name")
    student_no = ro("enrollment.student.student_no")
    assessment_name = ro("assessment.name")
    max_mark = ro("assessment.max_mark")
    sheet = serializers.IntegerField(source="assessment.sheet_id", read_only=True)
    sheet_label = ro("assessment.sheet")
    requested_name = ro("requested_by.display_name")
    decided_name = ro("decided_by.display_name")
    status_label = ro("get_status_display")

    class Meta:
        model = MarkCorrection
        fields = "__all__"
        read_only_fields = ["old_status", "old_score", "status", "requested_by", "decided_by", "decision_note"]


class CorrectionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = CorrectionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = MarkCorrection.objects.select_related(
            "assessment__sheet__term__year", "assessment__sheet__assignment__section__grade_level",
            "assessment__sheet__assignment__section__stream", "assessment__sheet__assignment__curriculum__subject",
            "enrollment__student", "requested_by", "decided_by",
        )
        if not user.has_role(*OFFICE):
            qs = qs.filter(requested_by=user)
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    def create(self, request):
        assessment = get_object_or_404(Assessment.objects.select_related("sheet__term__year", "sheet__assignment"),
                                       pk=request.data.get("assessment"))
        sheet, user = assessment.sheet, request.user
        if not (user.has_role(*ACADEMIC) or (user.has_role(Role.TEACHER) and sheet.assignment.teacher_id == user.id)):
            raise PermissionDenied("Only the class teacher can ask for a correction.")
        ensure_open(sheet.term.year)
        if sheet.state != "published":
            fail("These results are not published yet. Ask for the mark sheet to be returned instead.")
        enrollment = get_object_or_404(engine.sheet_enrollments(sheet), pk=request.data.get("enrollment"))
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            fail("Write the reason for the correction.")
        status, score = parse_mark(request.data.get("new_status"), request.data.get("new_score"), assessment, enrollment.student.full_name)
        if MarkCorrection.objects.filter(assessment=assessment, enrollment=enrollment, status="pending").exists():
            fail("A correction for this mark is already waiting.")
        mark = Mark.objects.filter(assessment=assessment, enrollment=enrollment).first()
        if mark and (mark.status, mark.score) == (status, score):
            fail("The new mark is the same as the present mark.")
        correction = MarkCorrection.objects.create(
            assessment=assessment, enrollment=enrollment, old_status=mark.status if mark else "",
            old_score=mark.score if mark else None, new_status=status, new_score=score, reason=reason, requested_by=user,
        )
        audit(request, "correction_request", correction, after=snapshot(correction), reason=reason)
        return Response(self.get_serializer(correction).data, status=201)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, pk=None):
        require(request.user, ACADEMIC)
        correction = get_object_or_404(MarkCorrection.objects.select_for_update(), pk=pk)
        if correction.status != "pending":
            fail("This request is already decided.")
        if correction.requested_by_id == request.user.id:
            raise PermissionDenied("Another person must decide on your own request.")
        sheet, enrollment = correction.assessment.sheet, correction.enrollment
        ensure_open(sheet.term.year)
        approve = bool(request.data.get("approve"))
        note = str(request.data.get("note", "")).strip()
        if not approve and not note:
            fail("Write why the request is rejected.")
        annual = AnnualResult.objects.filter(enrollment=enrollment).first()
        if approve and annual and annual.state != "calculated":
            fail("The yearly decision for this student is already approved, so this mark cannot change.")
        correction.status = "approved" if approve else "rejected"
        correction.decided_by, correction.decision_note = request.user, note
        correction.save()
        result = lambda: SubjectResult.objects.filter(sheet=sheet, enrollment=enrollment).values("total", "letter").first()
        before = {"mark": correction.old_score, "status": correction.old_status, "result": result()}
        after = {"status": correction.status}
        if approve:
            Mark.objects.update_or_create(
                assessment=correction.assessment, enrollment=enrollment,
                defaults={"status": correction.new_status, "score": correction.new_score, "updated_by": request.user},
            )
            section = sheet.assignment.section
            engine.compute_sheet(sheet)
            engine.compute_term(section, sheet.term)
            TermResult.objects.filter(term=sheet.term, enrollment__section=section).update(published=True)
            if annual:
                engine.compute_year(section)
            after = {"mark": correction.new_score, "status": correction.new_status, "result": result()}
            notify(family_users(enrollment.student), f"A result of {enrollment.student.first_name} was corrected",
                   f"{sheet}", f"/family/{enrollment.student_id}")
        notify([correction.requested_by], f"Mark correction {correction.status}: {correction}", note, "/corrections")
        audit(request, f"correction_{correction.status}", correction, before=before, after=after, reason=note or correction.reason)
        return Response(self.get_serializer(correction).data)


# ---------- Section results ----------


def results_section(request, params, write=False):
    section = get_object_or_404(Section.objects.select_related("year", "grade_level", "stream"), pk=params.get("section"))
    term = get_object_or_404(Term, pk=params.get("term"), year=section.year)
    user = request.user
    homeroom = user.has_role(Role.TEACHER) and section.homeroom_teacher_id == user.id
    if not homeroom and not user.has_role(*(ACADEMIC if write else OFFICE)):
        raise PermissionDenied("Only the homeroom teacher and the school office can open this.")
    return section, term


def section_matrix(section, term):
    sheets = list(MarkSheet.objects.filter(term=term, assignment__section=section).select_related("assignment__curriculum__subject"))
    cells = {}
    for r in SubjectResult.objects.filter(sheet__in=sheets):
        cells.setdefault(r.enrollment_id, {})[r.sheet_id] = {
            "status": r.status, "total": r.total, "letter": r.letter, "passed": r.passed}
    totals = {t.enrollment_id: t for t in TermResult.objects.filter(term=term, enrollment__section=section)}
    attendance = attendance_counts(Enrollment.objects.filter(section=section), term.start_date, term.end_date)
    rows = []
    for e in engine.term_enrollments(section, term).select_related("student"):
        t = totals.get(e.id)
        rows.append({
            "enrollment": e.id, "student": e.student_id, "student_no": e.student.student_no, "name": e.student.full_name,
            "sex": e.student.sex, "subjects": cells.get(e.id, {}), "total": t and t.total, "average": t and t.average,
            "rank": t and t.rank, "failed": t and t.failed, "conduct": t.conduct if t else "",
            "comment": t.comment if t else "", "attendance": attendance.get(e.id, {}).get("percent"),
        })
    return sheets, rows


@api_view(["GET"])
def section_results(request):
    section, term = results_section(request, request.query_params)
    sheets, rows = section_matrix(section, term)
    expected = section.assignments.count()
    published = bool(sheets) and all(s.state == "published" for s in sheets)
    scored = [r["average"] for r in rows if r["average"] is not None]
    return Response({
        "section": section.label, "term": term.name, "year": section.year.name, "published": published, "marking": section.grade_level.marking,
        "letters": engine.letter_choices(engine.scale_for(section.grade_level, section.year)),
        "ready": bool(sheets) and len(sheets) == expected and all(s.state == "approved" for s in sheets),
        "can_publish": request.user.has_role(Role.PRINCIPAL),
        "can_comment": not published and (request.user.has_role(*ACADEMIC) or section.homeroom_teacher_id == request.user.id),
        "sheets": [{"id": s.id, "subject": s.assignment.curriculum.subject.name, "code": s.assignment.curriculum.subject.code,
                    "state": s.state, "state_label": s.get_state_display()} for s in sheets],
        "class_average": engine.rounded(sum(scored) / len(scored)) if scored else None,
        "rows": rows,
    })


@api_view(["PUT"])
@transaction.atomic
def section_comments(request):
    section, term = results_section(request, request.data, write=True)
    ensure_open(section.year)
    if TermResult.objects.filter(term=term, enrollment__section=section, published=True).exists():
        fail("These results are published, so comments cannot change.")
    students = set(engine.term_enrollments(section, term).values_list("id", flat=True))
    for row in request.data.get("rows", []):
        if row.get("enrollment") not in students:
            fail("A student in the list is not in this section.")
        if row.get("conduct", "") not in ("", *dict(TermResult.CONDUCT)):
            fail("Choose conduct A, B, C or D.")
        TermResult.objects.update_or_create(
            term=term, enrollment_id=row["enrollment"],
            defaults={"conduct": row.get("conduct", ""), "comment": str(row.get("comment", ""))[:300]},
        )
    audit(request, "comments_save", section, summary=f"{section}, {term.name}")
    return Response({"saved": True})


@api_view(["POST"])
@transaction.atomic
def publish_section(request):
    section, term = results_section(request, request.data, write=True)
    require(request.user, {Role.PRINCIPAL}, "Only the principal can publish results.")
    ensure_open(section.year)
    sheets = list(MarkSheet.objects.select_for_update().filter(term=term, assignment__section=section))
    if not sheets or len(sheets) != section.assignments.count():
        fail("Some subjects have no mark sheet. Prepare the mark sheets of this term first.")
    if all(s.state == "published" for s in sheets):
        fail("These results are already published.")
    waiting = [str(s.assignment.curriculum.subject) for s in sheets if s.state != "approved"]
    if waiting:
        fail(f"These subjects are not approved yet: {', '.join(waiting)}.")
    for sheet in sheets:
        engine.compute_sheet(sheet)
    MarkSheet.objects.filter(pk__in=[s.pk for s in sheets]).update(state="published")
    engine.compute_term(section, term)
    TermResult.objects.filter(term=term, enrollment__section=section).update(published=True)
    teller = Teller(request.user)
    totals = {t.enrollment_id: t for t in TermResult.objects.filter(term=term, enrollment__section=section)}
    for e in engine.term_enrollments(section, term).select_related("student__user"):
        t = totals.get(e.id)
        teller.family("results", e.student, f"{term.name} results are ready", f"Open the results of {e.student.first_name}.", f"/family/{e.student_id}",
                      term=term.name, average=t and t.average, rank=t and t.rank, klass=str(section))
    audit(request, "results_publish", section, after={"subjects": len(sheets)}, summary=f"{section}, {term.name}")
    return Response({"published": True})


@api_view(["GET"])
def export_section(request):
    section, term = results_section(request, request.query_params)
    sheets, rows = section_matrix(section, term)
    table = [["Report", "Section result sheet"], ["Class", section.label], ["Term", f"{term.name}, {section.year}"],
             ["Generated", f"{timezone.localtime():%Y-%m-%d %H:%M}"], [],
             ["No", "Student number", "Name", "Sex", *[s.assignment.curriculum.subject.name for s in sheets], "Total", "Average",
              "Rank", "Failed", "Attendance %", "Conduct"]]
    for i, r in enumerate(rows, start=1):
        subjects = []
        for s in sheets:
            cell = r["subjects"].get(s.id)
            shown = {"letter": cell["letter"], "both": f"{cell['total']} ({cell['letter']})"}.get(section.grade_level.marking, cell["total"]) if cell else None
            subjects.append("" if not cell else shown if cell["total"] is not None else cell["status"])
        table.append([i, r["student_no"], r["name"], r["sex"], *subjects, r["total"], r["average"], r["rank"], r["failed"],
                      r["attendance"], r["conduct"]])
    audit(request, "export", section, summary=f"Result sheet {section}, {term.name}")
    return csv_response(f"results-{section.id}-{term.id}.csv", table)


# ---------- One student ----------


def results_payload(student, unpublished=False):
    """Everything about a student's grades, year by year. Families get published parts only."""
    years = []
    for e in student.enrollments.select_related("year", "grade_level", "section__grade_level", "section__stream").order_by("-year__start_date"):
        marks = {(m.assessment_id): m for m in e.marks.all()}
        results = e.subject_results.select_related("sheet__assignment__curriculum__subject", "sheet__term").prefetch_related("sheet__assessments")
        term_results = {t.term_id: t for t in e.term_results.all()}
        terms = []
        for term in e.year.terms.all():
            rows = [r for r in results if r.sheet.term_id == term.id and (unpublished or r.sheet.state == "published")]
            tr = term_results.get(term.id)
            show = tr and (unpublished or tr.published)
            terms.append({
                "id": term.id, "name": term.name, "published": bool(tr and tr.published),
                "result": {"total": tr.total, "average": tr.average, "rank": tr.rank, "ranked_of": tr.ranked_of,
                           "failed": tr.failed, "incomplete": tr.incomplete, "conduct": tr.get_conduct_display(),
                           "comment": tr.comment} if show else None,
                "attendance": attendance_counts([e.id], term.start_date, term.end_date).get(e.id),
                "subjects": sorted([{
                    "id": r.id, "name": r.sheet.assignment.curriculum.subject.name, "status": r.status, "earned": r.earned,
                    "total": r.total, "letter": r.letter, "remark": r.remark, "passed": r.passed,
                    "assessments": [{
                        "name": a.name, "max_mark": a.max_mark, "weight": a.weight,
                        "status": marks[a.id].status if a.id in marks else "missing",
                        "score": marks[a.id].score if a.id in marks else None,
                    } for a in r.sheet.assessments.all()],
                } for r in rows], key=lambda s: s["name"]),
            })
        annual = AnnualResult.objects.filter(enrollment=e).first()
        if annual and not unpublished and annual.state == "calculated":
            annual = None
        years.append({
            "enrollment": e.id, "year": e.year.name, "grade": e.grade_level.name, "marking": e.grade_level.marking, "section": e.section and e.section.label,
            "letters": engine.letter_choices(engine.scale_for(e.grade_level, e.year)),
            "section_id": e.section_id, "status": e.get_status_display(), "terms": terms,
            "annual": annual and {
                "average": annual.average, "rank": annual.rank, "ranked_of": annual.ranked_of, "failed": annual.failed,
                "attendance": annual.attendance, "decision": annual.decision, "decision_label": annual.get_decision_display(),
                "explanation": annual.reason or annual.explanation, "state": annual.state,
                "subjects": [{"name": s.curriculum.subject.name, "total": s.total, "letter": s.letter, "passed": s.passed}
                             for s in e.annual_subjects.select_related("curriculum__subject")],
            },
        })
    return years


@api_view(["GET"])
def student_results(request, pk):
    student = get_object_or_404(visible_students(request.user), pk=pk)
    return Response({
        "student": {"id": student.id, "name": student.full_name, "student_no": student.student_no},
        "years": results_payload(student, sees_unpublished(request.user)),
    })


# ---------- Promotion ----------


def promotion_section(request, params):
    require(request.user, ACADEMIC | {Role.REGISTRAR, Role.AUDITOR, Role.ADMIN} if request.method == "GET" else ACADEMIC)
    return get_object_or_404(Section.objects.select_related("year", "grade_level", "stream"), pk=params.get("section"))


def next_year(year):
    return AcademicYear.objects.filter(start_date__gt=year.start_date).exclude(status="closed").order_by("start_date").first()


def unpublished_terms(section):
    published = set(MarkSheet.objects.filter(assignment__section=section, state="published").values_list("term_id", flat=True))
    return [t.name for t in section.year.terms.all() if t.id not in published]


@api_view(["GET"])
def promotion_board(request):
    section = promotion_section(request, request.query_params)
    year, upcoming = section.year, next_year(section.year)
    rows = []
    for e in Enrollment.objects.filter(section=section, status__in=["active", "completed"]).select_related("student", "annual_result"):
        a = getattr(e, "annual_result", None)
        rows.append({
            "enrollment": e.id, "student": e.student_id, "student_no": e.student.student_no, "name": e.student.full_name, "sex": e.student.sex,
            "result": a and {
                "id": a.id, "average": a.average, "rank": a.rank, "failed": a.failed, "attendance": a.attendance,
                "suggested": a.suggested, "suggested_label": a.get_suggested_display(), "explanation": a.explanation,
                "decision": a.decision, "decision_label": a.get_decision_display(), "reason": a.reason, "state": a.state,
                "state_label": a.get_state_display(),
            },
        })
    rule = engine.rule_for(year, section.grade_level)
    following = section.grade_level.next
    return Response({
        "section": section.label, "grade": section.grade_level.name, "is_final": section.grade_level.is_final,
        "year": year.name, "year_closed": year.status == "closed", "next_year": upcoming and upcoming.name,
        "next_grade": following and following.name, "waiting_terms": unpublished_terms(section),
        "can_decide": request.user.has_role(*ACADEMIC), "can_approve": request.user.has_role(Role.PRINCIPAL),
        "rule": rule and {
            "automatic": rule.automatic, "needs_exam": rule.needs_exam, "min_average": rule.min_average, "max_failed": rule.max_failed,
            "allow_conditional": rule.allow_conditional, "conditional_min_average": rule.conditional_min_average,
            "conditional_max_failed": rule.conditional_max_failed, "min_attendance": rule.min_attendance,
            "must_pass": [s.name for s in rule.must_pass.all()],
        },
        "rows": rows,
    })


@api_view(["POST"])
@transaction.atomic
def promotion_calculate(request):
    section = promotion_section(request, request.data)
    ensure_open(section.year)
    waiting = unpublished_terms(section)
    if waiting:
        fail(f"Publish the results of {', '.join(waiting)} first.")
    if not engine.rule_for(section.year, section.grade_level):
        fail("Create a promotion rule for this year first.")
    engine.compute_year(section)
    audit(request, "promotion_calculate", section)
    return Response({"ok": True})


@api_view(["POST"])
@transaction.atomic
def promotion_decide(request):
    require(request.user, ACADEMIC)
    result = get_object_or_404(AnnualResult.objects.select_for_update(), pk=request.data.get("result"))
    ensure_open(result.enrollment.year)
    if result.state != "calculated":
        fail("This decision is already approved.")
    decision, reason = request.data.get("decision"), str(request.data.get("reason", "")).strip()
    final = result.enrollment.grade_level.is_final
    allowed = ["graduated", "repeat"] if final else ["promoted", "conditional", "repeat"]
    if decision not in allowed:
        fail("This decision is not possible for this grade.")
    if decision == result.suggested:
        reason = ""
    elif not reason:
        fail("This decision differs from the promotion rule. Write the reason.")
    before = {"decision": result.decision, "reason": result.reason}
    result.decision, result.reason, result.decided_by = decision, reason, request.user
    result.save()
    audit(request, "promotion_decide", result, before=before, after={"decision": decision}, reason=reason)
    return Response({"decision": decision})


@api_view(["POST"])
@transaction.atomic
def promotion_approve(request):
    section = promotion_section(request, request.data)
    require(request.user, {Role.PRINCIPAL}, "Only the principal can approve promotion.")
    ensure_open(section.year)
    engine.compute_year(section)  # never approve numbers that are out of date
    results = AnnualResult.objects.filter(enrollment__section=section, state="calculated").select_related("enrollment__student")
    ready = results.exclude(decision="incomplete")
    count, teller = 0, Teller(request.user)
    for r in ready:
        r.state, r.decided_by, r.decided_at = "approved", request.user, timezone.now()
        r.save()
        count += 1
        teller.family("promotion", r.enrollment.student, f"Yearly result of {r.enrollment.student.first_name}: {r.get_decision_display()}",
                      "", f"/family/{r.enrollment.student_id}", result=r.get_decision_display(), average=r.average, rank=r.rank)
    if not count:
        fail("There are no complete results waiting for approval.")
    left = AnnualResult.objects.filter(enrollment__section=section, state="calculated").count()
    audit(request, "promotion_approve", section, after={"approved": count, "incomplete": left})
    return Response({"approved": count, "incomplete": left})


@api_view(["POST"])
@transaction.atomic
def promotion_apply(request):
    """Close this year's enrollment and open next year's, using the approved decisions."""
    section = promotion_section(request, request.data)
    require(request.user, {Role.PRINCIPAL}, "Only the principal can move students to the next year.")
    ensure_open(section.year)
    results = list(AnnualResult.objects.select_for_update().filter(enrollment__section=section, state="approved"))
    if not results:
        fail("There are no approved decisions to apply.")
    upcoming, grade = next_year(section.year), section.grade_level
    if any(r.decision != "graduated" for r in results) and not upcoming:
        fail("Create the next academic year first.")
    counts = {"moved": 0, "graduated": 0, "without_section": 0}
    for r in results:
        old = r.enrollment
        student = old.student
        old.status = "completed"
        old.save(update_fields=["status"])
        if r.decision == "graduated":
            student.status = "graduated"
            student.save(update_fields=["status"])
            log_event(student, "graduated", f"Graduated from {grade}, {section.year}, average {r.average}", request.user)
            counts["graduated"] += 1
        else:
            target: GradeLevel = grade if r.decision == "repeat" else grade.next
            if not target:
                fail(f"There is no grade after {grade}. Mark {grade} as the final grade, or add the next grade.")
            place = find_section(upcoming, target, old.stream, section.name)
            log_event(student, r.decision, f"{r.get_decision_display()}: {grade} → {target}, average {r.average}", request.user)
            following = enroll(student, upcoming, target, section=place, stream=old.stream if target.uses_streams else None,
                   entry={"promoted": "promoted", "conditional": "conditional", "repeat": "repeat"}[r.decision], user=request.user)
            bill_registration(following)  # the registration fee of the next year, when it is already planned
            counts["moved"] += 1
            counts["without_section"] += place is None
        r.state = "applied"
        r.save(update_fields=["state"])
    audit(request, "promotion_apply", section, after=counts)
    return Response(counts)


# ---------- PDF ----------


def pdf_response(content, name):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{name}"'
    return response


@api_view(["GET"])
def report_card(request, enrollment_id):
    enrollment = get_object_or_404(visible_enrollments(request.user), pk=enrollment_id)
    if not enrollment.term_results.filter(published=True).exists():
        fail("There are no published results for this report card yet.")
    audit(request, "report_card", enrollment)
    return pdf_response(pdf.report_cards([enrollment]), f"report-card-{enrollment.student.student_no}.pdf")


@api_view(["GET"])
def report_cards_section(request):
    section = get_object_or_404(Section, pk=request.query_params.get("section"))
    if not request.user.has_role(*OFFICE) and not (
        request.user.has_role(Role.TEACHER) and section.homeroom_teacher_id == request.user.id
    ):
        raise PermissionDenied("Only the homeroom teacher and the school office can print these.")
    enrollments = [e for e in Enrollment.objects.filter(section=section, status__in=["active", "completed"]).select_related("student")
                   if e.term_results.filter(published=True).exists()]
    if not enrollments:
        fail("There are no published results for this section yet.")
    audit(request, "report_cards_print", section, after={"students": len(enrollments)})
    return pdf_response(pdf.report_cards(enrollments), f"report-cards-{section.id}.pdf")


@api_view(["GET"])
def transcript(request, student_id):
    require(request.user, OFFICE)
    student = get_object_or_404(visible_students(request.user), pk=student_id)
    if not AnnualResult.objects.filter(enrollment__student=student, state__in=["approved", "applied"]).exists():
        fail("This student has no approved yearly result yet.")
    audit(request, "transcript", student)
    return pdf_response(pdf.transcript(student), f"transcript-{student.student_no}.pdf")
