"""All REST routes in one place."""
from django.urls import path
from rest_framework.routers import SimpleRouter

from academics import views as ac
from accounts import views as acc
from assessment import views as ass
from assistant import views as ai
from attendance import views as att
from campuslife import views as life
from connect import reports as rep
from connect import views as con
from connect import website as site
from finance import views as fin
from hr import teachers as teach
from hr import views as hr
from learning import views as learn
from network import views as net
from operations import views as ops
from paperwork import views as paper
from students import journey as way
from students import registration as reg
from students import views as st

router = SimpleRouter(trailing_slash=False)
router.register("users", acc.UserViewSet, "user")
router.register("audit", acc.AuditViewSet, "audit")
router.register("notifications", acc.NotificationViewSet, "notification")

router.register("campuses", ac.CampusViewSet, "campus")
router.register("grading-scales", ac.GradingScaleViewSet, "grading-scale")
router.register("years", ac.AcademicYearViewSet, "year")
router.register("terms", ac.TermViewSet, "term")
router.register("grade-levels", ac.GradeLevelViewSet, "grade-level")
router.register("streams", ac.StreamViewSet, "stream")
router.register("subjects", ac.SubjectViewSet, "subject")
router.register("sections", ac.SectionViewSet, "section")
router.register("curriculum", ac.CurriculumViewSet, "curriculum")
router.register("assignments", ac.TeachingAssignmentViewSet, "assignment")
router.register("timetable", ac.TimetableViewSet, "timetable")

router.register("applications", st.ApplicationViewSet, "application")
router.register("students", st.StudentViewSet, "student")
router.register("enrollments", st.EnrollmentViewSet, "enrollment")
router.register("documents", st.DocumentViewSet, "document")
router.register("registration-periods", reg.PeriodViewSet, "registration-period")
router.register("registration-duties", reg.DutyViewSet, "registration-duty")

router.register("assessment-types", ass.AssessmentTypeViewSet, "assessment-type")
router.register("sheets", ass.SheetViewSet, "sheet")
router.register("corrections", ass.CorrectionViewSet, "correction")
router.register("exams", ass.ExamSlotViewSet, "exam")
router.register("promotion-rules", ass.PromotionRuleViewSet, "promotion-rule")

router.register("fee-heads", fin.FeeHeadViewSet, "fee-head")
router.register("fee-plans", fin.FeePlanViewSet, "fee-plan")
router.register("discounts", fin.DiscountViewSet, "discount")
router.register("adjustments", fin.AdjustmentViewSet, "adjustment")
router.register("invoices", fin.InvoiceViewSet, "invoice")
router.register("payments", fin.PaymentViewSet, "payment")
router.register("ledger-categories", fin.CategoryViewSet, "ledger-category")
router.register("ledger", fin.EntryViewSet, "ledger")

router.register("enquiries", life.EnquiryViewSet, "enquiry")
router.register("visitors", life.VisitorViewSet, "visitor")
router.register("calls", life.CallLogViewSet, "call")
router.register("post", life.PostItemViewSet, "post")
router.register("books", life.BookViewSet, "book")
router.register("loans", life.LoanViewSet, "loan")
router.register("homework", life.HomeworkViewSet, "homework")
router.register("materials", life.MaterialViewSet, "material")
router.register("notices", life.NoticeViewSet, "notice")
router.register("events", life.EventViewSet, "event")

for prefix, view in {
    "areas": net.AreaViewSet, "schools": net.SchoolViewSet, "offices": net.OfficeViewSet, "public-exams": net.PublicExamViewSet,
    "student-categories": st.StudentCategoryViewSet, "houses": st.HouseViewSet,
    "departments": hr.DepartmentViewSet, "designations": hr.DesignationViewSet, "leave-types": hr.LeaveTypeViewSet, "tax-bands": hr.TaxBandViewSet,
    "staff": hr.StaffViewSet, "teachers": teach.TeacherViewSet, "leave": hr.LeaveViewSet, "payroll": hr.PayrollViewSet,
    "vehicles": ops.VehicleViewSet, "routes": ops.RouteViewSet, "stops": ops.StopViewSet, "riders": ops.RiderViewSet,
    "hostels": ops.HostelViewSet, "rooms": ops.RoomViewSet, "stays": ops.StayViewSet,
    "item-categories": ops.ItemCategoryViewSet, "stores": ops.StoreViewSet, "suppliers": ops.SupplierViewSet, "items": ops.ItemViewSet,
    "stock-in": ops.StockInViewSet, "stock-out": ops.StockOutViewSet, "incident-types": ops.IncidentTypeViewSet, "incidents": ops.IncidentViewSet,
    "complaints": ops.ComplaintViewSet, "alumni": ops.AlumnusViewSet, "certificate-templates": ops.CertificateTemplateViewSet, "certificates": ops.CertificateViewSet,
    "questions": learn.QuestionViewSet, "online-exams": learn.OnlineExamViewSet, "topics": learn.TopicViewSet, "live-classes": learn.LiveClassViewSet,
    "courses": learn.CourseViewSet, "course-lessons": learn.CourseLessonViewSet,
    "tasks": con.TaskViewSet, "messages": con.OutMessageViewSet, "web-pages": con.WebPageViewSet, "web-posts": con.WebPostViewSet,
    "approvals": paper.ApprovalViewSet,
}.items():
    router.register(prefix, view, f"more-{prefix}")

urlpatterns = [
    path("auth/csrf", acc.csrf),
    path("auth/login", acc.LoginView.as_view()),
    path("auth/logout", acc.logout_view),
    path("auth/me", acc.me),
    path("auth/password", acc.change_password),
    path("dashboard", acc.dashboard),
    path("public/options", st.public_options),
    path("public/apply", st.PublicApplyView.as_view()),
    path("school", ac.SchoolView.as_view()),
    path("school/logo", net.school_logo),
    path("school/fill", net.fill_year),
    path("network", net.overview),
    path("network/options", net.options),
    path("candidates", net.CandidatesView.as_view()),
    path("candidates/<int:pk>", net.candidate),
    path("exam-path/<int:pk>", net.exam_path),
    path("public/schools", net.public_schools),
    path("public/logo/<int:pk>", net.public_logo),
    path("attendance", att.AttendanceView.as_view()),
    path("attendance/summary", att.summary),
    path("results/section", ass.section_results),
    path("results/section/publish", ass.publish_section),
    path("results/section/comments", ass.section_comments),
    path("results/section/export", ass.export_section),
    path("results/student/<int:pk>", ass.student_results),
    path("promotion", ass.promotion_board),
    path("promotion/calculate", ass.promotion_calculate),
    path("promotion/decide", ass.promotion_decide),
    path("promotion/approve", ass.promotion_approve),
    path("promotion/apply", ass.promotion_apply),
    path("report-cards/section", ass.report_cards_section),
    path("report-cards/<int:enrollment_id>", ass.report_card),
    path("transcripts/<int:student_id>", ass.transcript),
    path("portal/children", st.portal_children),
    path("fees/student/<int:pk>", fin.student_account),
    path("fees/receipt/<int:pk>", fin.receipt),
    path("finance/report", fin.report),
    path("lookup/students", life.student_lookup),
    path("lookup/staff", life.staff_lookup),
    path("attendance/scan", att.scan),
    path("staff-attendance", hr.StaffAttendanceView.as_view()),
    path("payslips", hr.my_payslips),
    path("payslips/<int:pk>", hr.payslip_pdf),
    path("behaviour-totals", ops.behaviour_totals),
    path("id-cards", ops.id_cards),
    path("admit-cards", ops.admit_cards),
    path("syllabus-status", learn.syllabus_status),
    path("chat", con.chat),
    path("backup", con.backup),
    path("registration", reg.desk),
    path("ai", ai.settings_view),
    path("ai/message", ai.message),
    path("ai/platform", ai.platform),
    path("ai/comments", ai.comments),
    path("ai/questions", ai.questions),
    path("ai/website", ai.website),
    path("journey/<int:pk>", way.journey),
    path("year-steps", way.year_steps),
    path("website", site.design),
    path("website/publish", site.publish),
    path("website/switch", site.switch),
    path("sms-sender", con.sender_settings),
    path("sms-sender/test", con.sender_test),
    path("message-rules", con.message_rules),
    path("papers", paper.papers),
    path("papers/<slug:kind>", paper.paper),
    path("approval-steps", paper.steps),
    path("reports", rep.report_list),
    path("reports/<slug:key>", rep.report_run),
    path("public/site", site.public_site),
    path("public/page/<slug:slug>", site.public_page),
    path("public/image/<int:pk>", site.public_image),
    *router.urls,
]
