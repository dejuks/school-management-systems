"""The grading engine: marks -> subject result -> term result -> yearly result -> promotion.

Every number a student sees is produced here and nowhere else.
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q

from academics.models import School, TeachingAssignment
from attendance.views import attendance_counts
from students.models import Enrollment

from .models import (
    AnnualResult, AnnualSubjectResult, Assessment, AssessmentType, Mark, MarkSheet, PromotionRule, SubjectResult, TermResult,
)

HUNDRED = Decimal(100)


def rounded(value, places=None):
    places = School.get().decimals if places is None else places
    return Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def scale_for(grade_level, year):
    """A level can have its own scale, for example letters in kindergarten."""
    return grade_level.grading_scale or year.grading_scale


def letter_choices(scale):
    """What a teacher picks in a class marked with letters, and the score (out of 100) each letter stands for."""
    bands, top, choices = list(scale.bands.all()) if scale else [], HUNDRED, []
    for b in bands:
        choices.append({"letter": b.letter, "remark": b.remark, "min": b.min_score, "percent": rounded((b.min_score + top) / 2, 2)})
        top = b.min_score
    return choices


def band_for(scale, total):
    return next((b for b in scale.bands.all() if total >= b.min_score), None)


def ranks(values, method):
    """{key: number} -> {key: rank}. competition = 1,1,3 and dense = 1,1,2."""
    ordered = sorted(values.values(), reverse=True)
    if method == "dense":
        place = {v: i for i, v in enumerate(sorted(set(ordered), reverse=True), start=1)}
    else:
        place = {}
        for i, v in enumerate(ordered, start=1):
            place.setdefault(v, i)
    return {k: place[v] for k, v in values.items()}


# ---------- Assessment plan ----------


def plan_for(year, grade_level, subject):
    rows = list(AssessmentType.objects.filter(year=year).filter(
        Q(grade_level=None) | Q(grade_level=grade_level), Q(subject=None) | Q(subject=subject)
    ))
    for grade, subj in ((grade_level.id, subject.id), (None, subject.id), (grade_level.id, None), (None, None)):
        chosen = [r for r in rows if (r.grade_level_id, r.subject_id) == (grade, subj)]
        if chosen:
            return chosen
    return []


def prepare_sheets(term, section=None):
    """Create missing mark sheets, and refresh the plan of sheets that have no marks yet."""
    assignments = TeachingAssignment.objects.filter(section__year=term.year).select_related(
        "section__grade_level", "curriculum__subject"
    )
    if section:
        assignments = assignments.filter(section=section)
    created = 0
    for assignment in assignments:
        sheet, new = MarkSheet.objects.get_or_create(term=term, assignment=assignment)
        created += new
        if sheet.state != "draft" or Mark.objects.filter(assessment__sheet=sheet).exists():
            continue
        sheet.assessments.all().delete()
        plan = plan_for(term.year, assignment.section.grade_level, assignment.curriculum.subject)
        Assessment.objects.bulk_create([
            Assessment(sheet=sheet, name=p.name, kind=p.kind, max_mark=p.max_mark, weight=p.weight, sequence=p.sequence)
            for p in plan
        ])
        compute_sheet(sheet)
    return created


# ---------- Term ----------


def term_enrollments(section, term):
    """Students who were in the section during the term."""
    return Enrollment.objects.filter(section=section, enrolled_on__lte=term.end_date).filter(
        Q(status__in=["active", "completed"]) | Q(left_on__gt=term.end_date)
    )


def sheet_enrollments(sheet):
    students = term_enrollments(sheet.assignment.section, sheet.term).select_related("student")
    if not sheet.assignment.curriculum.mandatory:
        students = students.filter(electives=sheet.assignment.curriculum)
    return students


def subject_total(assessments, marks, absent_policy, places=2):
    """One student in one subject.

    assessments: objects with id, max_mark, weight.  marks: {assessment_id: (status, score)}.
    Returns (status, earned weight so far, total out of 100 or None).
    """
    earned = counted = Decimal(0)
    incomplete = not assessments
    for a in assessments:
        status, value = marks.get(a.id, (None, None))
        if status == "exempt":
            continue
        counted += a.weight
        if status == "scored":
            earned += value / a.max_mark * a.weight
        elif status == "absent" and absent_policy == "zero":
            continue
        else:
            incomplete = True
    if incomplete:
        return "incomplete", rounded(earned, 2), None
    if counted == 0:
        return "exempt", Decimal(0), None
    return "complete", rounded(earned, 2), rounded(earned / counted * HUNDRED, places)


def compute_sheet(sheet):
    school, scale = School.get(), scale_for(sheet.assignment.section.grade_level, sheet.term.year)
    assessments = list(sheet.assessments.all())
    marks = defaultdict(dict)
    for m in Mark.objects.filter(assessment__sheet=sheet):
        marks[m.enrollment_id][m.assessment_id] = (m.status, m.score)
    rows = []
    for enrollment in sheet_enrollments(sheet):
        status, earned, total = subject_total(assessments, marks[enrollment.id], school.absent_policy, school.decimals)
        band = band_for(scale, total) if scale and total is not None else None
        rows.append(SubjectResult(
            sheet=sheet, enrollment=enrollment, status=status, earned=earned, total=total,
            letter=band.letter if band else "", point=band.point if band else None, remark=band.remark if band else "",
            passed=total >= scale.pass_mark if scale and total is not None else None,
        ))
    SubjectResult.objects.bulk_create(
        rows, update_conflicts=True, unique_fields=["sheet", "enrollment"],
        update_fields=["status", "earned", "total", "letter", "point", "remark", "passed"],
    )
    sheet.results.exclude(enrollment__in=[r.enrollment_id for r in rows]).delete()


def average_of(rows):
    """rows: [(total, credit)] -> credit-weighted average."""
    credits = sum(c for _, c in rows)
    return rounded(sum(t * c for t, c in rows) / credits) if credits else None


def compute_term(section, term):
    """Averages and ranks for a section. Students with an incomplete subject get no average and no rank."""
    school = School.get()
    results = defaultdict(list)
    for r in SubjectResult.objects.filter(sheet__term=term, sheet__assignment__section=section).select_related(
        "sheet__assignment__curriculum"
    ):
        results[r.enrollment_id].append(r)
    averages, output = {}, {}
    for enrollment in term_enrollments(section, term):
        rows = results[enrollment.id]
        done = [r for r in rows if r.status == "complete"]
        counted = [(r.total, r.sheet.assignment.curriculum.credit) for r in done
                   if r.sheet.assignment.curriculum.counts_in_average]
        incomplete = sum(r.status == "incomplete" for r in rows)
        average = average_of(counted) if not incomplete else None
        output[enrollment.id] = {
            "total": sum((t for t, _ in counted), Decimal(0)) if average is not None else None,
            "average": average, "subjects": len(done), "failed": sum(r.passed is False for r in done),
            "incomplete": incomplete,
        }
        if average is not None:
            averages[enrollment.id] = average
    place = ranks(averages, school.tie_handling) if school.show_rank else {}
    # Conduct, comment and publication are not calculated, so they are not touched here.
    TermResult.objects.bulk_create(
        [TermResult(term=term, enrollment_id=pk, rank=place.get(pk), ranked_of=len(place) if pk in place else None, **values)
         for pk, values in output.items()],
        update_conflicts=True, unique_fields=["term", "enrollment"],
        update_fields=["total", "average", "subjects", "failed", "incomplete", "rank", "ranked_of"],
    )
    TermResult.objects.filter(term=term, enrollment__section=section).exclude(enrollment__in=output).delete()


# ---------- Year and promotion ----------


def rule_for(year, grade_level):
    rules = {r.grade_level_id: r for r in PromotionRule.objects.filter(year=year).prefetch_related("must_pass")}
    return rules.get(grade_level.id) or rules.get(None)


def suggest(rule, *, average, failed, failed_must_pass, attendance, is_final, incomplete, exam=None):
    """Apply the school's rule. Returns (decision, explanation in plain words)."""
    done = "graduated" if is_final else "promoted"
    if incomplete:
        return "incomplete", f"No final result yet in: {', '.join(incomplete)}"
    if rule.automatic:
        return done, "This grade is promoted automatically"
    if average is None:
        return "incomplete", "There is no yearly average"
    if exam == "missing":
        return "incomplete", "The result of the public exam is not entered yet"
    facts = [f"average {average}", f"{failed} failed subject{'' if failed == 1 else 's'}"]
    problems = []
    if attendance is not None and attendance < rule.min_attendance:
        problems.append(f"attendance {attendance}% is below {rule.min_attendance.normalize():f}%")
    if exam == "failed":
        problems.append("the public exam is not passed")
    if failed_must_pass:
        problems.append(f"must pass {', '.join(failed_must_pass)}")
    if problems:
        return "repeat", "; ".join([*problems, *facts])
    if average >= rule.min_average and failed <= rule.max_failed:
        return done, "; ".join(facts)
    if (rule.allow_conditional and not is_final and average >= rule.conditional_min_average
            and failed <= rule.conditional_max_failed):
        return "conditional", "; ".join(facts)
    return "repeat", "; ".join(facts)


def exam_states(section):
    """{enrollment: passed / failed / missing} in the public exam of this grade and year."""
    from network.models import Candidate

    return {
        c.enrollment_id: {"passed": "passed", "registered": "missing"}.get(c.status, "failed")
        for c in Candidate.objects.filter(enrollment__section=section, exam__grade=section.grade_level.order)
    }


def compute_year(section):
    """Yearly subject results, average, rank and suggested decision. Approved decisions are left alone."""
    school, year = School.get(), section.year
    scale, rule = scale_for(section.grade_level, year), rule_for(year, section.grade_level)
    exams = exam_states(section) if rule.needs_exam else {}
    terms = list(year.terms.all())
    enrollments = list(Enrollment.objects.filter(section=section, status="active").select_related("student"))
    attendance = attendance_counts(enrollments)
    must_pass = {s.id for s in rule.must_pass.all()}
    per_subject = defaultdict(lambda: defaultdict(dict))
    for r in SubjectResult.objects.filter(
        enrollment__in=enrollments, sheet__term__in=terms, sheet__state="published"
    ).select_related("sheet__assignment__curriculum__subject"):
        per_subject[r.enrollment_id][r.sheet.assignment.curriculum][r.sheet.term_id] = r
    averages, output = {}, {}
    for enrollment in enrollments:
        due = [t for t in terms if t.end_date >= enrollment.enrolled_on]
        counted, incomplete, failed, failed_must = [], [], 0, []
        AnnualSubjectResult.objects.filter(enrollment=enrollment).exclude(
            curriculum__in=list(per_subject[enrollment.id])
        ).delete()
        for item, by_term in per_subject[enrollment.id].items():
            rows = [(by_term.get(t.id), t.weight) for t in due]
            if any(r is None or r.status == "incomplete" for r, _ in rows):
                total = None
                incomplete.append(item.subject.name)
            else:
                scored = [(r.total, w) for r, w in rows if r.status == "complete"]
                weight = sum(w for _, w in scored)
                total = rounded(sum(t * w for t, w in scored) / weight) if weight else None
            band = band_for(scale, total) if total is not None else None
            passed = total >= scale.pass_mark if total is not None else None
            AnnualSubjectResult.objects.update_or_create(
                enrollment=enrollment, curriculum=item,
                defaults={"total": total, "letter": band.letter if band else "", "point": band.point if band else None,
                          "passed": passed},
            )
            if total is not None and item.counts_in_average:
                counted.append((total, item.credit))
            if passed is False:
                failed += 1
                if item.subject_id in must_pass:
                    failed_must.append(item.subject.name)
        if not per_subject[enrollment.id]:
            incomplete.append("all subjects")
        average = average_of(counted) if not incomplete else None
        percent = attendance.get(enrollment.id, {}).get("percent")
        percent = Decimal(str(percent)) if percent is not None else None
        decision, why = suggest(
            rule, average=average, failed=failed, failed_must_pass=failed_must, attendance=percent,
            is_final=section.grade_level.is_final, incomplete=sorted(incomplete),
            exam=exams.get(enrollment.id, "missing") if rule.needs_exam else None,
        )
        output[enrollment.id] = {
            "total": sum((t for t, _ in counted), Decimal(0)) if average is not None else None, "average": average,
            "failed": failed, "attendance": percent, "suggested": decision, "explanation": why[:400],
        }
        if average is not None:
            averages[enrollment.id] = average
    place = ranks(averages, school.tie_handling) if school.show_rank else {}
    existing = {a.enrollment_id: a for a in AnnualResult.objects.filter(enrollment__in=enrollments)}
    for pk, values in output.items():
        current = existing.get(pk)
        if current and current.state != "calculated":
            continue
        values.update(rank=place.get(pk), ranked_of=len(place) if pk in place else None)
        # Keep a manual decision unless the result behind it is no longer complete.
        manual = current and current.reason and values["suggested"] != "incomplete"
        if not manual:
            values.update(decision=values["suggested"], reason="")
        AnnualResult.objects.update_or_create(enrollment_id=pk, defaults=values)
