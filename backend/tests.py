"""End-to-end tests: one school year from application to the next grade.   python manage.py test"""
import datetime
import io
from decimal import Decimal
from types import SimpleNamespace as NS

from django.core.files.uploadedfile import SimpleUploadedFile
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
        self.assertEqual(parent.notifications.count(), 1)
        self.ok(t1.put("/api/attendance", {"section": self.section.id, "date": str(day), "rows": rows}, format="json"))
        self.assertEqual(parent.notifications.count(), 1, "saving twice must not alert twice")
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
        from connect.views import send_batch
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
            send_batch("b")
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
        ours = [m for m in apps.get_models() if m.__module__.split(".")[0] in {"accounts", "academics", "students", "attendance", "assessment", "finance", "campuslife", "hr", "operations", "learning", "connect", "network"}]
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
