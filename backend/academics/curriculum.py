"""What a new school starts with: Ethiopian levels (KG, 1-6, 7-8, 9-12), subjects, marking, terms and rules.

These are starting lists. Each school can change them in School setup; the education bureau's current list decides.
"""
import datetime

from django.utils import timezone

from .models import LEVELS, AcademicYear, Campus, Curriculum, GradeBand, GradeLevel, GradingScale, Section, Stream, Subject, Term, stage_of

SUBJECTS = {
    "AFO": "Afaan Oromoo", "AMH": "Amharic", "ENG": "English", "MAT": "Mathematics", "PHY": "Physics", "CHE": "Chemistry", "BIO": "Biology",
    "GEO": "Geography", "HIS": "History", "ECO": "Economics", "CIT": "Citizenship Education", "ICT": "Information Technology",
    "HPE": "Health and Physical Education", "ENV": "Environmental Science", "ART": "Performing and Visual Arts", "MOR": "Moral Education",
    "GSC": "General Science", "SOC": "Social Studies", "CTE": "Career and Technical Education",
    "KLA": "Language and Literacy", "KNU": "Numbers and Shapes", "KEN": "My Environment", "KAR": "Art, Music and Play", "KHE": "Health and Habits",
}
BY_STAGE = {
    "kg": ["KLA", "KNU", "KEN", "KAR", "KHE"],
    "primary": ["AFO", "AMH", "ENG", "MAT", "ENV", "MOR", "ART", "HPE"],
    "middle": ["AFO", "AMH", "ENG", "MAT", "GSC", "SOC", "CIT", "CTE", "ICT", "ART", "HPE"],
    "secondary": ["AFO", "AMH", "ENG", "MAT", "PHY", "CHE", "BIO", "GEO", "HIS", "ECO", "CIT", "ICT", "HPE"],
}
STREAMS = {"Natural Science": ["AFO", "ENG", "MAT", "PHY", "CHE", "BIO", "ICT"], "Social Science": ["AFO", "ENG", "MAT", "GEO", "HIS", "ECO", "ICT"]}
NUMBER_BANDS = [("A", 90, 4, "Excellent"), ("B", 80, 3, "Very good"), ("C", 60, 2, "Good"), ("D", 50, 1, "Satisfactory"), ("F", 0, 0, "Fail")]
KG_BANDS = [("A", 90, 4, "Excellent"), ("B", 75, 3, "Very good"), ("C", 60, 2, "Good"), ("D", 0, 1, "Needs more practice")]
PLAN = [("Test 1", "test", 10, 10), ("Assignment", "assignment", 10, 10), ("Mid exam", "mid", 50, 30), ("Final exam", "final", 100, 50)]


def scale(name, pass_mark, bands):
    row, new = GradingScale.objects.get_or_create(name=name, defaults={"pass_mark": pass_mark})
    if new:
        GradeBand.objects.bulk_create([GradeBand(scale=row, letter=l, min_score=low, point=p, remark=r) for l, low, p, r in bands])
    return row


def sync_levels(school):
    """Make the grade list match the levels the school offers. A level that already has records stays."""
    wanted = {order: name for order, name in LEVELS if school.from_level <= order <= school.to_level}
    have = {g.order: g for g in GradeLevel.objects.all()}
    kg = scale("Kindergarten letters", 0, KG_BANDS) if any(o < 1 for o in wanted) else None
    for order, name in wanted.items():
        if order not in have:
            GradeLevel.objects.create(
                order=order, name=name, uses_streams=order >= 11,
                marking="letter" if order < 1 else "number", grading_scale=kg if order < 1 else None,
            )
    removed = []
    for order, grade in have.items():
        if order not in wanted and not (grade.sections.exists() or grade.curriculum.exists() or _used(grade)):
            removed.append(grade.name)
            grade.delete()
    # Students graduate from the last grade. A higher grade that still has classes this year stays the last one.
    higher = GradeLevel.objects.filter(order__gt=school.to_level, sections__in=Section.objects.exclude(year__status="closed")).order_by("-order").first()
    GradeLevel.objects.update(is_final=False)
    GradeLevel.objects.filter(order=higher.order if higher else school.to_level).update(is_final=True)
    if school.to_level >= 11:
        for name in STREAMS:
            Stream.objects.get_or_create(name=name)
    return removed


def _used(grade):
    from students.models import Application, Enrollment

    return Enrollment.objects.filter(grade_level=grade).exists() or Application.objects.filter(grade_level=grade).exists()


def fill_subjects(year, grades=None):
    """The usual subjects of each grade that has none yet in this year. Returns how many were added."""
    have = {s.code: s for s in Subject.objects.all()}
    names = {s.name.lower(): s for s in have.values()}

    def subject(code):
        if code not in have:
            have[code] = names.get(SUBJECTS[code].lower()) or Subject.objects.create(code=code, name=SUBJECTS[code])
        return have[code]

    added = 0
    for grade in grades if grades is not None else GradeLevel.objects.all():
        if Curriculum.objects.filter(year=year, grade_level=grade).exists():
            continue
        groups = [(None, BY_STAGE[grade.stage])] if not grade.uses_streams else [
            (Stream.objects.get_or_create(name=name)[0], codes) for name, codes in STREAMS.items()]
        for stream, codes in groups:
            for code in codes:
                Curriculum.objects.create(year=year, grade_level=grade, stream=stream, subject=subject(code), weekly_periods=5 if code in ("MAT", "ENG", "AFO", "KLA") else 3)
                added += 1
    return added


def fill_rules(year):
    """Assessment plan and promotion rules, for what is still missing."""
    from assessment.models import AssessmentType, PromotionRule

    if not AssessmentType.objects.filter(year=year, grade_level=None, subject=None).exists():
        for i, (name, kind, out_of, weight) in enumerate(PLAN, 1):
            AssessmentType.objects.create(year=year, name=name, kind=kind, max_mark=out_of, weight=weight, sequence=i)
    PromotionRule.objects.get_or_create(year=year, grade_level=None)
    for grade in GradeLevel.objects.all():
        if grade.stage == "kg":
            if not AssessmentType.objects.filter(year=year, grade_level=grade).exists():
                AssessmentType.objects.create(year=year, grade_level=grade, name="Teacher's observation", kind="participation", max_mark=100, weight=100)
            PromotionRule.objects.get_or_create(year=year, grade_level=grade, defaults={"automatic": True})
        elif grade.order in (6, 8):
            PromotionRule.objects.get_or_create(year=year, grade_level=grade, defaults={"needs_exam": True})


def school_year_dates(today=None):
    """(E.C. year, first day, last day) of the Ethiopian school year that holds the date."""
    today = today or timezone.localdate()
    start = today.year if today.month >= 9 else today.year - 1
    return start - 7, datetime.date(start, 9, 14), datetime.date(start + 1, 7, 7)


def first_year():
    ec, start, end = school_year_dates()
    year = AcademicYear.objects.create(name=f"{ec} E.C.", start_date=start, end_date=end, status="active", grading_scale=GradingScale.objects.get(name="Default scale"))
    Term.objects.create(year=year, name="Semester 1", sequence=1, start_date=start, end_date=datetime.date(end.year, 1, 31), weight=50)
    Term.objects.create(year=year, name="Semester 2", sequence=2, start_date=datetime.date(end.year, 2, 8), end_date=end, weight=50)
    return year


def basics(school):
    """Everything that does not depend on a year. Run inside `in_school(school)`."""
    from hr.models import TaxBand
    from operations.models import CertificateTemplate

    Campus.objects.create(name="Main campus", code="MAIN")
    scale("Default scale", 50, NUMBER_BANDS)
    sync_levels(school)
    if not TaxBand.objects.exists():
        # Monthly employment income tax, Proclamation 1395/2025.
        TaxBand.objects.bulk_create([TaxBand(above=a, rate=r) for a, r in ((0, 0), (2000, 15), (4000, 20), (7000, 25), (10000, 30), (14000, 35))])
    if not CertificateTemplate.objects.exists():
        from importlib import import_module

        for name, title, text in import_module("operations.migrations.0002_certificates").TEMPLATES:
            CertificateTemplate.objects.create(name=name, title=title, text=text)


def start_school(school):
    """A new school can register students at once: levels, subjects, this year, plan and rules are ready."""
    basics(school)
    year = first_year()
    fill_subjects(year)
    fill_rules(year)
    return year
