"""End-to-end tests: one school year from application to the next grade.   python manage.py test"""
import datetime
import io
from decimal import Decimal
from types import SimpleNamespace as NS

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from academics.models import AcademicYear, Curriculum, GradeLevel, School, Section, TeachingAssignment, Term
from accounts.management.commands.setup_demo import Command
from accounts.models import AuditLog, Role, User, UserRole
from accounts.tenancy import ScopedQuerySet, in_school
from assessment import engine
from assessment.models import AnnualResult, AssessmentType, MarkSheet, PromotionRule, SubjectResult, TermResult
from attendance.models import AttendanceRecord
from config.ethiopian import to_ethiopian
from students.models import Application, Enrollment, Guardian, Student, normalize_phone

D = datetime.date


class CalculationTests(SimpleTestCase):
    plan = [NS(id=1, max_mark=Decimal(20), weight=Decimal(40)), NS(id=2, max_mark=Decimal(50), weight=Decimal(60))]

    def total(self, marks, policy="incomplete"):
        return engine.subject_total(self.plan, marks, policy)

    def test_weighted_score(self):
        self.assertEqual(self.total({1: ("scored", Decimal(15)), 2: ("scored", Decimal(40))}), ("complete", Decimal("78.00"), Decimal("78.00")))

    def test_missing_and_absent_never_become_zero(self):
        self.assertEqual(self.total({1: ("scored", Decimal(15))})[0::2], ("incomplete", None))
        self.assertEqual(self.total({1: ("scored", Decimal(15)), 2: ("absent", None)})[0::2], ("incomplete", None))

    def test_absent_is_zero_only_when_the_school_says_so(self):
        self.assertEqual(self.total({1: ("scored", Decimal(15)), 2: ("absent", None)}, "zero")[2], Decimal("30.00"))

    def test_exempt_assessment_is_left_out(self):
        self.assertEqual(self.total({1: ("scored", Decimal(15)), 2: ("exempt", None)})[2], Decimal("75.00"))
        self.assertEqual(self.total({1: ("exempt", None), 2: ("exempt", None)})[0], "exempt")

    def test_ranks(self):
        scores = {"a": 90, "b": 80, "c": 90, "d": 70}
        self.assertEqual(engine.ranks(scores, "competition"), {"a": 1, "c": 1, "b": 3, "d": 4})
        self.assertEqual(engine.ranks(scores, "dense"), {"a": 1, "c": 1, "b": 2, "d": 3})

    def test_promotion_rule(self):
        rule = PromotionRule(school_id=1)
        def go(average, failed=0, attendance=90, final=False, incomplete=(), must=()):
            for f in ("min_average", "conditional_min_average", "min_attendance"):
                setattr(rule, f, Decimal(getattr(rule, f)))
            return engine.suggest(rule, average=Decimal(average), failed=failed, failed_must_pass=must, attendance=Decimal(attendance), is_final=final, incomplete=incomplete)[0]
        self.assertEqual(go(50, 2), "promoted")
        self.assertEqual(go(60, 3), "conditional")
        self.assertEqual(go(46), "conditional")
        self.assertEqual(go("44.99"), "repeat")
        self.assertEqual(go(80, attendance=74), "repeat")
        self.assertEqual(go(80, 1, must=["Mathematics"]), "repeat")
        self.assertEqual(go(80, final=True), "graduated")
        self.assertEqual(go(46, final=True), "repeat")
        self.assertEqual(go(80, incomplete=["English"]), "incomplete")

    def test_ethiopian_dates(self):
        for g, e in [(D(2026, 9, 11), (2019, 1, 1)), (D(2023, 9, 11), (2015, 13, 6)), (D(2023, 9, 12), (2016, 1, 1)),
                     (D(2024, 9, 10), (2016, 13, 5)), (D(2027, 1, 7), (2019, 4, 29)), (D(2000, 1, 1), (1992, 4, 22))]:
            self.assertEqual(to_ethiopian(g), e)

    def test_phone(self):
        for text in ("0911 234 567", "911234567", "+251911234567", "251-911-234567"):
            self.assertEqual(normalize_phone(text), "+251911234567")


class SchoolYearTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        setup = Command()
        setup.basics()
        for name, roles in {"boss": ["principal"], "dean": ["director"], "desk": ["registrar"], "root": ["admin"], "t1": ["teacher"], "t2": ["teacher"]}.items():
            setup.user(name, name.title(), "Test", roles)
        t1, t2 = User.objects.get(username="t1"), User.objects.get(username="t2")
        today = timezone.localdate()
        cls.year = AcademicYear.objects.create(name="Y1", start_date=today - datetime.timedelta(days=100), end_date=today + datetime.timedelta(days=200), grading_scale=setup.scale, status="active")
        cls.terms = [
            Term.objects.create(year=cls.year, name="S1", sequence=1, start_date=cls.year.start_date, end_date=today, weight=40),
            Term.objects.create(year=cls.year, name="S2", sequence=2, start_date=today + datetime.timedelta(days=1), end_date=cls.year.end_date, weight=60),
        ]
        cls.grade = GradeLevel.objects.get(order=9)
        cls.section = Section.objects.create(year=cls.year, grade_level=cls.grade, name="A", capacity=5, homeroom_teacher=t1)
        for code, teacher, credit in (("MAT", t1, 2), ("ENG", t2, 1)):
            c = Curriculum.objects.create(year=cls.year, grade_level=cls.grade, subject=setup.subjects[code], credit=credit)
            TeachingAssignment.objects.create(section=cls.section, curriculum=c, teacher=teacher)
        AssessmentType.objects.create(year=cls.year, name="Test", kind="test", max_mark=20, weight=40, sequence=1)
        AssessmentType.objects.create(year=cls.year, name="Final", kind="final", max_mark=100, weight=60, sequence=2)
        PromotionRule.objects.create(year=cls.year, max_failed=0, conditional_max_failed=1)

    def as_(self, username):
        client = APIClient()
        client.force_login(User.objects.get(username=username))
        return client

    def ok(self, response, code=200):
        self.assertEqual(response.status_code, code, getattr(response, "data", response))
        return getattr(response, "data", response)

    def admit(self, first, father, phone, **extra):
        desk = self.as_("desk")
        a = self.ok(desk.post("/api/applications", {"year": self.year.id, "grade_level": self.grade.id, "first_name": first, "father_name": father, "sex": "F",
            "birth_date": "2011-03-04", "guardian_name": father, "guardian_phone": phone, "guardian_relationship": "father", **extra}, format="json"), 201)
        self.ok(desk.post(f"/api/applications/{a['id']}/move", {"status": "offered"}, format="json"))
        return self.ok(desk.post(f"/api/applications/{a['id']}/enroll", {"section": self.section.id}, format="json"), 201)

    def enter(self, sheet, marks):
        """marks: {enrollment_id: [test, final]}"""
        client = self.as_(sheet.assignment.teacher.username)
        ids = [a.id for a in sheet.assessments.all()]
        cells = [{"enrollment": e, "assessment": ids[i], **(v if isinstance(v, dict) else {"status": "scored", "score": v})} for e, row in marks.items() for i, v in enumerate(row)]
        return client.put(f"/api/sheets/{sheet.id}/marks", {"marks": cells}, format="json")

    def finish(self, sheet):
        for who, step in ((sheet.assignment.teacher.username, "submit"), ("dean", "review"), ("boss", "approve")):
            self.ok(self.as_(who).post(f"/api/sheets/{sheet.id}/move", {"step": step}, format="json"))

    def test_registration_to_next_grade(self):
        desk, dean, boss, t1 = (self.as_(u) for u in ("desk", "dean", "boss", "t1"))
        a, b, c = self.admit("Hana", "Girma", "0911000001"), self.admit("Lensa", "Tolosa", "0911000002"), self.admit("Sara", "Alemu", "0911000001")
        self.assertEqual(len(a["logins"]), 2)
        self.assertEqual(len(c["logins"]), 1, "brother or sister: the same parent login is reused")
        self.assertEqual(Guardian.objects.count(), 2)
        ea, eb, ec = (Enrollment.objects.get(student_id=x["student"]).id for x in (a, b, c))

        # The same person cannot be registered twice by accident.
        again = self.ok(desk.post("/api/applications", {"year": self.year.id, "grade_level": self.grade.id, "first_name": "hana", "father_name": "girma", "sex": "F",
            "birth_date": "2011-03-04", "guardian_name": "x", "guardian_phone": "0911000009"}, format="json"), 201)
        self.ok(desk.post(f"/api/applications/{again['id']}/move", {"status": "offered"}, format="json"))
        self.assertIn("duplicates", self.ok(desk.post(f"/api/applications/{again['id']}/enroll", {}, format="json"), 400))

        # Attendance
        day = timezone.localdate()
        day -= datetime.timedelta(days=1 if day.weekday() == 6 else 0)
        rows = [{"enrollment": e, "status": s} for e, s in ((ea, "present"), (eb, "absent"), (ec, "late"))]
        self.ok(t1.put("/api/attendance", {"section": self.section.id, "date": str(day), "rows": rows}, format="json"))
        parent = Guardian.objects.get(phone="+251911000002").user
        self.assertEqual(parent.notifications.filter(title__contains="absent").count(), 1)
        self.ok(t1.put("/api/attendance", {"section": self.section.id, "date": str(day), "rows": rows}, format="json"))
        self.assertEqual(parent.notifications.filter(title__contains="absent").count(), 1, "saving twice must not alert twice")
        old_day = day - datetime.timedelta(days=10)
        old_day -= datetime.timedelta(days=1 if old_day.weekday() == 6 else 0)
        late = {"section": self.section.id, "date": str(old_day), "rows": rows}
        self.ok(t1.put("/api/attendance", late, format="json"), 403)
        self.ok(dean.put("/api/attendance", late, format="json"), 400)
        self.ok(dean.put("/api/attendance", {**late, "reason": "Paper register"}, format="json"))
        AttendanceRecord.objects.filter(enrollment_id=eb, status="absent").update(status="present")

        # Semester 1
        self.assertEqual(self.ok(dean.post("/api/sheets/prepare", {"term": self.terms[0].id}, format="json"))["created"], 2)
        eng, mat = MarkSheet.objects.filter(term=self.terms[0]).order_by("assignment__curriculum__subject__name")
        self.ok(self.enter(mat, {ea: [21, 50]}), 400)      # above the maximum
        self.ok(self.enter(mat, {ea: [-1, 50]}), 400)
        self.ok(self.enter(mat, {ea: ["NaN", 50]}), 400)
        self.ok(self.as_("t2").get(f"/api/sheets/{mat.id}/grid"), 404)   # another teacher's class
        self.ok(self.enter(mat, {ea: [18, 90], eb: [10, 45]}))
        self.ok(t1.post(f"/api/sheets/{mat.id}/move", {"step": "submit"}, format="json"), 400)  # Sara has no marks
        self.ok(self.enter(mat, {ec: [16, {"status": "absent"}]}))
        self.ok(t1.post("/api/results/section/publish", {"section": self.section.id, "term": self.terms[0].id}, format="json"), 403)
        self.finish(mat)
        self.ok(self.enter(mat, {ea: [20, 100]}), 400)     # locked after submission
        self.ok(boss.post("/api/results/section/publish", {"section": self.section.id, "term": self.terms[0].id}, format="json"), 400)  # English missing
        self.ok(self.enter(eng, {ea: [10, 60], eb: [12, 60], ec: [20, 80]}))
        self.finish(eng)
        family = APIClient()
        family.force_login(Guardian.objects.get(phone="+251911000001").user)
        hidden = self.ok(family.get(f"/api/results/student/{a['student']}"))["years"][0]["terms"][0]
        self.assertEqual((hidden["result"], hidden["subjects"]), (None, []))
        self.ok(family.get(f"/api/results/student/{b['student']}"), 404)  # not their child
        self.ok(family.get("/api/students"), 403)
        self.ok(t1.put("/api/results/section/comments", {"section": self.section.id, "term": self.terms[0].id, "rows": [{"enrollment": ea, "conduct": "A", "comment": "Good ሰላም"}]}, format="json"))
        self.ok(boss.post("/api/results/section/publish", {"section": self.section.id, "term": self.terms[0].id}, format="json"))
        shown = self.ok(family.get(f"/api/results/student/{a['student']}"))["years"][0]["terms"][0]
        # Maths 18/20*40 + 90/100*60 = 90; English 20 + 36 = 56; credits 2 and 1 -> 78.67
        self.assertEqual({s["name"]: s["total"] for s in shown["subjects"]}, {"Mathematics": Decimal(90), "English": Decimal(56)})
        self.assertEqual((shown["result"]["average"], shown["result"]["rank"], shown["result"]["ranked_of"]), (Decimal("78.67"), 1, 2))
        sara = TermResult.objects.get(enrollment_id=ec, term=self.terms[0])
        self.assertEqual((sara.average, sara.rank, sara.incomplete), (None, None, 1))

        # Correction after publication: make-up exam for Sara
        final = mat.assessments.last()
        ask = {"assessment": final.id, "enrollment": ec, "new_status": "scored", "new_score": 100, "reason": "Make-up exam"}
        self.ok(self.as_("t2").post("/api/corrections", ask, format="json"), 403)
        fix = self.ok(t1.post("/api/corrections", ask, format="json"), 201)
        self.ok(t1.post(f"/api/corrections/{fix['id']}/decide", {"approve": True}, format="json"), 403)
        self.ok(dean.post(f"/api/corrections/{fix['id']}/decide", {"approve": True}, format="json"))
        sara.refresh_from_db()
        # Maths 32 + 60 = 92, English 88 -> (184 + 88) / 3 = 90.67, now first
        self.assertEqual((sara.average, sara.rank), (Decimal("90.67"), 1))
        self.assertEqual(TermResult.objects.get(enrollment_id=ea, term=self.terms[0]).rank, 2)
        log = AuditLog.objects.get(action="correction_approved")
        self.assertEqual((log.before["status"], log.after["mark"]), ("absent", 100.0))

        # Promotion needs every term
        body = {"section": self.section.id}
        self.ok(dean.post("/api/promotion/calculate", body, format="json"), 400)
        self.ok(dean.post("/api/sheets/prepare", {"term": self.terms[1].id}, format="json"))
        eng, mat = MarkSheet.objects.filter(term=self.terms[1]).order_by("assignment__curriculum__subject__name")
        self.ok(self.enter(mat, {ea: [16, 80], eb: [8, 40], ec: [20, 95]}))
        self.ok(self.enter(eng, {ea: [16, 70], eb: [14, 70], ec: [18, 90]}))
        self.finish(mat), self.finish(eng)
        self.ok(boss.post("/api/results/section/publish", {"section": self.section.id, "term": self.terms[1].id}, format="json"))
        self.ok(dean.post("/api/promotion/calculate", body, format="json"))
        hana, lensa = AnnualResult.objects.get(enrollment_id=ea), AnnualResult.objects.get(enrollment_id=eb)
        # Hana maths 90*.4 + 80*.6 = 84, English 56*.4 + 74*.6 = 66.8 -> (168 + 66.8) / 3 = 78.27
        self.assertEqual((hana.average, hana.decision, hana.rank), (Decimal("78.27"), "promoted", 2))
        # Lensa maths 47*.4 + 40*.6 = 42.8 (fail), English 60*.4 + 70*.6 = 66 -> 50.53 with one failed subject
        self.assertEqual((lensa.average, lensa.failed, lensa.decision), (Decimal("50.53"), 1, "conditional"))
        self.ok(dean.post("/api/promotion/decide", {"result": lensa.id, "decision": "repeat"}, format="json"), 400)
        self.ok(dean.post("/api/promotion/decide", {"result": lensa.id, "decision": "repeat", "reason": "Agreed with the parents"}, format="json"))
        self.ok(dean.post("/api/promotion/approve", body, format="json"), 403)
        self.ok(boss.post("/api/promotion/approve", body, format="json"))
        lensa.refresh_from_db()
        self.assertEqual((lensa.decision, lensa.state), ("repeat", "approved"))
        self.ok(boss.post("/api/promotion/apply", body, format="json"), 400)  # no next year yet

        # Next year
        grade10 = GradeLevel.objects.get(order=10)
        Section.objects.create(year=self.year, grade_level=grade10, name="A", capacity=5)
        start = self.year.end_date + datetime.timedelta(days=60)
        new = self.ok(boss.post(f"/api/years/{self.year.id}/copy", {"name": "Y2", "start_date": str(start), "end_date": str(start + datetime.timedelta(days=300))}, format="json"), 201)
        self.assertEqual(TeachingAssignment.objects.filter(section__year_id=new["id"]).count(), 2)
        self.assertEqual(self.section.assignments.count(), 2)
        self.ok(boss.post(f"/api/years/{self.year.id}/close", {}, format="json"), 400)
        self.assertEqual(self.ok(boss.post("/api/promotion/apply", body, format="json")), {"moved": 3, "graduated": 0, "without_section": 0})
        placed = {e.student_id: (e.grade_level.order, e.section.name, e.entry) for e in Enrollment.objects.filter(year_id=new["id"])}
        self.assertEqual(placed, {a["student"]: (10, "A", "promoted"), b["student"]: (9, "A", "repeat"), c["student"]: (10, "A", "promoted")})
        self.ok(boss.post("/api/promotion/apply", body, format="json"), 400)  # never twice

        # Printing, then the old year is read-only
        self.assertTrue(family.get(f"/api/report-cards/{ea}").content.startswith(b"%PDF"))
        self.assertTrue(boss.get(f"/api/report-cards/section?section={self.section.id}").content.startswith(b"%PDF"))
        self.assertTrue(desk.get(f"/api/transcripts/{a['student']}").content.startswith(b"%PDF"))
        self.ok(family.get(f"/api/transcripts/{a['student']}"), 403)
        self.ok(boss.post(f"/api/years/{self.year.id}/close", {}, format="json"))
        self.ok(boss.post(f"/api/years/{new['id']}/activate", {}, format="json"))
        self.ok(t1.post("/api/corrections", ask, format="json"), 400)
        self.ok(boss.patch(f"/api/terms/{self.terms[0].id}", {"name": "X"}, format="json"), 400)

    def test_guardian_with_blocked_access_sees_nothing(self):
        a = self.admit("Hana", "Girma", "0911000001")
        desk = self.as_("desk")
        second = self.ok(desk.post(f"/api/students/{a['student']}/guardians", {"name": "Almaz", "phone": "0922000000", "relationship": "mother"}, format="json"))
        self.ok(desk.post(f"/api/students/{a['student']}/logins", {}, format="json"))
        mother = APIClient()
        mother.force_login(Guardian.objects.get(phone="+251922000000").user)
        self.assertEqual(len(self.ok(mother.get("/api/portal/children"))), 1)
        self.ok(desk.post(f"/api/students/{a['student']}/guardians", {"link": second["id"], "portal_access": False}, format="json"))
        self.assertEqual(self.ok(mother.get("/api/portal/children")), [])
        self.ok(mother.get(f"/api/results/student/{a['student']}"), 404)

    def test_a_person_with_two_roles_cannot_approve_own_marks(self):
        a = self.admit("Hana", "Girma", "0911000001")
        t1 = User.objects.get(username="t1")
        t1.role_links.create(role="principal")
        self.ok(self.as_("dean").post("/api/sheets/prepare", {"term": self.terms[0].id}, format="json"))
        sheet = MarkSheet.objects.get(term=self.terms[0], assignment__teacher=t1)
        self.ok(self.enter(sheet, {Enrollment.objects.get(student_id=a["student"]).id: [10, 50]}))
        client = self.as_("t1")
        self.ok(client.post(f"/api/sheets/{sheet.id}/move", {"step": "submit"}, format="json"))
        self.ok(client.post(f"/api/sheets/{sheet.id}/move", {"step": "review"}, format="json"), 403)

    def test_duplicate_setup_records_are_refused(self):
        dean = self.as_("dean")
        self.ok(dean.post("/api/promotion-rules", {"year": self.year.id, "min_average": 60}, format="json"), 400)
        self.ok(dean.post("/api/sections", {"year": self.year.id, "grade_level": self.grade.id, "name": "A"}, format="json"), 400)
        self.ok(dean.post("/api/sections", {"year": self.year.id, "grade_level": self.grade.id, "name": "B"}, format="json"), 201)
        self.ok(dean.post("/api/assessment-types", {"year": self.year.id, "name": "Extra", "kind": "quiz", "max_mark": 5, "weight": 5}, format="json"), 400)
        self.ok(self.as_("t1").post("/api/sections", {"year": self.year.id, "grade_level": self.grade.id, "name": "C"}, format="json"), 403)

    def test_import(self):
        desk = self.as_("desk")
        head = "first_name,father_name,grandfather_name,sex,birth_date,grade,section,stream,guardian_name,guardian_phone,guardian_relationship,mother_name,address,previous_school\n"
        good = "ሃና,Girma,,F,2011-01-02,Grade 9,A,,Girma,0911000001,father,,,\nAbdi,Dinka,,M,2011-01-02,Grade 9,A,,Dinka,0911000002,father,,,\n"
        def send(text, **extra):
            return desk.post("/api/students/import", {"year": self.year.id, "file": SimpleUploadedFile("s.csv", text.encode("utf-8-sig")), **extra})
        report = self.ok(send(head + good + "Bad,,,X,yesterday,Grade 99,A,,,12,father,,,\n", ))
        self.assertEqual((report["errors"], report["saved"], Student.objects.count()), (1, False, 0))
        self.ok(send(head + good, commit=1))
        self.assertEqual(Student.objects.count(), 2)
        self.assertEqual(self.ok(send(head + good))["errors"], 2, "already registered")

    def test_public_form_and_login_protection(self):
        web = APIClient(enforce_csrf_checks=True)
        body = {"year": self.year.id, "grade_level": self.grade.id, "first_name": "Hana", "father_name": "Girma", "sex": "F", "birth_date": "2011-01-01", "guardian_name": "Girma", "guardian_phone": "0911000001", "status": "offered", "entrance_score": 99}
        self.ok(web.post("/api/public/apply", body, format="json"), 201)
        a = Application.objects.get()
        self.assertEqual((a.status, a.entrance_score), ("submitted", None))
        self.ok(web.get("/api/students"), 401)
        self.assertEqual(web.post("/api/auth/login", {"username": "boss", "password": "x"}, format="json").status_code, 403)
        web = APIClient()
        for _ in range(5):
            self.ok(web.post("/api/auth/login", {"username": "boss", "password": "x"}, format="json"), 400)
        self.assertIn("Too many", str(web.post("/api/auth/login", {"username": "boss", "password": "School@2019"}, format="json").data))

    def test_capacity_and_leaving(self):
        Section.objects.filter(pk=self.section.pk).update(capacity=1)
        a = self.admit("Hana", "Girma", "0911000001")
        desk = self.as_("desk")
        b = self.ok(desk.post("/api/applications", {"year": self.year.id, "grade_level": self.grade.id, "first_name": "B", "father_name": "C", "sex": "M", "birth_date": "2011-01-01", "guardian_name": "C", "guardian_phone": "0911000003"}, format="json"), 201)
        self.ok(desk.post(f"/api/applications/{b['id']}/move", {"status": "offered"}, format="json"))
        self.ok(desk.post(f"/api/applications/{b['id']}/enroll", {"section": self.section.id}, format="json"), 400)
        self.assertEqual(Student.objects.count(), 1, "a failed enrollment leaves nothing behind")
        self.ok(desk.post(f"/api/students/{a['student']}/leave", {"kind": "transferred", "reason": "Family moved"}, format="json"))
        self.assertEqual(Student.objects.get().status, "transferred")
        self.ok(desk.delete(f"/api/students/{a['student']}"), 405)


class OfficeTests(TestCase):
    """Fees, front office, library and class work on the demo school."""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        from django.test import override_settings

        with override_settings(DEBUG=True):
            call_command("setup_demo", "--single", stdout=io.StringIO())
        cls.year = AcademicYear.objects.get(status="active")
        # Student 5 has not paid; 4 paid a part.
        cls.owing, cls.part = Student.objects.order_by("id")[4], Student.objects.order_by("id")[3]

    def as_(self, name):
        client = APIClient()
        client.force_login(User.objects.get(username=name))
        return client

    def ok(self, response, code=200):
        self.assertEqual(response.status_code, code, getattr(response, "data", response))
        return getattr(response, "data", response)

    def account(self, student, who="accountant"):
        return self.ok(self.as_(who).get(f"/api/fees/student/{student.pk}"))

    def pay(self, student, amount, key, code=201, **extra):
        body = {"student": student.pk, "amount": amount, "method": "cash", "key": key, **extra}
        return self.ok(self.as_("accountant").post("/api/payments", body, format="json"), code)

    def test_payment_partial_double_click_and_credit(self):
        self.assertEqual(self.account(self.owing)["balance"], Decimal(5300))
        a = self.pay(self.owing, "1000.50", "key-000001")
        self.assertEqual(self.account(self.owing)["balance"], Decimal("4299.50"))
        b = self.pay(self.owing, "1000.50", "key-000001", 200)
        self.assertEqual(a["receipt_no"], b["receipt_no"])
        self.assertEqual(self.account(self.owing)["balance"], Decimal("4299.50"))
        self.pay(self.owing, 5000, "key-000002")
        now = self.account(self.owing)
        self.assertEqual((now["balance"], now["credit"]), (0, Decimal("700.50")))
        # The credit is used by the next invoice.
        bus = self.ok(self.as_("accountant").get("/api/fee-plans"))
        bus = next(p for p in bus if p["optional"])
        self.ok(self.as_("accountant").post(f"/api/fee-plans/{bus['id']}/bill", {"student": self.owing.pk}, format="json"))
        now = self.account(self.owing)
        self.assertEqual((now["balance"], now["credit"]), (Decimal("499.50"), 0))
        self.ok(self.as_("accountant").post(f"/api/fee-plans/{bus['id']}/bill", {"student": self.owing.pk}, format="json"), 400)
        for bad in (0, -5, "abc", "1.234", "NaN"):
            self.pay(self.owing, bad, "key-bad-00001", 400)
        self.pay(self.owing, 5, "key-000003", 400, method="telebirr")
        self.pay(self.owing, 5, "key-000004", 201, method="telebirr", reference="TX1")
        self.pay(self.part, 5, "key-000005", 400, method="telebirr", reference="tx1")

    def test_reversal_needs_principal_and_restores_the_balance(self):
        p = self.pay(self.owing, 5300, "key-000010")
        self.ok(self.as_("accountant").post(f"/api/payments/{p['id']}/reverse", {"reason": "x"}, format="json"), 403)
        self.ok(self.as_("principal").post(f"/api/payments/{p['id']}/reverse", {}, format="json"), 400)
        self.ok(self.as_("principal").post(f"/api/payments/{p['id']}/reverse", {"reason": "Cheque returned"}, format="json"))
        self.assertEqual(self.account(self.owing)["balance"], Decimal(5300))
        self.assertTrue(self.as_("accountant").get(f"/api/fees/receipt/{p['id']}").content.startswith(b"%PDF"))

    def test_fine_discount_adjustment_and_cancel(self):
        clerk, boss = self.as_("accountant"), self.as_("principal")
        plan = next(p for p in self.ok(clerk.get("/api/fee-plans")) if not p["optional"])
        self.ok(clerk.patch(f"/api/fee-plans/{plan['id']}", {"name": "x"}, format="json"), 400)
        self.ok(clerk.post(f"/api/fee-plans/{plan['id']}/fines", {}, format="json"))
        self.assertEqual(self.ok(clerk.post(f"/api/fee-plans/{plan['id']}/fines", {}, format="json"))["invoices"], 0, "only one fine")
        now = self.account(self.owing)
        self.assertEqual(now["balance"], Decimal(5400))
        invoice = now["invoices"][0]["id"]
        adj = self.ok(clerk.post("/api/adjustments", {"invoice": invoice, "kind": "credit", "amount": 400, "reason": "Hardship"}, format="json"), 201)
        self.assertEqual(self.account(self.owing)["balance"], Decimal(5400), "nothing changes before approval")
        self.ok(clerk.post(f"/api/adjustments/{adj['id']}/decide", {"approve": True}, format="json"), 403)
        self.ok(boss.post(f"/api/adjustments/{adj['id']}/decide", {"approve": True}, format="json"))
        self.assertEqual(self.account(self.owing)["balance"], Decimal(5000))
        big = self.ok(clerk.post("/api/adjustments", {"invoice": invoice, "kind": "credit", "amount": 9999, "reason": "x"}, format="json"), 201)
        self.ok(boss.post(f"/api/adjustments/{big['id']}/decide", {"approve": True}, format="json"), 400)
        d = self.ok(clerk.post("/api/discounts", {"student": self.owing.pk, "year": self.year.pk, "kind": "hardship", "percent": 25, "reason": "x"}, format="json"), 201)
        self.ok(boss.post(f"/api/discounts/{d['id']}/decide", {"approve": True}, format="json"))
        head = self.ok(clerk.get("/api/fee-heads"))[0]["id"]
        new = self.ok(clerk.post("/api/fee-plans", {"year": self.year.pk, "name": "Trip", "due_date": "2040-01-01", "lines": [{"head": head, "amount": "99.99"}]}, format="json"), 201)
        self.ok(clerk.post(f"/api/fee-plans/{new['id']}/bill", {}, format="json"))
        trip = next(i for i in self.account(self.owing)["invoices"] if i["plan_name"] == "Trip")
        self.assertEqual((trip["discount"], trip["balance"]), (Decimal("25.00"), Decimal("74.99")))
        self.ok(boss.post(f"/api/invoices/{trip['id']}/cancel", {"reason": "Trip stopped"}, format="json"))
        self.assertEqual(self.account(self.owing)["balance"], Decimal(5000))

    def test_who_can_see_money(self):
        for name in ("alemitu", "librarian", "receptionist", "registrar", "parent"):
            self.ok(self.as_(name).get("/api/payments"), 403)
            self.ok(self.as_(name).get("/api/finance/report"), 403)
        child = Student.objects.order_by("id").first()
        self.account(child, "parent")
        self.ok(self.as_("parent").get(f"/api/fees/student/{self.owing.pk}"), 404)
        self.ok(self.as_("alemitu").get(f"/api/fees/student/{child.pk}"), 404)
        self.ok(self.as_("principal").post("/api/payments", {}, format="json"), 403)
        self.ok(self.as_("parent").get("/api/lookup/students?q=a"), 403)
        self.assertTrue(self.ok(self.as_("librarian").get("/api/lookup/students?q=a")))

    def test_income_and_expenses(self):
        clerk = self.as_("accountant")
        today = str(timezone.localdate())
        cat = self.ok(clerk.get("/api/ledger-categories?kind=expense"))[0]["id"]
        before = self.ok(clerk.get(f"/api/finance/report?from={today}&to={today}"))
        e = self.ok(clerk.post("/api/ledger", {"category": cat, "title": "Water", "amount": 100, "date": today}, format="json"), 201)
        after = self.ok(clerk.get(f"/api/finance/report?from={today}&to={today}"))
        self.assertEqual(after["net"], before["net"] - 100)
        self.ok(clerk.delete(f"/api/ledger/{e['id']}"), 405)
        self.ok(clerk.post(f"/api/ledger/{e['id']}/void", {"reason": "Typed twice"}, format="json"))
        self.assertEqual(self.ok(clerk.get(f"/api/finance/report?from={today}&to={today}"))["net"], before["net"])

    def test_library(self):
        desk, today = self.as_("librarian"), timezone.localdate()
        School.objects.update(library_fine=2, library_max_loans=1)
        book = self.ok(desk.post("/api/books", {"title": "Atlas", "copies": 1}, format="json"), 201)["id"]
        body = {"book": book, "student": self.owing.pk, "due_on": str(today)}
        loan = self.ok(desk.post("/api/loans", body, format="json"), 201)
        self.ok(desk.post("/api/loans", {**body, "student": self.part.pk}, format="json"), 400)
        from campuslife.models import Loan
        Loan.objects.filter(pk=loan["id"]).update(due_on=today - datetime.timedelta(days=3))
        self.assertEqual(self.ok(desk.post(f"/api/loans/{loan['id']}/give_back", {}, format="json"))["fine"], 6)
        self.ok(self.as_("alemitu").post("/api/loans", body, format="json"), 403)
        self.assertEqual(len(self.ok(self.as_("parent").get("/api/loans"))), 1, "only the family's own loans")

    def test_homework_material_and_notices(self):
        teacher, parent = self.as_("alemitu"), self.as_("parent")
        child = Student.objects.order_by("id").first().enrollments.get()
        mine = TeachingAssignment.objects.filter(section=child.section, teacher__username="alemitu").first()
        other = TeachingAssignment.objects.exclude(teacher__username="alemitu").first()
        body = {"assignment": mine.pk, "title": "Page 5", "given_on": "2027-01-01", "due_on": "2027-01-04", "file": SimpleUploadedFile("a.pdf", b"%PDF-1.4 x")}
        work = self.ok(teacher.post("/api/homework", body), 201)["id"]
        self.ok(teacher.post("/api/homework", {**body, "file": SimpleUploadedFile("a.pdf", b"<html>")}), 400)
        self.ok(teacher.post("/api/homework", {"assignment": other.pk, "title": "x", "given_on": "2027-01-01", "due_on": "2027-01-04"}), 403)
        self.ok(teacher.put(f"/api/homework/{work}/checks", {"rows": [{"enrollment": child.pk, "status": "missing", "note": "Forgot"}]}, format="json"))
        seen = next(h for h in self.ok(parent.get("/api/homework")) if h["id"] == work)
        self.assertEqual(seen["mine"][0]["status"], "missing")
        self.ok(parent.get(f"/api/homework/{work}/checks"), 403)
        self.assertEqual(parent.get(f"/api/homework/{work}/file").status_code, 200)
        self.assertNotIn("Mark entry deadline", [n["title"] for n in self.ok(parent.get("/api/notices"))])
        n = User.objects.get(username="parent").notifications.count()
        self.ok(self.as_("principal").post("/api/notices", {"title": "Hi", "text": "x", "audience": "families", "show_from": str(timezone.localdate())}, format="json"), 201)
        self.assertEqual(User.objects.get(username="parent").notifications.count(), n + 1)
        self.ok(self.as_("receptionist").post("/api/visitors", {"name": "A", "purpose": "B"}, format="json"), 201)
        self.ok(teacher.get("/api/visitors"), 403)


class MoreModulesTests(OfficeTests):
    """Staff, transport, hostel, stock, online exams, certificates, chat and website, on the demo school."""

    # The office tests already ran in the parent class.
    for _name in [n for n in vars(OfficeTests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def student(self, n):
        return Student.objects.order_by("id")[n]

    def test_income_tax(self):
        from hr.models import TaxBand
        from hr.views import income_tax
        bands = list(TaxBand.objects.all())
        for income, tax in ((2000, 0), (4000, 300), (7000, 900), (10000, 1650), (14000, 2850), (20000, 4950), ("2000.01", "0.00")):
            self.assertEqual(income_tax(Decimal(income), bands), Decimal(tax), income)

    def test_payroll(self):
        from finance.models import Entry
        clerk, boss = self.as_("accountant"), self.as_("principal")
        month = str(timezone.localdate().replace(day=1))
        run = self.ok(clerk.post("/api/payroll", {"month": month}, format="json"), 201)["id"]
        self.ok(clerk.post("/api/payroll", {"month": month}, format="json"), 400)
        detail = self.ok(clerk.get(f"/api/payroll/{run}"))
        slip = next(s for s in detail["slips"] if s["basic"] == Decimal(12000))
        # tax 2250 on 12,000; pension 7% = 840
        self.assertEqual((slip["tax"], slip["pension"], slip["employer_pension"], slip["net"]), (Decimal(2250), Decimal(840), Decimal(1320), Decimal(8910)))
        changed = self.ok(clerk.post(f"/api/payroll/{run}/item", {"slip": slip["id"], "kind": "deduction", "name": "Advance", "amount": 910}, format="json"))
        self.assertEqual(changed["net"], Decimal(8000))
        self.ok(clerk.post(f"/api/payroll/{run}/item", {"slip": slip["id"], "kind": "deduction", "name": "x", "amount": 99999}, format="json"), 400)
        self.ok(clerk.post(f"/api/payroll/{run}/approve", {}, format="json"), 403)
        self.ok(clerk.post(f"/api/payroll/{run}/pay", {}, format="json"), 400)
        teacher = self.as_("alemitu")
        self.assertEqual(self.ok(teacher.get("/api/payslips")), [], "drafts are private")
        self.ok(boss.post(f"/api/payroll/{run}/approve", {}, format="json"))
        self.ok(clerk.post(f"/api/payroll/{run}/item", {"slip": slip["id"], "kind": "deduction", "name": "x", "amount": 1}, format="json"), 400)
        self.ok(clerk.post(f"/api/payroll/{run}/pay", {}, format="json"))
        total = self.ok(clerk.get(f"/api/payroll/{run}"))["total"]
        self.assertEqual(Entry.objects.get(category__name="Salaries").amount, total["gross"] + total["employer_pension"])
        mine = self.ok(teacher.get("/api/payslips"))
        self.assertTrue(teacher.get(f"/api/payslips/{mine[0]['id']}").content.startswith(b"%PDF"))
        other = next(s for s in detail["slips"] if s["id"] != mine[0]["id"])
        self.ok(teacher.get(f"/api/payslips/{other['id']}"), 403)
        self.ok(teacher.get("/api/payroll"), 403)
        self.assertNotIn("basic_salary", next(p for p in self.ok(teacher.get("/api/staff")) if p["username"] == "bikila"))

    def test_leave(self):
        day = timezone.localdate()
        day += datetime.timedelta(days=1 if day.weekday() == 6 else 0)
        child = self.student(0)
        parent, boss = self.as_("parent"), self.as_("principal")
        body = {"student": child.pk, "start": str(day), "end": str(day), "reason": "Clinic"}
        leave = self.ok(parent.post("/api/leave", body, format="json"), 201)
        self.ok(parent.post("/api/leave", {**body, "student": self.owing.pk}, format="json"), 403)
        self.ok(parent.post(f"/api/leave/{leave['id']}/decide", {"approve": True}, format="json"), 403)
        self.ok(boss.post(f"/api/leave/{leave['id']}/decide", {"approve": True}, format="json"))
        section = child.enrollments.get().section_id
        rows = self.ok(boss.get(f"/api/attendance?section={section}&date={day}"))["rows"]
        self.assertEqual([r["leave"] for r in rows if r["name"] == child.full_name], [True])
        teacher = self.as_("alemitu")
        kind = self.ok(teacher.get("/api/leave-types"))[0]
        self.ok(teacher.post("/api/leave", {"type": kind["id"], "start": "2027-03-01", "end": "2027-03-30", "reason": "x"}, format="json"), 400)
        own = self.ok(boss.post("/api/leave", {"type": kind["id"], "start": "2027-03-01", "end": "2027-03-02", "reason": "x"}, format="json"), 201)
        self.ok(boss.post(f"/api/leave/{own['id']}/decide", {"approve": True}, format="json"), 403)

    def test_transport_hostel_and_stock(self):
        from operations.models import Item, Room, Stop, Store, Vehicle
        desk = self.as_("registrar")
        Vehicle.objects.update(seats=6)
        self.ok(desk.post("/api/riders", {"student": self.student(30).pk, "stop": Stop.objects.first().pk}, format="json"), 400)
        girl = Student.objects.filter(sex="F", stays=None).first()
        boys, girls = Room.objects.get(hostel__kind="boys"), Room.objects.get(hostel__kind="girls")
        body = {"student": girl.pk, "room": boys.pk, "start": "2027-01-01"}
        self.ok(desk.post("/api/stays", body, format="json"), 400)
        stay = self.ok(desk.post("/api/stays", {**body, "room": girls.pk}, format="json"), 201)
        self.ok(desk.post("/api/stays", {**body, "room": girls.pk}, format="json"), 400)
        self.ok(desk.post(f"/api/stays/{stay['id']}/leave", {}, format="json"))
        chalk, clerk = Item.objects.get(name="Chalk"), self.as_("accountant")
        out = {"item": chalk.pk, "store": Store.objects.first().pk, "staff": User.objects.get(username="selam").pk, "quantity": 38, "date": "2027-01-01"}
        self.ok(clerk.post("/api/stock-out", out, format="json"), 400)
        self.ok(clerk.post("/api/stock-out", {**out, "quantity": 37}, format="json"), 201)
        self.assertEqual(next(i for i in self.ok(clerk.get("/api/items")) if i["name"] == "Chalk")["stock"], 0)
        self.assertEqual(len(self.ok(self.as_("parent").get("/api/riders"))), 1)

    def test_online_exam(self):
        from learning.models import Attempt, OnlineExam, Question
        exam, pupil = OnlineExam.objects.get(), self.as_("student")
        sheet = self.ok(pupil.post(f"/api/online-exams/{exam.pk}/start", {}, format="json"))
        self.assertNotIn("correct", str(sheet["questions"]))
        self.ok(pupil.get("/api/questions"), 403)
        right = {str(q.pk): q.correct for q in exam.questions.all()}
        prime = str(Question.objects.get(text__startswith="Which numbers").pk)
        self.ok(pupil.post(f"/api/online-exams/{exam.pk}/answer", {"answers": {**right, prime: [0], "999": [0]}}, format="json"))
        self.ok(pupil.post(f"/api/online-exams/{exam.pk}/answer", {"finish": True}, format="json"))
        done = self.ok(pupil.post(f"/api/online-exams/{exam.pk}/start", {}, format="json"))
        self.assertEqual((done["score"], done["out_of"], done["questions"]), (Decimal(5), Decimal(8), []), "no right answers while others can still sit")
        self.ok(pupil.post(f"/api/online-exams/{exam.pk}/answer", {"answers": right}, format="json"), 400)
        teacher = self.as_(exam.assignment.teacher.username)
        self.ok(teacher.patch(f"/api/online-exams/{exam.pk}", {"questions": []}, format="json"), 400)
        self.ok(teacher.patch(f"/api/online-exams/{exam.pk}", {"title": "Quiz 1"}, format="json"))
        self.ok(teacher.patch(f"/api/questions/{prime}", {"correct": [0]}, format="json"), 400)
        # Time runs out: the saved answers count, later ones do not.
        Attempt.objects.update(submitted=None, score=None, deadline=timezone.now() - datetime.timedelta(minutes=5), answers={prime: [0, 2]})
        self.ok(pupil.post(f"/api/online-exams/{exam.pk}/answer", {"answers": right}, format="json"))
        self.assertEqual(Attempt.objects.get().score, Decimal(3))
        self.assertEqual(next(r for r in self.ok(teacher.get(f"/api/online-exams/{exam.pk}/results"))["rows"] if r["state"] == "done")["score"], Decimal(3))

    def test_certificates_and_cards(self):
        from operations.models import Certificate, CertificateTemplate
        desk, child = self.as_("registrar"), self.student(0)
        row = self.ok(desk.post("/api/certificates", {"template": CertificateTemplate.objects.get(name="Transfer certificate").pk, "student": child.pk}, format="json"), 201)
        self.assertIn(child.full_name, Certificate.objects.get().text)
        self.assertNotIn("{", Certificate.objects.get().text)
        section = child.enrollments.get().section_id
        for url in (f"/api/certificates/{row['id']}/pdf", f"/api/id-cards?section={section}", "/api/id-cards?staff=1"):
            self.assertTrue(desk.get(url).content.startswith(b"%PDF"), url)
        term = Term.objects.first()
        self.ok(desk.get(f"/api/admit-cards?section={section}&term={term.pk}"), 400)
        self.ok(self.as_("alemitu").get("/api/id-cards?staff=1"), 403)

    def test_card_scan(self):
        if timezone.localdate().weekday() == 6:
            return
        AttendanceRecord.objects.filter(date=timezone.localdate()).delete()
        gate, child = self.as_("receptionist"), self.student(0)
        first = self.ok(gate.post("/api/attendance/scan", {"code": child.student_no.lower()}, format="json"))
        again = self.ok(gate.post("/api/attendance/scan", {"code": child.student_no}, format="json"))
        self.assertEqual((first["new"], again["new"]), (True, False))
        self.ok(gate.post("/api/attendance/scan", {"code": "nobody"}, format="json"), 400)
        self.ok(self.as_("student").post("/api/attendance/scan", {"code": child.student_no}, format="json"), 403)

    def test_chat_and_messages(self):
        from connect.models import OutMessage
        from connect.jobs import send_emails
        from django.core import mail
        from django.test import override_settings
        parent, teacher = self.as_("parent"), User.objects.get(username="alemitu")
        self.ok(parent.post("/api/chat", {"to": teacher.pk, "text": "Hello"}, format="json"), 201)
        self.ok(parent.post("/api/chat", {"to": User.objects.get(username="student").pk, "text": "x"}, format="json"), 404)
        self.ok(self.as_("student").get("/api/chat"), 403)
        self.assertEqual(self.ok(self.as_("alemitu").get("/api/chat"))[0]["unread"], 1)
        boss = self.as_("principal")
        body = {"channel": "sms", "audience": "families", "text": "School is closed tomorrow"}
        self.assertEqual(self.ok(boss.post("/api/messages", {**body, "preview": True}, format="json"))["people"], 80)
        self.ok(boss.post("/api/messages", body, format="json"), 400)
        self.ok(parent.post("/api/messages", body, format="json"), 403)
        with override_settings(EMAIL_HOST="mail.example.com"):
            OutMessage.objects.create(batch="b", channel="email", name="A", to="a@example.com", subject="Hi", text="x", sent_by=teacher)
            send_emails()
        self.assertEqual((len(mail.outbox), OutMessage.objects.get().status), (1, "sent"))

    def test_website_reports_and_backup(self):
        from connect.reports import REPORTS
        web = APIClient()
        # An upload form does not send the yes/no field: the post must still be public.
        self.ok(self.as_("principal").post("/api/web-posts", {"kind": "news", "title": "Sports day", "date": str(timezone.localdate())}, format="multipart"), 201)
        site = self.ok(web.get("/api/public/site"))
        self.assertIn("Sports day", [n["title"] for n in site["news"]])
        self.assertEqual([m["slug"] for m in site["menu"]], ["about", "contact"])
        self.ok(web.get("/api/public/page/about"))
        self.ok(web.get("/api/web-pages"), 401)
        for key in REPORTS:
            self.ok(self.as_("admin").get(f"/api/reports/{key}?from=2026-09-01&to=2027-06-30"))
        self.assertEqual(self.as_("principal").get("/api/reports/stock?csv=1").status_code, 200)
        self.ok(self.as_("registrar").get("/api/reports/fees-by-section"), 403)
        self.ok(self.as_("principal").get("/api/backup"), 403)
        self.ok(self.as_("admin").get("/api/backup"), 403)

    def test_lessons_courses_and_behaviour(self):
        from learning.models import Topic
        topic, teacher = Topic.objects.first(), None
        teacher = self.as_(topic.assignment.teacher.username)
        other = TeachingAssignment.objects.exclude(teacher=topic.assignment.teacher).first()
        self.ok(teacher.post("/api/topics", {"assignment": other.pk, "lesson": "x", "title": "y"}, format="json"), 403)
        target = TeachingAssignment.objects.filter(teacher=topic.assignment.teacher).exclude(pk=topic.assignment_id).first()
        self.assertEqual(self.ok(teacher.post("/api/topics/copy", {"source": topic.assignment_id, "target": target.pk}, format="json"))["copied"], 3)
        pupil = self.as_("student")
        course = self.ok(pupil.get("/api/courses"))[0]
        lessons = self.ok(pupil.get(f"/api/courses/{course['id']}"))["lessons"]
        self.ok(pupil.post(f"/api/course-lessons/{lessons[0]['id']}/done", {"done": True}, format="json"))
        self.assertTrue(self.ok(pupil.get(f"/api/courses/{course['id']}"))["lessons"][0]["done"])
        self.ok(pupil.post("/api/course-lessons", {"course": course["id"], "title": "x"}, format="json"), 403)
        self.assertEqual(len(self.ok(self.as_("parent").get("/api/incidents"))), 1)
        self.ok(self.as_("parent").post("/api/incidents", {}, format="json"), 403)


class DemoTests(TestCase):
    def test_demo_loads(self):
        from django.core.management import call_command
        from django.test import override_settings

        with override_settings(DEBUG=True):
            call_command("setup_demo", "--single", stdout=io.StringIO())
        self.assertEqual(Student.objects.count(), 80)
        for name in ("admin", "principal", "director", "registrar", "alemitu", "parent", "student", "accountant", "receptionist", "librarian"):
            client = APIClient()
            client.force_login(User.objects.get(username=name))
            self.assertEqual(client.get("/api/dashboard").status_code, 200)


class ManySchoolsTests(TestCase):
    """Schools cannot reach each other, and the offices above see numbers only."""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command

        with override_settings(DEBUG=True):
            call_command("setup_demo", stdout=io.StringIO())
        cls.a = User.all_schools.get(username="principal").school
        cls.b = School.objects.get(code="RIFT")
        # Someone with every role of school B, and a parent and a student of B.
        with in_school(cls.b):
            spy = User.objects.create(username="spy", school=cls.b)
            UserRole.objects.bulk_create([UserRole(user=spy, role=r) for r, _ in Role.choices if r not in ("platform", "officer")])

    def as_(self, name):
        client = APIClient()
        client.force_login(User.all_schools.get(username=name))
        return client

    def ok(self, response, code=200):
        self.assertEqual(response.status_code, code, getattr(response, "data", response))
        return getattr(response, "data", response)

    def test_every_model_belongs_to_a_school(self):
        from django.apps import apps

        shared = {"School", "User", "UserRole", "LoginEvent", "Notification", "Area", "PublicExam"}
        ours = [m for m in apps.get_models() if m.__module__.split(".")[0] in {"accounts", "academics", "students", "attendance", "assessment", "finance", "campuslife", "hr", "operations", "learning", "connect", "network", "paperwork", "assistant"}]
        for model in ours:
            if model.__name__ not in shared:
                self.assertIn("school", [f.name for f in model._meta.fields], model.__name__)
                self.assertIsInstance(model._default_manager.get_queryset(), ScopedQuerySet, model.__name__)

    def test_records_of_another_school_cannot_be_reached(self):
        from config.api import router

        spy, tried = self.as_("spy"), 0
        for prefix, view, _ in router.registry:
            if prefix in ("areas", "schools", "offices", "public-exams"):
                continue
            view_class = getattr(view, "serializer_class", None)
            model = getattr(getattr(view_class, "Meta", None), "model", None) or getattr(view.queryset, "model", None) or {"students": Student}.get(prefix)
            if model is None or not any(f.name == "school" for f in model._meta.fields):
                continue
            theirs = list(getattr(model, "all_schools").filter(school=self.a).values_list("pk", flat=True))
            listed = spy.get(f"/api/{prefix}")
            if listed.status_code == 200:
                rows = listed.data["results"] if isinstance(listed.data, dict) and "results" in listed.data else listed.data
                if isinstance(rows, list):
                    self.assertFalse({r.get("id") for r in rows if isinstance(r, dict)} & set(theirs), prefix)
            if not theirs:
                continue
            tried += 1
            for method in ("get", "patch", "delete", "put"):
                code = getattr(spy, method)(f"/api/{prefix}/{theirs[0]}", {"name": "x"}, format="json").status_code
                self.assertIn(code, (403, 404, 405), f"{method} {prefix}")
        self.assertGreater(tried, 35)
        enrollment = Enrollment.all_schools.filter(school=self.a, section__isnull=False).first()
        section, student = enrollment.section_id, enrollment.student_id
        term = Term.all_schools.filter(school=self.a).first().pk
        from finance.models import Payment
        from hr.models import Payslip
        for path in (
            f"fees/student/{student}", f"fees/receipt/{Payment.all_schools.filter(school=self.a).first().pk}", f"results/student/{student}", f"transcripts/{student}", f"report-cards/{enrollment.pk}",
            f"report-cards/section?section={section}&term={term}", f"results/section?section={section}&term={term}", f"results/section/export?section={section}&term={term}", f"promotion?section={section}",
            f"attendance?section={section}&date=2026-12-01", f"exam-path/{student}", f"admit-cards?section={section}&term={term}",
        ):
            self.assertIn(spy.get(f"/api/{path}").status_code, (400, 403, 404), path)
        self.assertIn(spy.get(f"/api/id-cards?section={section}").status_code, (400, 404))
        text = str(spy.get(f"/api/attendance/summary?section={section}").data)
        self.assertNotIn(enrollment.student.student_no, text)
        for path in ("dashboard", "lookup/students?q=a", "lookup/staff?q=a", "chat", "reports/students-by-section", "finance/report", "behaviour-totals", "staff-attendance"):
            text = str(spy.get(f"/api/{path}").data)
            self.assertNotIn("DSS-", text, path)
            self.assertNotIn("Gutama", text, path)

    def test_a_query_made_for_one_school_is_empty_in_another(self):
        with in_school(self.a):
            made_here = Student.objects.select_related("user")
            self.assertTrue(made_here.exists())
        with in_school(self.b):
            self.assertFalse(made_here.all().exists())
            self.assertFalse(made_here.filter(sex="F").exists())
        with in_school(None):
            self.assertFalse(made_here.all().exists())

    def test_views_are_loaded_before_the_first_visit(self):
        """In a new process, like a server start: the first visitor must not decide the school of everybody."""
        import subprocess
        import sys

        code = (
            "import os, django; os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'; django.setup()\n"
            "from django.core.handlers.wsgi import WSGIHandler; WSGIHandler()\n"
            "import sys; views = sys.modules['academics.views']\n"
            "from accounts.tenancy import UNSET\n"
            "assert views.AcademicYearViewSet.queryset._limited is UNSET; print('ok')"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), "ok", done.stderr)

    def test_records_cannot_point_to_another_school(self):
        spy = self.as_("spy")
        with in_school(self.a):
            year, grade, subject, student, teacher = AcademicYear.objects.first(), GradeLevel.objects.first(), Curriculum.objects.first().subject_id, Student.objects.first(), User.objects.get(username="alemitu")
        with in_school(self.b):
            own_year, own_grade = AcademicYear.objects.first(), GradeLevel.objects.first()
        self.ok(spy.post("/api/sections", {"year": year.pk, "grade_level": grade.pk, "name": "Z"}, format="json"), 400)
        self.ok(spy.post("/api/sections", {"year": own_year.pk, "grade_level": own_grade.pk, "name": "Z", "homeroom_teacher": teacher.pk}, format="json"), 400)
        self.ok(spy.post("/api/curriculum", {"year": own_year.pk, "grade_level": own_grade.pk, "subject": subject}, format="json"), 400)
        self.ok(spy.post("/api/stays", {"student": student.pk, "room": 1, "start": "2027-01-01"}, format="json"), 400)
        mine = self.ok(spy.post("/api/sections", {"year": own_year.pk, "grade_level": own_grade.pk, "name": "Z", "school": self.a.pk}, format="json"), 201)["id"]
        self.assertEqual(Section.all_schools.get(pk=mine).school_id, self.b.pk)

    def test_same_names_in_two_schools(self):
        with in_school(self.b):
            self.assertTrue(Student.objects.filter(student_no="RIFT-00001").exists())
            guardian = Student.objects.first().guardian_links.first().guardian
        spy = self.as_("spy")
        self.ok(spy.post("/api/subjects", {"name": "Gadaa Studies", "code": "GAD"}, format="json"), 201)
        self.ok(spy.post("/api/subjects", {"name": "Gadaa Studies", "code": "GA2"}, format="json"), 400)
        self.ok(self.as_("director").post("/api/subjects", {"name": "Gadaa Studies", "code": "GAD"}, format="json"), 201)
        self.ok(spy.post("/api/users", {"username": "principal", "first_name": "X", "roles": ["teacher"]}, format="json"), 400)
        for role in ("platform", "officer"):
            self.ok(spy.post("/api/users", {"username": "up", "first_name": "X", "roles": [role]}, format="json"), 400)
        # A parent with children in two schools gets one account in each.
        from students.services import create_family_logins, link_guardian
        with in_school(self.a):
            s = Student.objects.order_by("id")[5]
            link_guardian(s, name="Shared", phone=guardian.phone, relationship="father")
            first = create_family_logins(s)
        with in_school(self.b):
            second = create_family_logins(Student.objects.first())
        names = [x["username"] for x in first + second if x["role"] == "parent"]
        self.assertEqual(len(names), len(set(names)))

    def test_platform_creates_a_school_that_works_at_once(self):
        from network.models import Area

        root = self.as_("superadmin")
        woreda = Area.objects.get(name="Woreda 01")
        body = {"name": "Hawas School", "code": "hawas", "ownership": "government", "from_level": -1, "to_level": 6, "area": woreda.pk, "admin_username": "hawas.admin"}
        self.ok(root.post("/api/schools", {**body, "area": woreda.parent_id}, format="json"), 400)
        self.ok(root.post("/api/schools", {**body, "from_level": 7}, format="json"), 400)
        self.ok(root.post("/api/schools", {**body, "admin_username": "principal"}, format="json"), 400)
        self.assertFalse(School.objects.filter(code="HAWAS").exists())
        made = self.ok(root.post("/api/schools", body, format="json"), 201)
        self.assertEqual({a["name"]: a["schools"] for a in self.ok(root.get("/api/areas"))}["Woreda 01"], 1)
        self.ok(root.post("/api/areas", {"kind": "woreda", "name": "X", "parent": None}, format="json"), 400)
        self.ok(root.post("/api/areas", {"kind": "woreda", "name": "Woreda 01", "parent": woreda.parent_id}, format="json"), 400)
        for name in ("cityoffice", "admin", "principal", "parent"):
            self.ok(self.as_(name).post("/api/schools", {**body, "code": "X9", "admin_username": "x9admin"}, format="json"), 403)
        web = APIClient()
        self.ok(web.post("/api/auth/login", {"username": "hawas.admin", "password": made["temporary_password"]}, format="json"))
        levels = self.ok(web.get("/api/grade-levels"))
        self.assertEqual([(g["name"], g["marking"]) for g in levels][:3], [("LKG", "letter"), ("UKG", "letter"), ("Grade 1", "number")])
        self.assertEqual([g["name"] for g in levels if g["is_final"]], ["Grade 6"])
        self.assertEqual(self.ok(web.get("/api/school"))["woreda"], "Woreda 01, Abba Gada")
        # The school changes its own profile, but not its place or owner.
        self.ok(web.patch("/api/school", {"phone": "0221", "ownership": "private", "area": None, "theme": "coral", "latitude": "8.54", "longitude": "39.27"}, format="json"))
        school = School.objects.get(code="HAWAS")
        self.assertEqual((school.ownership, school.area_id, school.theme, school.phone), ("government", woreda.pk, "coral", "0221"))
        self.ok(web.patch("/api/school", {"to_level": 8}, format="json"))
        with in_school(school):
            self.assertTrue(Curriculum.objects.filter(grade_level__order=8).exists())
            self.assertTrue(PromotionRule.objects.get(grade_level__order=8).needs_exam)
            self.assertEqual(GradeLevel.objects.get(is_final=True).order, 8)
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
        self.ok(web.post("/api/school/logo", {"logo": SimpleUploadedFile("l.png", png)}))
        self.ok(web.post("/api/school/logo", {"logo": SimpleUploadedFile("l.png", b"<svg>")}), 400)
        # A closed school cannot sign in, and open sessions end.
        self.ok(root.post(f"/api/schools/{school.pk}/set-active", {"active": False}, format="json"))
        self.ok(web.get("/api/school"), 401)
        self.ok(APIClient().post("/api/auth/login", {"username": "hawas.admin", "password": made["temporary_password"]}, format="json"), 400)

    def test_offices_see_numbers_of_their_area_only(self):
        city, zone, root = (self.ok(self.as_(n).get("/api/network")) for n in ("cityoffice", "zoneoffice", "superadmin"))
        self.assertEqual((city["totals"]["schools"], zone["totals"]["schools"], root["totals"]["schools"]), (4, 1, 5))
        self.assertEqual(root["totals"]["students"], Enrollment.all_schools.filter(status="active").count())
        self.assertEqual(sum(b["students"] for b in city["below"]), city["totals"]["students"])
        self.assertEqual([s["label"] for s in root["setting"]], ["City", "Rural"])
        office = self.as_("zoneoffice")
        self.assertEqual([s["code"] for s in self.ok(office.get("/api/schools"))], ["GODA"])
        self.ok(office.get(f"/api/schools/{self.a.pk}"), 404)
        self.ok(office.get(f"/api/network?area={self.a.area_id}"), 404)
        for who in ("zoneoffice", "superadmin"):
            for path in ("students", "users", "sheets", "invoices", "payroll", "applications", "audit", "candidates?exam=1", "lookup/students?q=a", "attendance?section=1", "fees/student/1", "results/student/1", "school"):
                code = self.as_(who).get(f"/api/{path}").status_code
                data = getattr(self.as_(who).get(f"/api/{path}"), "data", None)
                self.assertTrue(code in (403, 404) or not data or not (data.get("results") if isinstance(data, dict) else data), f"{who} {path} {code}")

    def test_visitors_choose_a_school(self):
        web = APIClient()
        names = {s["code"] for s in self.ok(web.get("/api/public/schools"))}
        self.assertEqual(names, {"DSS", "STARS", "GODA", "BOKU", "RIFT"})
        self.ok(web.get("/api/public/options"), 404)
        self.assertEqual(self.ok(web.get("/api/public/options?school=stars"))["school"]["name"], "Little Stars Kindergarten")
        levels = self.ok(web.get("/api/public/options?school=goda"))
        form = {"year": levels["years"][0]["id"], "grade_level": levels["grade_levels"][0]["id"], "first_name": "A", "father_name": "B", "sex": "F", "birth_date": "2019-02-02", "guardian_name": "B", "guardian_phone": "0911000111", "guardian_relationship": "father"}
        self.ok(web.post("/api/public/apply?school=goda", form, format="json"), 201)
        self.ok(web.post("/api/public/apply?school=boku", form, format="json"), 400)
        self.assertEqual(Application.all_schools.get(first_name="A").school.code, "GODA")

    def test_public_exams_and_the_way_to_university(self):
        from network.models import Candidate, PublicExam

        boss, root = self.as_("principal"), self.as_("superadmin")
        exam = PublicExam.objects.get(grade=12)
        page = self.ok(boss.get(f"/api/candidates?exam={exam.pk}"))
        natural = next(r for r in page["rows"] if r["stream"] == "Natural Science")
        self.assertEqual(sum(p["max"] for p in natural["papers"]), 600)
        row = lambda value: {"id": natural["candidate"]["id"], "scores": {p["name"]: value for p in natural["papers"]}}
        self.ok(boss.put("/api/candidates", {"exam": exam.pk, "rows": [row(50)]}, format="json"), 400)
        self.ok(boss.patch(f"/api/public-exams/{exam.pk}", {"state": "results"}, format="json"), 403)
        self.ok(root.patch(f"/api/public-exams/{exam.pk}", {"state": "results"}, format="json"))
        self.ok(boss.put("/api/candidates", {"exam": exam.pk, "rows": [row(101)]}, format="json"), 400)
        one = f"/api/candidates/{natural['candidate']['id']}"
        self.ok(boss.put("/api/candidates", {"exam": exam.pk, "rows": [{"id": row(0)["id"], "scores": {**row(50)["scores"], "English": 49.99}}]}, format="json"))
        c = Candidate.all_schools.get(pk=natural["candidate"]["id"])
        self.assertEqual((c.status, c.percent), ("failed", Decimal("50.00")))  # 299.99 of 600 rounds to 50.00 but is no pass
        self.ok(boss.patch(one, {"path": "university"}, format="json"), 400)
        self.ok(boss.patch(one, {"path": "remedial"}, format="json"))
        self.ok(boss.put("/api/candidates", {"exam": exam.pk, "rows": [row(50)]}, format="json"))
        self.ok(boss.patch(one, {"path": "university", "institution": "ASTU", "field_of_study": "Software Engineering"}, format="json"))
        way = self.ok(boss.get(f"/api/exam-path/{natural['student']}"))
        self.assertEqual((way["steps"][-1]["status"], way["next"]["institution"]), ("passed", "ASTU"))
        self.ok(boss.delete(one), 400)
        self.ok(root.patch(f"/api/public-exams/{exam.pk}", {"pass_percent": 40}, format="json"), 400)
        self.ok(root.patch(f"/api/public-exams/{exam.pk}", {"state": "closed"}, format="json"))
        self.ok(boss.put("/api/candidates", {"exam": exam.pk, "rows": [row(60)]}, format="json"), 400)
        # A Grade 9 to 12 exam does not reach a kindergarten.
        with in_school(School.objects.get(code="STARS")):
            pass
        self.ok(self.as_("stars.principal").get(f"/api/candidates?exam={exam.pk}"), 404)

    def test_grade_6_needs_the_exam_to_move_on(self):
        from network.models import Candidate

        rule = PromotionRule(school_id=1, needs_exam=True, min_average=Decimal(50), min_attendance=Decimal(75), conditional_min_average=Decimal(45))
        go = lambda exam: engine.suggest(rule, average=Decimal(80), failed=0, failed_must_pass=[], attendance=None, is_final=False, incomplete=[], exam=exam)[0]
        self.assertEqual((go("missing"), go("failed"), go("passed")), ("incomplete", "repeat", "promoted"))
        with in_school(self.b):
            section = Section.objects.get(grade_level__order=6)
            self.assertEqual(set(engine.exam_states(section)), set(Candidate.objects.filter(exam__grade=6).values_list("enrollment_id", flat=True)))

    def test_letters_for_kindergarten_and_numbers_for_grades(self):
        teacher = self.as_("rift.teacher")
        with in_school(self.b):
            kg = MarkSheet.objects.filter(assignment__section__grade_level__order=-1).first()
            g3 = MarkSheet.objects.filter(assignment__section__grade_level__order=3).first()
            e = engine.sheet_enrollments(kg).first()
        grid = self.ok(teacher.get(f"/api/sheets/{kg.pk}/grid"))
        self.assertEqual((grid["marking"], [x["letter"] for x in grid["letters"]]), ("letter", ["A", "B", "C", "D"]))
        for letter in grid["letters"]:  # picking a letter gives that letter back
            self.ok(teacher.put(f"/api/sheets/{kg.pk}/marks", {"marks": [{"assessment": grid["assessments"][0]["id"], "enrollment": e.pk, "status": "scored", "score": letter["percent"]}]}, format="json"))
            self.assertEqual(SubjectResult.all_schools.get(sheet=kg, enrollment=e).letter, letter["letter"])
        self.assertEqual(self.ok(teacher.get(f"/api/sheets/{g3.pk}/grid"))["marking"], "number")

    def test_teachers_are_managed_apart_from_user_accounts(self):
        boss, admin = self.as_("principal"), self.as_("admin")
        with in_school(self.a):
            maths = Curriculum.objects.filter(subject__code="MAT").first().subject_id
            old = TeachingAssignment.objects.filter(curriculum__subject=maths).first()
            accounts = {u["username"] for u in self.ok(admin.get("/api/users?page_size=500"))["results"]}
        body = {"first_name": "Roba", "last_name": "Guta", "sex": "M", "phone": "0911", "education": "degree", "subjects": [maths], "max_periods": 20}
        self.ok(self.as_("registrar").post("/api/teachers", body, format="json"), 403)
        t = self.ok(boss.post("/api/teachers", body, format="json"), 201)
        self.assertEqual((t["has_login"], t["classes"], t["subject_names"]), (False, 0, ["Mathematics"]))
        # No account: not under Users, and no way to sign in.
        self.assertEqual({u["username"] for u in self.ok(admin.get("/api/users?page_size=500"))["results"]}, accounts)
        user = User.all_schools.get(pk=t["user"])
        self.ok(APIClient().post("/api/auth/login", {"username": user.username, "password": "!"}, format="json"), 400)
        # A class is given, seen in the load, and can be taken away.
        self.ok(boss.patch(f"/api/assignments/{old.pk}", {"teacher": None}, format="json"))
        free = self.ok(boss.get(f"/api/teachers/{t['id']}/free"))
        self.assertEqual((free[0]["id"], free[0]["trained"]), (old.pk, True))
        self.ok(boss.patch(f"/api/assignments/{old.pk}", {"teacher": t["user"]}, format="json"))
        self.assertEqual(self.ok(boss.get(f"/api/teachers/{t['id']}"))["periods"], 5)
        # Only the system administrator gives a login, with a name that is free in every school.
        self.ok(boss.post(f"/api/teachers/{t['id']}/login", {"username": "roba.sys"}, format="json"), 403)
        self.ok(admin.post(f"/api/teachers/{t['id']}/login", {"username": "rift.teacher"}, format="json"), 400)
        login = self.ok(admin.post(f"/api/teachers/{t['id']}/login", {"username": "roba.sys"}, format="json"), 201)
        web = APIClient()
        self.ok(web.post("/api/auth/login", {"username": "roba.sys", "password": login["password"]}, format="json"))
        self.assertIn("roba.sys", {u["username"] for u in self.ok(admin.get("/api/users?page_size=500"))["results"]})
        self.assertEqual(len(self.ok(web.get("/api/sheets"))), 1 if MarkSheet.all_schools.filter(assignment=old).exists() else 0)
        # A teacher with classes cannot leave; afterwards the login stops and the record stays.
        leave = {"status": "left", "reason": "Moved to Jimma"}
        self.ok(boss.post(f"/api/teachers/{t['id']}/leave", leave, format="json"), 400)
        self.ok(boss.patch(f"/api/assignments/{old.pk}", {"teacher": None}, format="json"))
        self.ok(boss.post(f"/api/teachers/{t['id']}/leave", leave, format="json"))
        self.ok(web.get("/api/auth/me"), 401)
        self.assertNotIn(t["id"], [x["id"] for x in self.ok(boss.get("/api/teachers"))])
        self.assertIn(t["id"], [x["id"] for x in self.ok(boss.get("/api/teachers?status=left"))])
        # The teachers who already had accounts have a record as well.
        self.assertEqual({x["username"] for x in self.ok(boss.get("/api/teachers"))}, {"alemitu", "bikila", "selam", "daniel"})

    def test_student_is_registered_in_one_step(self):
        """The registrar registers. The administrator only plans the period and the duties."""
        school = School.objects.get(code="STARS")
        with in_school(school):
            clerk = User.objects.create(username="stars.desk", first_name="Desk", last_name="Clerk", school=school)
            UserRole.objects.create(user=clerk, role="registrar")
        desk = self.as_("stars.desk")
        with in_school(school):
            year, grade = AcademicYear.objects.get(), GradeLevel.objects.get(order=0)
            section, count = Section.objects.get(grade_level=grade), Student.objects.count()
        with in_school(self.a):
            foreign = Section.objects.first()
        body = {"first_name": "Nafisa", "father_name": "Jemal", "sex": "F", "birth_date": "2021-02-03", "year": year.pk, "grade_level": grade.pk, "section": section.pk,
                "guardian_name": "Jemal Ali", "guardian_phone": "0912000001", "guardian_relationship": "father",
                "second_guardian": {"name": "Zeyneb Umer", "phone": "0912000002", "relationship": "mother"}}
        # Whatever is wrong, nothing is half saved.
        self.ok(desk.post("/api/students", {**body, "section": foreign.pk}, format="json"), 404)
        self.ok(desk.post("/api/students", {**body, "second_guardian": {"name": "Z", "phone": "1", "relationship": "mother"}}, format="json"), 400)
        self.ok(desk.post("/api/students", {**body, "second_guardian": {"name": "Z", "phone": "0912000001", "relationship": "mother"}}, format="json"), 400)
        self.ok(desk.post("/api/students", {**body, "birth_date": "2050-01-01"}, format="json"), 400)
        self.assertEqual(Student.all_schools.filter(school=school).count(), count)
        self.assertFalse(Application.all_schools.filter(first_name="Nafisa").exists())
        for name in ("stars.teacher", "stars.admin", "parent", "superadmin", "accountant", "director"):
            self.ok(self.as_(name).post("/api/students", body, format="json"), 403)
        made = self.ok(desk.post("/api/students", body, format="json"), 201)
        self.assertEqual(sorted(x["role"] for x in made["logins"]), ["parent", "parent", "student"])
        record = self.ok(desk.get(f"/api/students/{made['student']}"))
        self.assertEqual((record["current"]["section_id"], len(record["guardians"]), record["registered"]["by"]), (section.pk, 2, "Desk Clerk"))
        again = desk.post("/api/students", body, format="json")
        self.assertEqual((again.status_code, again.data["duplicates"][0]["number"]), (400, made["student_no"]))
        self.ok(desk.post("/api/students", {**body, "confirm_not_duplicate": True}, format="json"), 201)
        self.ok(desk.post("/api/documents", {"student": made["student"], "type": "photo", "file": SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)}), 201)
        paper = desk.get(f"/api/students/{made['student']}/registration-form")
        self.assertTrue(paper.content.startswith(b"%PDF"))
        self.ok(self.as_("boku.admin").get(f"/api/students/{made['student']}/registration-form"), 404)
        self.assertIsNone(next(iter(self.ok(self.as_("stars.teacher").get(f"/api/students?section={section.pk}"))["results"]))["registered"])


class FakePhone:
    """Stands in for the Android app: the same addresses and answers."""

    def __enter__(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from unittest.mock import patch

        taken = self.taken = []
        self.code, self.state = 202, "Delivered"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self, code, body):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if outer.code == 202:
                    taken.append({"path": self.path, "auth": self.headers["Authorization"], **body})
                self.answer(outer.code, {"id": f"m-{len(taken)}", "state": "Pending"})

            def do_GET(self):
                self.answer(200, {"id": self.path.rsplit("/", 1)[1], "state": outer.state, "recipients": [{"error": "No airtime"}]})

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.patch = patch("connect.phone.check_address", lambda a: f"127.0.0.1:{self.server.server_port}")
        self.patch.start()
        return self

    def __exit__(self, *args):
        self.patch.stop()
        self.server.shutdown()
        self.server.server_close()


@override_settings(PHONE_ON_NETWORK=True)
class SchoolDayTests(OfficeTests):
    """Registration duty, monthly fees, messages to parents, documents and their approval."""

    def connect(self):
        boss = self.as_("principal")
        self.ok(boss.put("/api/sms-sender", {"way": "phone", "address": "192.168.1.20:8080", "username": "sms", "password": "secret", "pause": 2, "from_hour": 0, "to_hour": 24}, format="json"))
        return boss

    def send_all(self):
        from connect.jobs import send_sms
        from connect.models import OutMessage, SmsSender

        for _ in range(OutMessage.objects.filter(status="queued").count() + 1):
            send_sms(SmsSender.objects.get())

    def test_teacher_registers_only_in_the_period_and_only_own_grades(self):
        admin, teacher, today = self.as_("admin"), self.as_("alemitu"), timezone.localdate()
        nine, ten = GradeLevel.objects.get(order=9), GradeLevel.objects.get(order=10)
        body = {"first_name": "Nafisa", "father_name": "Jemal", "sex": "F", "birth_date": "2012-02-03", "year": self.year.pk, "grade_level": nine.pk, "guardian_name": "Jemal Ali", "guardian_phone": "0912000001", "guardian_relationship": "father"}
        self.ok(admin.post("/api/students", body, format="json"), 403)
        self.ok(teacher.post("/api/students", body, format="json"), 403)
        self.assertFalse(self.ok(teacher.get("/api/registration"))["open"])
        period = self.ok(admin.post("/api/registration-periods", {"year": self.year.pk, "name": "Main", "opens": str(today + datetime.timedelta(1)), "closes": str(today + datetime.timedelta(9))}, format="json"), 201)
        duty = {"period": period["id"], "teacher": User.objects.get(username="alemitu").pk, "grades": [nine.pk]}
        self.ok(teacher.post("/api/registration-duties", duty, format="json"), 403)
        self.ok(admin.post("/api/registration-duties", {**duty, "teacher": User.objects.get(username="accountant").pk}, format="json"), 400)
        made = self.ok(admin.post("/api/registration-duties", duty, format="json"), 201)
        self.ok(admin.post("/api/registration-duties", duty, format="json"), 409)
        self.ok(teacher.post("/api/students", body, format="json"), 403)  # not open yet
        self.ok(admin.patch(f"/api/registration-periods/{period['id']}", {"opens": str(today)}, format="json"))
        desk = self.ok(teacher.get("/api/registration"))
        self.assertEqual((desk["open"], [g["id"] for g in desk["grade_levels"]]), (True, [nine.pk]))
        self.ok(teacher.post("/api/students", {**body, "grade_level": ten.pk}, format="json"), 403)
        student = self.ok(teacher.post("/api/students", body, format="json"), 201)
        # Two grades for one teacher.
        self.ok(admin.patch(f"/api/registration-duties/{made['id']}", {"grades": [nine.pk, ten.pk]}, format="json"))
        self.ok(teacher.post("/api/students", {**body, "first_name": "Hawi", "grade_level": ten.pk, "stream": None, "guardian_phone": "0912000009"}, format="json"), 201)
        # Papers and the form: only for students this teacher registered.
        other = Student.objects.order_by("id").first()
        photo = lambda pk: {"student": pk, "type": "photo", "file": SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)}
        self.ok(teacher.post("/api/documents", photo(student["student"])), 201)
        self.ok(teacher.post("/api/documents", photo(other.pk)), 404)
        self.assertTrue(teacher.get(f"/api/students/{student['student']}/registration-form").content.startswith(b"%PDF"))
        self.ok(teacher.get(f"/api/students/{other.pk}/registration-form"), 404)
        self.ok(teacher.patch(f"/api/students/{other.pk}", {"first_name": "X"}, format="json"), 403)
        self.assertEqual(self.ok(admin.get(f"/api/registration-duties?period={period['id']}"))[0]["registered"], 2)
        # After the last day it stops.
        self.ok(admin.patch(f"/api/registration-periods/{period['id']}", {"opens": str(today - datetime.timedelta(5)), "closes": str(today - datetime.timedelta(1))}, format="json"))
        self.ok(teacher.post("/api/students", {**body, "first_name": "Late"}, format="json"), 403)

    def test_teacher_lists_only_assigned_classes_after_choosing(self):
        from students.models import RegistrationDuty, RegistrationPeriod

        t, today = self.as_("alemitu"), timezone.localdate()
        me = User.objects.get(username="alemitu")
        # A grade that is somebody else's.
        TeachingAssignment.objects.filter(section__grade_level__order=10).update(teacher=User.objects.get(username="bikila"))
        Section.objects.filter(grade_level__order=10).update(homeroom_teacher=User.objects.get(username="bikila"))
        own = set(Section.objects.filter(assignments__teacher=me).values_list("pk", flat=True)) | set(Section.objects.filter(homeroom_teacher=me).values_list("pk", flat=True))
        other = Section.objects.exclude(pk__in=own).filter(enrollments__isnull=False).first()
        mine = Section.objects.get(pk=min(own))
        rows = lambda q: self.ok(t.get(f"/api/students?{q}"))["results"]
        # Nothing before a choice, and no way around it.
        for q in ("", "q=a", "status=active", "unplaced=1", "registering=1"):
            self.assertEqual(rows(q), [], q)
        self.assertEqual({r["id"] for r in rows(f"section={mine.pk}")}, set(mine.enrollments.filter(status="active").values_list("student", flat=True)))
        self.assertEqual(rows(f"section={other.pk}"), [])
        self.assertEqual(rows(f"registering=1&grade_level={other.grade_level_id}"), [])
        seen = {r["id"] for r in rows(f"grade_level={mine.grade_level_id}&page_size=500")}
        self.assertTrue(seen <= set(Enrollment.objects.filter(section__in=own).values_list("student", flat=True)))
        options = self.ok(t.get("/api/students/my-filters"))
        self.assertEqual(({s["id"] for s in options["classes"]["sections"]}, options["registering"]), (own, None))
        self.assertEqual({s["id"] for s in self.ok(t.get("/api/sections"))}, own)
        stranger = other.enrollments.first().student_id
        self.ok(t.get(f"/api/students/{stranger}"), 404)
        # With a duty: also the names of that grade, but not the records.
        period = RegistrationPeriod.objects.create(year=self.year, opens=today, closes=today)
        duty = RegistrationDuty.objects.create(period=period, teacher=me)
        duty.grades.set([other.grade_level])
        self.assertEqual(rows(f"section={other.pk}"), [])
        found = rows(f"registering=1&section={other.pk}")
        self.assertIn(stranger, {r["id"] for r in found})
        self.assertFalse(next(r for r in found if r["id"] == stranger)["can_open"])
        self.ok(t.get(f"/api/students/{stranger}"), 404)
        self.assertEqual([g["id"] for g in self.ok(t.get("/api/students/my-filters"))["registering"]["grades"]], [other.grade_level_id])
        period.closes = period.opens = today - datetime.timedelta(1)
        period.save()
        self.assertEqual(rows(f"registering=1&section={other.pk}"), [])
        # The office still sees everybody, and a closed year ends a teacher's view.
        self.assertGreater(self.ok(self.as_("registrar").get("/api/students?q=DSS"))["count"], 50)
        AcademicYear.objects.update(status="closed")
        self.assertEqual(rows(f"section={mine.pk}"), [])

    def test_registration_and_monthly_fees_and_reminders(self):
        from connect.jobs import daily
        from connect.models import OutMessage
        from finance.models import FeeHead, FeePlan, Invoice

        money, boss, today = self.as_("accountant"), self.connect(), timezone.localdate()
        head = FeeHead.objects.create(name="Monthly")
        months = self.ok(money.get(f"/api/fee-plans/monthly?year={self.year.pk}"))
        now = next(m for m in months if str(m["start"]) <= str(today) <= str(m["end"]) or m is months[-1])
        past = months[0]
        body = {"year": self.year.pk, "months": [past["id"], now["id"]], "due_day": 30, "lines": [{"head": head.pk, "amount": "500"}], "grades": [GradeLevel.objects.get(order=9).pk]}
        School.objects.update(ownership="government")
        self.ok(money.post("/api/fee-plans/monthly", body, format="json"), 400)
        School.objects.update(ownership="private")
        self.ok(self.as_("alemitu").post("/api/fee-plans/monthly", body, format="json"), 403)
        self.assertEqual(self.ok(money.post("/api/fee-plans/monthly", body, format="json"), 201)["plans"], 2)
        self.ok(money.post("/api/fee-plans/monthly", body, format="json"), 400)
        plan = FeePlan.objects.get(kind="monthly", name__endswith=now["name"])
        self.ok(money.post("/api/fee-plans", {"year": self.year.pk, "name": "Registration", "kind": "registration", "due_date": str(today - datetime.timedelta(3)), "lines": [{"head": head.pk, "amount": "300"}]}, format="json"), 201)
        made = self.ok(self.as_("registrar").post("/api/students", {"first_name": "Nafisa", "father_name": "Jemal", "sex": "F", "birth_date": "2012-02-03", "year": self.year.pk, "grade_level": GradeLevel.objects.get(order=9).pk,
                       "guardian_name": "Jemal Ali", "guardian_phone": "0912000001", "guardian_relationship": "father"}, format="json"), 201)
        # The month that ended before the student came is not billed.
        self.assertEqual(sorted(f["name"] for f in made["fees"]), sorted(["Registration", plan.name]))
        self.assertTrue(all(str(f["due_date"]) >= str(today) for f in made["fees"]))
        # The job bills the others once, and reminds once.
        due = plan.due_date
        daily(today)
        billed = Invoice.objects.filter(plan=plan).count()
        self.assertGreater(billed, 1)
        sms = OutMessage.objects.filter(event="fee_due", to="+251912000001")
        before = sms.count()
        daily(due - datetime.timedelta(7)), daily(due - datetime.timedelta(7)), daily(due - datetime.timedelta(6))
        self.assertEqual(Invoice.objects.filter(plan=plan).count(), billed)
        self.assertLessEqual(sms.count() - before, 1)
        self.assertEqual(sms.filter(text__contains=f"{due:%d/%m/%Y}").count(), 1)
        # Late: once at first, and again after the school's number of days.
        late = OutMessage.objects.filter(event="fee_late", to="+251912000001")
        daily(due + datetime.timedelta(1)), daily(due + datetime.timedelta(2))
        first = late.count()
        daily(due + datetime.timedelta(15))
        self.assertEqual((first > 0, late.count() > first), (True, True))
        # The school can switch it off.
        self.ok(boss.put("/api/message-rules", {"event": "fee_late", "app": False, "sms": False}, format="json"))
        count = late.count()
        daily(due + datetime.timedelta(40))
        self.assertEqual(late.count(), count)

    def test_phone_sends_and_reports(self):
        from connect.jobs import ask_phone, expire
        from connect.models import OutMessage, SmsSender

        boss = self.as_("principal")
        put = lambda **d: boss.put("/api/sms-sender", {"way": "phone", "address": "192.168.1.20", "username": "sms", "password": "secret", **d}, format="json")
        for bad in ("127.0.0.1:8080", "169.254.169.254", "8.8.8.8", "example.com", "192.168.1.20:22", "[::1]:8080"):
            self.ok(put(address=bad), 400)
        with override_settings(PHONE_ON_NETWORK=False):
            self.ok(put(), 400)
        saved = self.ok(put(from_hour=0, to_hour=24))
        self.assertNotIn("secret", str(saved))
        self.ok(boss.put("/api/sms-sender", {"way": "phone", "address": "192.168.1.99"}, format="json"), 400)  # the password never goes to a new address unasked
        self.ok(self.as_("registrar").put("/api/sms-sender", {"way": "off"}, format="json"), 403)
        with FakePhone() as phone:
            self.assertTrue(self.ok(boss.post("/api/sms-sender/test", {"to": "0911 22 33 44"}, format="json"))["ok"])
            self.assertEqual((phone.taken[0]["path"], phone.taken[0]["phoneNumbers"]), ("/messages", ["+251911223344"]))
            self.assertTrue(phone.taken[0]["auth"].startswith("Basic "))
            self.ok(boss.post("/api/messages", {"channel": "sms", "audience": "staff", "text": "Meeting at 9"}, format="json"), 400 if not User.objects.exclude(phone="").filter(role_links__role="teacher").exists() else 201)
            self.ok(boss.post("/api/messages", {"channel": "sms", "audience": "families", "text": "Closed tomorrow"}, format="json"), 201)
            waiting = OutMessage.objects.filter(status="queued").count()
            self.assertGreater(waiting, 10)
            # The phone is away: nothing is lost, and it waits before the next try.
            phone.code = 500
            self.send_all()
            self.assertEqual(OutMessage.objects.filter(status="queued").count(), waiting)
            self.assertTrue(SmsSender.objects.get().error)
            phone.code = 202
            SmsSender.objects.update(retry_at=None, daily_limit=5)
            self.send_all()
            self.assertEqual(len(phone.taken), 5)  # the day's limit counts the test too
            SmsSender.objects.update(daily_limit=500)
            self.send_all()
            self.assertEqual(OutMessage.objects.filter(status="queued").count(), 0)
            self.assertEqual(len({n for m in phone.taken for n in m["phoneNumbers"]}), len(phone.taken))
            ask_phone(SmsSender.objects.get(), 500)
            self.assertEqual(OutMessage.objects.filter(status="phone").count(), 0)
            # A message from yesterday is dropped, not sent late.
            old = OutMessage.objects.create(batch="x", channel="sms", to="+251911223344", text="old")
            OutMessage.objects.filter(pk=old.pk).update(at=timezone.now() - datetime.timedelta(hours=25))
            expire(timezone.now())
            self.assertEqual(OutMessage.objects.get(pk=old.pk).status, "failed")

    def test_parents_hear_about_school_life(self):
        from assessment.models import ExamSlot
        from connect.jobs import daily
        from connect.models import OutMessage

        boss, today = self.connect(), timezone.localdate()
        sms = lambda event: OutMessage.objects.filter(event=event)
        section = Section.objects.filter(year=self.year, enrollments__isnull=False).first()
        rows = list(Enrollment.objects.filter(section=section, status="active"))
        day = today if today.weekday() != 6 else today - datetime.timedelta(1)
        AttendanceRecord.objects.filter(date=day).delete()
        mark = lambda status: self.ok(boss.put("/api/attendance", {"section": section.pk, "date": str(day), "rows": [{"enrollment": e.pk, "status": status if i == 0 else "present"} for i, e in enumerate(rows)]}, format="json"))
        mark("absent"), mark("absent")
        self.assertEqual(sms("attendance").count(), 1)
        self.assertIn("absent", sms("attendance").get().text)
        AttendanceRecord.objects.filter(date=day).delete()
        self.ok(boss.put("/api/message-rules", {"event": "attendance", "everyone": True, "text": "{student} {status} {wrong} {school.pk}"}, format="json"))
        mark("present")
        self.assertEqual(sms("attendance").count(), 1 + len(rows))
        self.assertNotIn("{wrong}", sms("attendance").first().text)
        # A meeting: at once, and the day before. Parents of several children get it once.
        self.ok(boss.post("/api/events", {"title": "Parents' meeting", "kind": "meeting", "start": str(today + datetime.timedelta(5)), "end": str(today + datetime.timedelta(5)), "audience": "all"}, format="json"), 201)
        at_once = sms("meeting").count()
        self.assertEqual(at_once, sms("meeting").values("to").distinct().count())
        daily(today), daily(today + datetime.timedelta(4)), daily(today + datetime.timedelta(4))
        self.assertEqual(sms("meeting").count(), 2 * at_once)
        self.ok(boss.post("/api/events", {"title": "Staff only", "kind": "meeting", "start": str(today), "end": str(today), "audience": "staff"}, format="json"), 201)
        self.assertEqual(sms("meeting").count(), 2 * at_once)
        # Exams: three days before the first one, once.
        ExamSlot.objects.all().delete()
        for i, a in enumerate(section.assignments.all()[:2]):
            ExamSlot.objects.create(term=self.year.terms.first(), assignment=a, name="Final", date=today + datetime.timedelta(10 + i), start=datetime.time(8, 30), end=datetime.time(10))
        daily(today + datetime.timedelta(6))
        self.assertEqual(sms("exam").count(), 0)
        daily(today + datetime.timedelta(7)), daily(today + datetime.timedelta(8)), daily(today + datetime.timedelta(11))
        self.assertEqual(sms("exam").count(), len(rows))

    def test_documents_and_their_approval(self):
        import io as bytes_io

        from assessment.models import ExamSlot
        from pypdf import PdfReader

        boss, dean, homeroom = self.as_("principal"), self.as_("director"), self.as_("alemitu")
        section = Section.objects.filter(year=self.year, homeroom_teacher__username="alemitu").first()
        other = Section.objects.filter(year=self.year).exclude(assignments__teacher__username="alemitu").exclude(homeroom_teacher__username="alemitu").first()
        term = self.year.terms.first()
        ExamSlot.objects.get_or_create(term=term, assignment=section.assignments.first(), name="Final", date=term.end_date, start=datetime.time(8, 30), end=datetime.time(10))
        p = f"section={section.pk}&term={term.pk}"
        words = {"class_list": "Student roster", "mark_roster": "Grade roster", "exam_result": "Exam results", "exam_schedule": "Exam timetable", "exam_sheet": "Papers collected", "mark_sheet": "Mark sheet", "timetable": "Class timetable"}
        name = section.enrollments.filter(status="active").first().student.first_name
        for kind, text in words.items():
            answer = boss.get(f"/api/papers/{kind}?{p}")
            self.assertEqual(answer.status_code, 200, (kind, getattr(answer, "data", "")))
            pages = " ".join(x.extract_text() for x in PdfReader(bytes_io.BytesIO(answer.content)).pages)
            self.assertIn(text, pages)
            if kind in ("class_list", "mark_roster", "exam_result", "exam_sheet", "mark_sheet"):
                self.assertIn(name, pages, kind)
            self.ok(homeroom.get(f"/api/papers/{kind}?{p}"))
            if other:
                self.ok(homeroom.get(f"/api/papers/{kind}?section={other.pk}&term={term.pk}"), 403)
            for who in ("parent", "student"):
                self.ok(self.as_(who).get(f"/api/papers/{kind}?{p}"), 403)
        self.ok(homeroom.get("/api/papers/teacher_timetable"))
        self.ok(boss.get(f"/api/papers/mark_roster?grade={section.grade_level_id}&year={self.year.pk}"))
        # The homeroom teacher sends the roster; the director and the principal approve, in this order.
        sent = self.ok(homeroom.post("/api/approvals", {"kind": "mark_roster", "section": section.pk}, format="json"), 201)
        self.assertEqual((sent["state"], sent["waits_for"]), ("waiting", "Academic director"))
        self.ok(homeroom.post("/api/approvals", {"kind": "mark_roster", "section": section.pk}, format="json"), 400)
        at = f"/api/approvals/{sent['id']}"
        self.ok(homeroom.post(f"{at}/decide", {"approve": True}, format="json"), 403)
        self.ok(boss.post(f"{at}/decide", {"approve": True}, format="json"), 403)
        self.assertEqual([x["id"] for x in self.ok(dean.get("/api/approvals?state=mine"))["results"]], [sent["id"]])
        self.ok(dean.post(f"{at}/decide", {"approve": True}, format="json"))
        self.ok(dean.post(f"{at}/decide", {"approve": True}, format="json"), 403)
        self.ok(boss.post(f"{at}/decide", {"approve": False}, format="json"), 400)
        self.assertEqual(self.ok(boss.post(f"{at}/decide", {"approve": True}, format="json"))["state"], "approved")
        text = " ".join(x.extract_text() for x in PdfReader(bytes_io.BytesIO(homeroom.get(f"{at}/file").content)).pages)
        self.assertIn(sent["number"], text)
        self.assertIn(User.objects.get(username="principal").display_name, text)
        self.ok(self.as_("accountant").get(f"{at}/file"), 404)
        # Sent back with a reason.
        again = self.ok(homeroom.post("/api/approvals", {"kind": "mark_roster", "section": section.pk}, format="json"), 201)
        self.assertEqual(self.ok(dean.post(f"/api/approvals/{again['id']}/decide", {"approve": False, "reason": "Two marks are missing"}, format="json"))["reason"], "Two marks are missing")
        # The school changes the steps. The sender's own step counts as done by sending.
        self.ok(dean.put("/api/approval-steps", {"kind": "timetable", "steps": []}, format="json"), 403)
        self.ok(boss.put("/api/approval-steps", {"kind": "timetable", "steps": ["office"]}, format="json"), 400)
        self.ok(boss.put("/api/approval-steps", {"kind": "timetable", "steps": ["principal"]}, format="json"))
        self.assertEqual(self.ok(boss.post("/api/approvals", {"kind": "timetable", "section": section.pk}, format="json"), 201)["state"], "approved")
        self.ok(boss.post("/api/approvals", {"kind": "exam_sheet", "section": section.pk, "term": term.pk}, format="json"), 400)


class OfficeApprovalTests(ManySchoolsTests):
    def test_office_chooses_before_it_sees_students(self):
        desk = self.as_("registrar")
        for q in ("", "?status=active", "?q=a", "?page=2"):
            self.assertEqual(desk.get(f"/api/students{q}").data.get("results", []), [], q)
        self.assertEqual(self.ok(desk.get("/api/students"))["count"], 0)
        self.assertEqual(len(desk.get("/api/students/export").content.splitlines()), 1)
        with in_school(self.a):
            grade = GradeLevel.objects.get(order=9)
        self.assertEqual(self.ok(desk.get(f"/api/students?grade_level={grade.pk}"))["count"], 20)
        self.assertGreater(len(desk.get(f"/api/students/export?grade_level={grade.pk}").content.splitlines()), 20)

    def test_platform_stops_one_administrator(self):
        boss, admin = self.as_("superadmin"), User.all_schools.get(username="rift.admin")
        at, body = f"/api/schools/{self.b.pk}/admin-active", {"user": admin.pk, "active": False}
        web = self.as_("rift.admin")
        for name in ("rift.admin", "cityoffice", "principal"):
            self.ok(self.as_(name).post(at, body, format="json"), 403)
        other = User.all_schools.get(username="rift.teacher")
        self.ok(boss.post(at, {"user": other.pk, "active": False}, format="json"), 404)
        self.ok(boss.post(f"/api/schools/{self.a.pk}/admin-active", body, format="json"), 404)
        self.ok(boss.post(at, body, format="json"))
        self.ok(web.get("/api/auth/me"), 401)
        self.ok(self.as_("rift.teacher").get("/api/auth/me"))
        self.ok(boss.post(at, {**body, "active": True}, format="json"))
        self.ok(self.as_("rift.admin").get("/api/school"))

    def test_way_of_a_student_and_steps_of_a_year(self):
        boss = self.as_("principal")
        with in_school(self.a):
            e = Enrollment.objects.filter(section__assignments__teacher__username="alemitu", status="active").first()
            parent = e.student.guardian_links.first().guardian.user
        at = f"/api/journey/{e.student_id}"
        self.assertTrue(any(g["rows"] for g in self.ok(boss.get(at))["levels"]))
        for stranger in ("spy", "rift.admin", "superadmin", "cityoffice"):
            self.ok(self.as_(stranger).get(at), 404)
        money = lambda who: [r["fees"] for g in self.ok(who.get(at))["levels"] for r in g["rows"]]
        self.assertEqual((money(self.as_("alemitu")), any(money(boss))), ([None], True))
        if parent:
            self.assertTrue(any(money(self.as_(parent.username))))
        steps = self.ok(boss.get("/api/year-steps"))
        self.assertEqual(steps["total"], sum(len(g["steps"]) for g in steps["groups"]))
        self.assertEqual(sum(bool(s.get("next")) for g in steps["groups"] for s in g["steps"]), 1)
        for name in ("alemitu", "parent", "superadmin"):
            self.ok(self.as_(name).get("/api/year-steps"), 403)
        # The profile says Grade 8, but Grade 12 still has classes: Grade 12 is the one that graduates.
        self.ok(boss.patch("/api/school", {"to_level": 8}, format="json"))
        with in_school(self.a):
            self.assertEqual([g.order for g in GradeLevel.objects.filter(is_final=True)], [12])
        # A government school has no monthly fee to plan.
        School.objects.filter(pk=self.a.pk).update(ownership="government")
        self.assertNotIn("Monthly fee", [s["title"] for g in self.ok(boss.get("/api/year-steps"))["groups"] for s in g["steps"]])

    def test_school_designs_its_website_and_switches_it(self):
        web, admin, boss = APIClient(), self.as_("rift.admin"), self.as_("superadmin")
        at = "/api/public/site?school=rift"
        picture = lambda who: self.ok(who.post("/api/web-posts", {"kind": "design", "title": "Yard", "date": str(timezone.localdate()), "image": SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)}), 201)["id"]
        # A new school's website is off: a visitor learns only that it is closed.
        closed = self.ok(web.get(at))
        self.assertEqual((closed["closed"], "design" in closed, "news" in closed), (True, False, False))
        mine, foreign = picture(admin), picture(self.as_("boku.admin"))
        self.ok(web.get(f"/api/public/image/{mine}"), 404)
        self.ok(admin.get(f"/api/public/image/{mine}"))
        self.assertFalse(next(s for s in self.ok(web.get("/api/public/schools")) if s["code"] == "RIFT")["website"])
        for name in ("rift.teacher", "superadmin"):
            self.assertEqual(self.as_(name).put("/api/website", {"design": {}}, format="json").status_code, 403, name)
            self.assertEqual(self.as_(name).post("/api/website/switch", {"on": True}, format="json").status_code, 403, name)
        self.ok(web.put("/api/website", {"design": {}}, format="json"), 401)
        design = self.ok(admin.get("/api/website"))["draft"]
        design.update(look="friendly", theme="teal", notice="Welcome", evil="<script>", links={"facebook": "facebook.com/rift", "other": "https://x.com"})
        design["hero"].update(title="Learn with joy", image=mine, style="split")
        design["blocks"] = [{"type": "numbers", "title": "N", "show": ["students", "phones"]}, {"type": "text", "title": "T", "text": "<b>x</b>", "image": foreign, "tone": "pink"}, {"type": "text", "id": "text-1", "on": False, "title": "Hidden"}]
        saved = self.ok(admin.put("/api/website", {"design": design}, format="json"))["draft"]
        self.assertNotIn("evil", saved)
        self.assertEqual((saved["links"], saved["hero"]["image"], saved["blocks"][0]["show"], saved["blocks"][1]["image"], saved["blocks"][1]["tone"]), ({"facebook": "https://facebook.com/rift"}, mine, ["students"], None, "plain"))
        self.assertEqual(len({b["id"] for b in saved["blocks"]}), 3)
        for bad in ({"links": {"facebook": "https://evil.com/facebook.com"}}, {"links": {"telegram": "javascript:alert(1)"}}, {"blocks": [{"type": "html"}]}, {"blocks": [{"type": "text"}] * 31}, {"blocks": ["x"]}):
            self.ok(admin.put("/api/website", {"design": {**design, **bad}}, format="json"), 400)
        self.ok(admin.put("/api/website", {"design": "x"}, format="json"), 400)
        # On, but the draft waits for publishing. Numbers are public only when shown.
        self.ok(admin.post("/api/website/switch", {"on": True}, format="json"))
        site = self.ok(web.get(at))
        self.assertEqual((site["design"]["hero"]["title"], site["numbers"]), ("Rift Valley Academy", {}))
        self.assertEqual(self.ok(web.get(f"{at}&preview=1"))["design"]["hero"]["title"], "Rift Valley Academy")
        self.assertEqual(self.ok(admin.get(f"{at}&preview=1"))["design"]["hero"]["title"], "Learn with joy")
        self.assertEqual(self.ok(self.as_("boku.admin").get(f"{at}&preview=1"))["design"]["hero"]["title"], "Rift Valley Academy")
        self.ok(admin.post("/api/website/publish"))
        site = self.ok(web.get(at))
        self.assertEqual((site["design"]["hero"]["title"], list(site["numbers"])), ("Learn with joy", ["students"]))
        self.ok(web.get(f"/api/public/image/{mine}"))
        # The school closes it; then the platform does, and the school cannot open it again.
        self.ok(admin.post("/api/website/switch", {"on": False}, format="json"))
        self.assertTrue(self.ok(web.get(at))["closed"])
        self.ok(admin.post("/api/website/switch", {"on": True}, format="json"))
        self.ok(admin.post(f"/api/schools/{self.b.pk}/website", {"allowed": False}, format="json"), 403)
        self.ok(self.as_("cityoffice").post(f"/api/schools/{self.b.pk}/website", {"allowed": False}, format="json"), 403)
        self.ok(boss.post(f"/api/schools/{self.b.pk}/website", {"allowed": False}, format="json"))
        self.assertTrue(self.ok(web.get(at))["closed"])
        self.ok(web.get("/api/public/page/about?school=rift"), 404)
        self.ok(admin.post("/api/website/switch", {"on": True}, format="json"), 400)
        self.ok(boss.post(f"/api/schools/{self.b.pk}/website", {"allowed": True}, format="json"))
        self.assertFalse(self.ok(web.get(at))["closed"])

    def test_government_school_sends_to_its_own_office_only(self):
        from network.models import Area
        from operations.models import Certificate, CertificateTemplate

        school = self.a
        school.ownership, school.area = "government", Area.objects.filter(kind="woreda").first()
        school.save()
        make = lambda name, area: (User.objects.create(username=name, first_name=name.title(), area=area), UserRole.objects.create(user=User.all_schools.get(username=name), role="officer"))
        make("near", school.area), make("above", school.area.parent)
        make("far", Area.objects.filter(kind="woreda").exclude(parent=school.area.parent).first())
        desk, boss, near, far = self.as_("registrar"), self.as_("principal"), self.as_("near"), self.as_("far")
        with in_school(school):
            student = Student.objects.first()
            row = Certificate.objects.create(number="T1", template=CertificateTemplate.objects.first() or CertificateTemplate.objects.create(name="x", title="Leaving", text="x"), student=student, text="Words", issued_on=timezone.localdate(), issued_by=User.objects.get(username="principal"))
        sent = self.ok(desk.post("/api/approvals", {"kind": "certificate", "certificate": row.pk}, format="json"), 201)
        at = f"/api/approvals/{sent['id']}"
        self.assertEqual([p["label"] for p in sent["path"]], ["Principal", "Education office"])
        # The office sees nothing before the school is finished.
        self.assertEqual(self.ok(near.get("/api/approvals"))["results"], [])
        self.ok(near.get(f"{at}/file"), 404)
        self.ok(boss.post(f"{at}/decide", {"approve": True}, format="json"))
        self.assertEqual(len(self.ok(near.get("/api/approvals?state=mine"))["results"]), 1)
        for stranger in (far, self.as_("superadmin"), self.as_("spy")):
            self.ok(stranger.get(f"{at}/file"), 404)
            self.ok(stranger.post(f"{at}/decide", {"approve": True}, format="json"), 404)
        self.ok(boss.post(f"{at}/decide", {"approve": True}, format="json"), 403)
        done = self.ok(near.post(f"{at}/decide", {"approve": True}, format="json"))
        self.assertEqual((done["state"], done["path"][1]["sign"]["name"]), ("approved", "Near"))
        self.assertTrue(near.get(f"{at}/file").content.startswith(b"%PDF"))
        self.assertTrue(self.ok(desk.get(at))["path"][1]["sign"]["approved"])

    def test_messenger_works_for_each_school_alone(self):
        from connect.jobs import Messenger
        from connect.models import OutMessage, SmsSender

        with in_school(self.b):
            SmsSender.objects.create(way="phone", address="192.168.1.9:8080", username="b", password="b", from_hour=0, to_hour=24)
            OutMessage.objects.create(batch="b", channel="sms", to="+251911000001", text="from B")
        with in_school(self.a):
            OutMessage.objects.create(batch="a", channel="sms", to="+251911000002", text="from A")
        with FakePhone() as phone, override_settings(PHONE_ON_NETWORK=True):
            Messenger().turn()
        self.assertIn("from B", [m["textMessage"]["text"] for m in phone.taken])
        self.assertNotIn("from A", [m["textMessage"]["text"] for m in phone.taken])
        self.assertEqual(OutMessage.all_schools.get(text="from A").status, "queued")
        self.assertTrue(SmsSender.all_schools.filter(school=self.a, way="off", last_seen__isnull=False).exists())


@override_settings(AI_KEY="test-key", AI_SCHOOL_CAP=100)
class AssistantTests(OfficeTests):
    """The AI helper with an answer we write ourselves. No test talks to the real service."""

    def answer(self, data, stop="end_turn"):
        """Stands in for the network. Remembers what was sent."""
        import json
        from unittest.mock import patch

        sent = self.sent = []

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

        def open_(request, timeout):
            sent.append((request, json.loads(request.data)))
            found = data(sent[-1][1]) if callable(data) else data
            return Answer(json.dumps({"stop_reason": stop, "usage": {"input_tokens": 50, "output_tokens": 20}, "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": found if isinstance(found, str) else json.dumps(found)}]}).encode())

        return patch("assistant.client.OPENER.open", open_)

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.ok(self.as_("principal").put("/api/ai", {"on": True, "monthly_limit": 50}, format="json"))

    def test_switch_limit_and_failures(self):
        import urllib.error
        from unittest.mock import patch

        from assistant.models import AiUse

        boss, desk, body = self.as_("principal"), self.as_("registrar"), {"note": "School is closed on Friday", "languages": ["en"]}
        good = {"versions": [{"language": "English", "title": "", "text": "School is closed on Friday."}]}
        self.ok(desk.put("/api/ai", {"on": False}, format="json"), 403)
        self.assertNotIn("used", self.ok(desk.get("/api/ai")))
        self.ok(boss.put("/api/ai", {"monthly_limit": 101}, format="json"), 400)
        self.ok(self.as_("parent").get("/api/ai"), 403)
        with self.answer(good):
            self.ok(desk.post("/api/ai/message", body, format="json"))
            request, sent = self.sent[0]
            self.assertEqual((request.full_url, request.get_header("Authorization"), request.get_header("Anthropic-version")), ("https://api.anthropic.com/v1/messages", "Bearer test-key", "2026-10-21"))
            self.assertEqual(sent["output_config"]["format"]["schema"]["additionalProperties"], False)
            for who in ("parent", "student", "alemitu", "accountant"):
                self.ok(self.as_(who).post("/api/ai/message", body, format="json"), 403)
            self.ok(boss.put("/api/ai", {"monthly_limit": 1}, format="json"))
            self.assertIn("used up", str(self.ok(desk.post("/api/ai/message", body, format="json"), 400)))
            self.ok(boss.put("/api/ai", {"monthly_limit": 50, "on": False}, format="json"))
            self.assertIn("off", str(self.ok(desk.post("/api/ai/message", body, format="json"), 400)))
            self.assertEqual(len(self.sent), 1)
        self.ok(boss.put("/api/ai", {"on": True}, format="json"))
        # A failure of the service costs the school nothing and shows no secret.
        for error in (OSError("no route"), *[urllib.error.HTTPError("u", c, "x", {}, io.BytesIO(b"secret detail")) for c in (400, 401, 404, 429, 529)]):
            with patch("assistant.client.OPENER.open", side_effect=error):
                text = str(self.ok(desk.post("/api/ai/message", body, format="json"), 400))
                self.assertNotIn("secret", text)
                self.assertNotIn("test-key", text)
        self.assertEqual(self.ok(boss.get("/api/ai"))["used"], 1)
        # Half an answer, or a wrong one, is never shown. It counts, because it was paid for.
        for data, stop in ((good, "max_tokens"), (good, "refusal"), ("not json", "end_turn")):
            with self.answer(data, stop):
                self.ok(desk.post("/api/ai/message", body, format="json"), 400)
        self.assertEqual((self.ok(boss.get("/api/ai"))["used"], AiUse.objects.filter(counts=False).count()), (4, 6))
        with override_settings(AI_KEY=""):
            self.assertFalse(self.ok(boss.get("/api/ai"))["ready"])
            self.ok(boss.put("/api/ai", {"on": True}, format="json"), 400)
            self.ok(desk.post("/api/ai/message", body, format="json"), 400)

    def test_superadmin_enters_the_key_in_the_portal(self):
        import tempfile
        from pathlib import Path

        from assistant.client import key

        boss = User.objects.create(username="top", school=None)
        UserRole.objects.create(user=boss, role="platform")
        User.all_schools.filter(pk=boss.pk).update(school=None)
        top, good = self.as_("top"), "sk-ant-api03-" + "a" * 40
        with override_settings(AI_KEY="", AI_KEY_FILE=Path(tempfile.mkdtemp()) / "ai.key"):
            for who in ("admin", "principal", "parent"):
                for call in ("get", "put", "post"):
                    self.ok(getattr(self.as_(who), call)("/api/ai/platform", {"key": good}, format="json"), 403)
            self.ok(top.post("/api/ai/platform"), 400)
            for bad in ("hello", "sk-ant-short", good + " x", good + "\n\rX: y"):
                self.ok(top.put("/api/ai/platform", {"key": bad}, format="json"), 400)
            saved = top.put("/api/ai/platform", {"key": f" {good}\n"}, format="json")
            self.assertTrue(self.ok(saved)["key"])
            self.assertNotIn(good, saved.content.decode() + str(list(AuditLog.all_schools.values_list("summary", "after"))))
            self.assertEqual(key(), good)
            with self.answer({"answer": "yes"}):
                self.assertTrue(self.ok(top.post("/api/ai/platform"))["ok"])
                self.assertEqual(self.sent[0][0].get_header("Authorization"), f"Bearer {good}")
            self.assertTrue(self.ok(self.as_("principal").get("/api/ai"))["ready"])
            self.ok(top.put("/api/ai/platform", {"key": ""}, format="json"))
            self.assertFalse(self.ok(self.as_("principal").get("/api/ai"))["ready"])
        self.ok(top.put("/api/ai/platform", {"key": good}, format="json"), 400)  # backend/.env wins

    def test_message_hides_people(self):
        child = Student.objects.first()
        full = f"{child.first_name} {child.father_name}"
        note = f"Tell the family of {full} to call 0911 223344 or office@school.et before 2027-01-12"

        def reply(sent):
            text = sent["messages"][0]["content"]
            self.assertNotIn(full, text)
            self.assertNotIn("0911", text)
            self.assertNotIn("office@", text)
            self.assertIn("2027-01-12", text)
            return {"versions": [{"language": "Amharic", "title": "", "text": "[NAME3] [CONTACT1]"}, {"language": "Afaan Oromo", "title": "", "text": "Maatii [NAME3], [CONTACT1] [CONTACT2] bilbilaa."}]}

        with self.answer(reply):
            made = self.ok(self.as_("principal").post("/api/ai/message", {"note": note, "languages": ["om", "am"]}, format="json"))["versions"]
        self.assertEqual([v["language"] for v in made], ["om", "am"])
        self.assertIn(full, made[0]["text"])
        self.assertIn("0911 223344", made[0]["text"])
        self.assertEqual((made[0]["lost"], made[1]["lost"]), ([], ["office@school.et"]))
        for bad in ({"note": "x"}, {"languages": []}, {"languages": ["fr"]}, {"note": "a" * 1501}):
            self.ok(self.as_("principal").post("/api/ai/message", {"note": note, "languages": ["en"], **bad}, format="json"), 400)

    def test_comments_send_no_name_and_save_nothing(self):
        boss = self.as_("principal")
        section = Section.objects.filter(year=self.year, homeroom_teacher__username="alemitu").first()
        term, rows = self.year.terms.first(), list(Enrollment.objects.filter(section=section, status="active").select_related("student"))
        sheet = MarkSheet.objects.filter(term=term, assignment__section=section).first()
        SubjectResult.objects.filter(sheet__assignment__section=section).delete()
        for e in rows[:2]:
            SubjectResult.objects.create(sheet=sheet, enrollment=e, status="complete", total=81, earned=81, letter="B", passed=True)
        body = {"section": section.pk, "term": term.pk, "language": "en", "enrollments": [e.pk for e in rows[:3]]}

        def reply(sent):
            text = sent["system"] + sent["messages"][0]["content"]
            for e in rows:
                self.assertNotIn(e.student.father_name + " ", text)
                self.assertNotIn(e.student.student_no, text)
            return {"comments": [{"student": 1, "comment": "[NAME] works well."}, {"student": 2, "comment": "x" * 400}, {"student": 9, "comment": "nobody"}]}

        before = list(TermResult.objects.values_list("pk", "comment"))
        with self.answer(reply):
            made = self.ok(self.as_("alemitu").post("/api/ai/comments", body, format="json"))
            self.assertEqual(made["rows"], [{"enrollment": rows[0].pk, "comment": f"{rows[0].student.first_name} works well."}])
            self.assertEqual(set(made["left"]), {rows[1].pk, rows[2].pk})
            other = Enrollment.objects.exclude(section=section).first().pk
            self.ok(boss.post("/api/ai/comments", {**body, "enrollments": [other]}, format="json"), 400)
            self.ok(boss.post("/api/ai/comments", {**body, "enrollments": [rows[2].pk]}, format="json"), 400)  # no marks
            self.ok(self.as_("bikila").post("/api/ai/comments", body, format="json"), 403 if section.homeroom_teacher.username != "bikila" else 200)
            self.ok(self.as_("registrar").post("/api/ai/comments", body, format="json"), 403)
            self.assertEqual(len(self.sent), 1)
        self.assertEqual(list(TermResult.objects.values_list("pk", "comment")), before)

    def test_website_design_is_a_suggestion(self):
        from connect.models import Website, WebPost
        from connect.website import default_design

        boss = self.as_("principal")
        picture = WebPost.objects.create(kind="design", title="Yard", date=timezone.localdate(), image="x.png").pk
        design = default_design(School.get())
        design["hero"]["image"] = picture
        design["blocks"][0:0] = [{"id": "text-1", "type": "text", "title": "Old", "text": "Old", "image": picture, "side": "left", "tone": "plain", "on": True}, {"id": "team", "type": "people", "title": "Team", "people": [{"name": "Almaz", "role": "Director", "image": None}]},
                                 {"id": "go", "type": "buttons", "title": "", "buttons": [{"title": "Library", "url": "/library"}, {"title": "Ministry", "url": "moe.gov.et"}]}]
        section = lambda **x: {"id": "", "type": "text", "title": "T", "tone": "plain", "text": "", "items": [], **x}

        def reply(sent):
            self.assertNotIn("Almaz", sent["messages"][0]["content"])
            return {"look": "friendly", "theme": "teal", "header": "dark", "notice": "", "hero": {"style": "split", "title": "Joy", "text": "<script>x</script>", "button": "Apply"},
                    "sections": [section(id="text-1", title="New", text="New words"), section(type="faq", items=[{"title": "When?", "text": "Soon"}]), section(type="news", id="text-1")]}

        body = {"wish": "Make it friendly for children", "language": "en", "design": design}
        before = Website.objects.first() and Website.objects.first().draft
        with self.answer(reply):
            made = self.ok(boss.post("/api/ai/website", body, format="json"))["design"]
            for who in ("director", "registrar", "alemitu", "parent"):
                self.ok(self.as_(who).post("/api/ai/website", body, format="json"), 403)
            self.ok(boss.post("/api/ai/website", {**body, "wish": ""}, format="json"), 400)
        kinds = [b["type"] for b in made["blocks"]]
        self.assertEqual((made["look"], made["hero"]["image"], made["hero"]["title"]), ("friendly", picture, "Joy"))
        self.assertEqual(kinds, ["text", "people", "buttons", "faq", "news"])
        self.assertEqual((made["blocks"][0]["image"], made["blocks"][0]["text"], made["blocks"][1]["people"][0]["name"]), (picture, "New words", "Almaz"))
        self.assertEqual(made["blocks"][2]["buttons"][1]["url"], "https://moe.gov.et")
        self.assertEqual(Website.objects.first() and Website.objects.first().draft, before)  # nothing is saved
        for bad in ("javascript:alert(1)", "//evil.com", "https://a@evil.com", "data:text/html,x", "/\\evil.com", "https://nodot"):
            self.ok(boss.put("/api/website", {"design": {**design, "blocks": [{"type": "buttons", "buttons": [{"title": "x", "url": bad}]}]}}, format="json"), 400)

    def test_questions_are_checked_and_not_saved(self):
        from learning.models import Question

        q = lambda **x: {"text": "2 + 2?", "options": ["3", "4", "5", "6"], "right": 1, "why": "Two and two.", **x}
        body = {"subject": Curriculum.objects.first().subject_id, "grade_level": GradeLevel.objects.get(order=9).pk, "topic": "Addition", "count": 5, "language": "en"}
        before = Question.objects.count()
        with self.answer({"questions": [q(), q(options=["1", "1", "2", "3"]), q(right=4), q(options=["1", "2"]), q(text=" ")]}):
            made = self.ok(self.as_("alemitu").post("/api/ai/questions", body, format="json"))
            self.assertEqual((len(made["questions"]), made["questions"][0]["correct"]), (1, [1]))
            for bad in ({"count": 11}, {"topic": ""}, {"lesson": "a" * 12001}, {"language": "xx"}):
                self.ok(self.as_("alemitu").post("/api/ai/questions", {**body, **bad}, format="json"), 400)
            self.ok(self.as_("registrar").post("/api/ai/questions", body, format="json"), 403)
        self.assertEqual(Question.objects.count(), before)
        # The teacher adds the good one through the normal door.
        good = made["questions"][0]
        self.ok(self.as_("alemitu").post("/api/questions", {"subject": body["subject"], "grade_level": body["grade_level"], "text": good["text"], "options": good["options"], "correct": good["correct"], "marks": 1}, format="json"), 201)


# The two classes above borrow the setup, not the tests, of the classes they extend.
for own, base in ((SchoolDayTests, OfficeTests), (OfficeApprovalTests, ManySchoolsTests), (AssistantTests, OfficeTests)):
    for name in [n for n in vars(base) if n.startswith("test_")]:
        setattr(own, name, None)


class WholeSchoolLifeTests(TestCase):
    """One child from Nursery to the Grade 12 certificate, fifteen school years, only through the actions staff use."""

    def ok(self, response, code=200):
        self.assertEqual(response.status_code, code, getattr(response, "data", response.content[:300]))
        return getattr(response, "data", response)

    def as_(self, name):
        client = APIClient()
        client.force_login(User.all_schools.get(username=name))
        return client

    def on(self, day, hour=9):
        """The system believes it is this day."""
        from unittest.mock import patch

        moment = datetime.datetime(day.year, day.month, day.day, hour, tzinfo=datetime.timezone.utc)
        return patch("django.utils.timezone.now", lambda: moment)

    def setUp(self):
        from django.core.management import call_command
        from network.models import Area

        with override_settings(DEBUG=True):
            call_command("setup_platform", stdout=io.StringIO())
        User.all_schools.get_or_create(username="superadmin")
        with self.on(D(2026, 8, 20)):
            boss = self.as_("superadmin")
            made = self.ok(boss.post("/api/schools", {"name": "Long Way School", "code": "LONG", "ownership": "private", "from_level": -2, "to_level": 12, "area": Area.objects.filter(kind="woreda").first().pk, "admin_username": "long.admin"}, format="json"), 201)
        self.school = School.objects.get(pk=made["id"])
        with in_school(self.school):
            for name, role in (("long.boss", "principal"), ("long.dean", "director"), ("long.desk", "registrar"), ("long.money", "accountant"), ("long.teach", "teacher")):
                u = User.objects.create(username=name, first_name=name[5:].title(), last_name="Test", school=self.school)
                UserRole.objects.create(user=u, role=role)
            # The school plans 2019 E.C. itself, so the year made with the school is set to those days.
            year = AcademicYear.objects.get()
            AcademicYear.objects.filter(pk=year.pk).update(name="2019 E.C.", start_date=D(2026, 9, 14), end_date=D(2027, 7, 7))
            Term.objects.filter(year=year, sequence=1).update(start_date=D(2026, 9, 14), end_date=D(2027, 1, 31))
            Term.objects.filter(year=year, sequence=2).update(start_date=D(2027, 2, 8), end_date=D(2027, 7, 7))

    def test_nursery_to_graduation(self):
        from connect.jobs import daily
        from finance.models import FeeHead, FeePlan, Invoice
        from network.models import PublicExam

        student = None
        for n, order in enumerate(range(-2, 13)):
            if connection.vendor == "postgresql":
                # PostgreSQL does this by itself for saved data, but not inside the one long transaction of a test.
                with connection.cursor() as cursor:
                    cursor.execute("ANALYZE")
            start = 2026 + n
            day = lambda m, d: D(start if m > 8 else start + 1, m, d)
            with in_school(self.school):
                year = AcademicYear.objects.get(name=f"{2019 + n} E.C.")
                grade = GradeLevel.objects.get(order=order)
            with self.on(day(9, 1)):
                admin, boss, dean, desk, money = (self.as_(f"long.{x}") for x in ("admin", "boss", "dean", "desk", "money"))
                if n == 0:  # once: sections for every grade, subjects with teachers, fees
                    with in_school(self.school):
                        levels = list(GradeLevel.objects.all())
                        streams = {s.name: s.pk for s in __import__("academics.models", fromlist=["Stream"]).Stream.objects.all()}
                        teacher = User.objects.get(username="long.teach").pk
                        head = FeeHead.objects.create(name="Tuition").pk
                    for g in levels:
                        for name, stream in zip("AB", streams.values() if g.uses_streams else [None]):
                            s = self.ok(dean.post("/api/sections", {"year": year.pk, "grade_level": g.pk, "stream": stream, "name": name, "capacity": 40, "homeroom_teacher": teacher}, format="json"), 201)
                            self.ok(dean.post("/api/assignments/fill", {"section": s["id"]}, format="json"))
                    with in_school(self.school):
                        TeachingAssignment.objects.update(teacher=teacher)
                    period = self.ok(admin.post("/api/registration-periods", {"year": year.pk, "opens": str(day(8, 25).replace(year=2026)), "closes": str(day(9, 30))}, format="json"), 201)
                    self.ok(admin.post("/api/registration-duties", {"period": period["id"], "teacher": teacher, "grades": [levels[0].pk, levels[1].pk]}, format="json"), 201)
                    self.ok(money.post("/api/fee-plans", {"year": year.pk, "name": "Registration", "kind": "registration", "due_date": str(day(9, 20)), "lines": [{"head": head, "amount": "500"}]}, format="json"), 201)
                    months = self.ok(money.get(f"/api/fee-plans/monthly?year={year.pk}"))
                    self.assertEqual(self.ok(money.post("/api/fee-plans/monthly", {"year": year.pk, "months": [m["id"] for m in months], "due_day": 10, "lines": [{"head": head, "amount": "1000"}]}, format="json"), 201)["plans"], len(months))
                    made = self.ok(self.as_("long.teach").post("/api/students", {"first_name": "Hawi", "father_name": "Tolasa", "sex": "F", "birth_date": "2023-03-04", "year": year.pk, "grade_level": grade.pk, "guardian_name": "Tolasa Bekele", "guardian_phone": "0911556677", "guardian_relationship": "father"}, format="json"), 201)
                    student = made["student"]
                    self.assertEqual([f["name"] for f in made["fees"]], ["Registration"])
                with in_school(self.school):
                    e = Enrollment.objects.get(student=student, year=year)
                    self.assertEqual((e.grade_level.order, e.status, e.student.enrollments.count()), (order, "active", n + 1))
                if grade.uses_streams and not e.section_id:  # entering Grade 11 the student chooses a stream
                    with in_school(self.school):
                        natural = Section.objects.get(year=year, grade_level=grade, stream__name="Natural Science").pk
                    self.ok(desk.post(f"/api/enrollments/{e.pk}/place", {"section": natural}, format="json"))
                elif not e.section_id:
                    self.assertEqual(self.ok(desk.post("/api/enrollments/auto-place", {"year": year.pk}, format="json")), {"placed": 1, "left": 0})
                if year.status == "planned":
                    self.ok(boss.post(f"/api/years/{year.pk}/activate"))
                with in_school(self.school):
                    e.refresh_from_db()
                    self.assertIsNotNone(e.section_id, grade)
            # Attendance, and the fee of every month: billed on its day, then paid.
            with self.on(day(10, 5)):
                self.ok(self.as_("long.teach").put("/api/attendance", {"section": e.section_id, "date": str(day(10, 5) if day(10, 5).weekday() != 6 else day(10, 4)), "rows": [{"enrollment": e.pk, "status": "present"}]}, format="json"))
            for month in (9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7):
                with self.on(day(month, 5)), in_school(self.school):
                    daily()
            with self.on(day(7, 5)):
                money = self.as_("long.money")
                account = self.ok(money.get(f"/api/fees/student/{student}"))
                self.ok(money.post("/api/payments", {"student": student, "amount": str(account["balance"]), "method": "cash", "key": f"year-{start}-key"}, format="json"), 201)
                with in_school(self.school):
                    mine = Invoice.objects.filter(enrollment=e)
                    self.assertEqual((mine.filter(plan__kind="registration").count(), mine.filter(plan__kind="monthly").count(), mine.filter(balance__gt=0).count()), (1, FeePlan.objects.filter(year=year, kind="monthly").count(), 0), year)
                    self.assertGreaterEqual(mine.count(), 11)
            # Two semesters: marks, review, approval, publication.
            for term in range(2):
                with self.on(day(1, 30) if term == 0 else day(7, 6)):
                    teach, dean, boss = self.as_("long.teach"), self.as_("long.dean"), self.as_("long.boss")
                    with in_school(self.school):
                        t = year.terms.order_by("sequence")[term]
                        others = Section.objects.filter(year=year).exclude(pk=e.section_id)
                        others.update(capacity=40)
                    self.ok(dean.post("/api/sheets/prepare", {"term": t.pk}, format="json"))
                    with in_school(self.school):
                        sheets = list(MarkSheet.objects.filter(term=t, assignment__section=e.section_id).prefetch_related("assessments"))
                    self.assertTrue(sheets, grade)
                    for sheet in sheets:
                        with in_school(self.school):
                            cells = [{"enrollment": e.pk, "assessment": a.pk, "status": "scored", "score": str(a.max_mark * Decimal("0.8"))} for a in sheet.assessments.all()]
                        self.ok(teach.put(f"/api/sheets/{sheet.pk}/marks", {"marks": cells}, format="json"))
                        for who, step in ((teach, "submit"), (dean, "review"), (boss, "approve")):
                            self.ok(who.post(f"/api/sheets/{sheet.pk}/move", {"step": step}, format="json"))
                    self.ok(boss.post("/api/results/section/publish", {"section": e.section_id, "term": t.pk}, format="json"))
            with self.on(day(7, 7), 12):
                boss, desk, platform = self.as_("long.boss"), self.as_("long.desk"), self.as_("superadmin")
                if order in (6, 8, 12):
                    subjects = self.ok(platform.get("/api/network/options"))["exam_subjects"][order]
                    exam = self.ok(platform.post("/api/public-exams", {"grade": order, "ec_year": 2019 + n, "name": f"Grade {order} exam", "subjects": subjects, "state": "registration"}, format="json"), 201)["id"]
                    self.ok(desk.post("/api/candidates", {"exam": exam, "enrollments": [e.pk]}, format="json"), 201)
                    if order != 12:  # without the result nobody moves on
                        self.ok(boss.post("/api/promotion/calculate", {"section": e.section_id}, format="json"))
                        self.ok(boss.post("/api/promotion/approve", {"section": e.section_id}, format="json"), 400)
                    self.ok(platform.patch(f"/api/public-exams/{exam}", {"state": "results"}, format="json"))
                    row = self.ok(desk.get(f"/api/candidates?exam={exam}"))["rows"][0]["candidate"]
                    papers = [s for s in subjects if s.get("stream") in (None, "", "Natural Science")]
                    self.ok(desk.put("/api/candidates", {"exam": exam, "rows": [{"id": row["id"], "registration_no": "1", "scores": {s["name"]: 75 * s["max"] / 100 for s in papers}}]}, format="json"))
                    if order == 12:
                        self.ok(desk.patch(f"/api/candidates/{row['id']}", {"path": "university", "institution": "ASTU"}, format="json"))
                self.ok(boss.post("/api/promotion/calculate", {"section": e.section_id}, format="json"))
                self.assertEqual(self.ok(boss.post("/api/promotion/approve", {"section": e.section_id}, format="json")), {"approved": 1, "incomplete": 0})
                if order < 12:
                    new = self.ok(boss.post(f"/api/years/{year.pk}/copy", {"name": f"{2020 + n} E.C.", "start_date": str(D(start + 1, 9, 14)), "end_date": str(D(start + 2, 7, 7))}, format="json"), 201)
                    with in_school(self.school):
                        self.assertEqual(FeePlan.objects.filter(year=new["id"]).count(), FeePlan.objects.filter(year=year).count())
                        self.assertTrue(FeePlan.objects.filter(year=new["id"], kind="monthly", name__contains=f"{2020 + n}").exists())
                moved = self.ok(boss.post("/api/promotion/apply", {"section": e.section_id}, format="json"))
                self.assertEqual((moved["moved"], moved["graduated"]), (0, 1) if order == 12 else (1, 0))
                steps = self.ok(boss.get("/api/year-steps"))
                left = [s["title"] for g in steps["groups"] for s in g["steps"] if s["state"] != "done"]
                self.assertEqual(set(left) - {"Registration period and its teachers", "Next school year created"}, {"Year closed"}, grade)
                self.ok(boss.post(f"/api/years/{year.pk}/close"))
        with self.on(D(2041, 7, 7), 13):
            boss = self.as_("long.boss")
            way = self.ok(boss.get(f"/api/journey/{student}"))
            self.assertEqual((way["done"], len(way["levels"]), way["student"]["status"]), (15, 15, "graduated"))
            self.assertTrue(all(len(g["rows"]) == 1 and g["rows"][0]["fees"]["balance"] == 0 and g["rows"][0]["fees"]["months"] == g["rows"][0]["fees"]["months_paid"] for g in way["levels"]))
            self.assertEqual([g["name"] for g in way["levels"] if g["rows"][0]["exam"]], ["Grade 6", "Grade 8", "Grade 12"])
            self.assertEqual(way["levels"][-1]["rows"][0]["exam"]["institution"], "ASTU")
            for path in (f"/api/transcripts/{student}", f"/api/papers/transcript?student={student}"):
                self.assertTrue(boss.get(path).content.startswith(b"%PDF"))
            with in_school(self.school):
                leaving = __import__("operations.models", fromlist=["x"]).CertificateTemplate.objects.first().pk
            self.ok(self.as_("long.desk").post("/api/certificates", {"student": student, "template": leaving}, format="json"), 201)
            import json
            import os

            if os.getenv("WAY"):
                open(os.environ["WAY"], "w").write(json.dumps(way, default=str))
