from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.platypus import Spacer, Table, TableStyle

from academics.models import School
from assessment.pdf import GRID, SHADE, WIDTH, P, _build, facts, heading, signatures
from config.ethiopian import format_date

from .services import unused


def birr(value):
    return f"{value:,.2f}"


def response(payment):
    school = School.get()
    story = heading(school, "Payment receipt" if not payment.reversed else "Reversed receipt (not valid)")
    story.append(facts([
        ("Receipt number", payment.receipt_no, "Date", format_date(payment.paid_on, school.calendar)),
        ("Student", payment.student.full_name, "Student number", payment.student.student_no),
        ("Paid by", payment.payer, "Method", payment.get_method_display()),
        ("Received by", payment.received_by.display_name, "Reference", payment.reference),
    ]))
    rows = [[P("For", "head"), P("Invoice", "head"), P("Birr", "headc")]]
    for a in payment.allocations.all():
        rows.append([P(a.invoice.plan.name), P(a.invoice.number), P(birr(a.amount), "num")])
    rest = unused(payment)
    if rest > 0:
        rows.append([P("Kept as credit for the next invoice"), "", P(birr(rest), "num")])
    rows.append([P("Total received", "bold"), "", P(birr(payment.amount), "numb")])
    table = Table(rows, colWidths=[WIDTH * 0.5, WIDTH * 0.3, WIDTH * 0.2])
    table.setStyle(TableStyle([*GRID, ("BACKGROUND", (0, -1), (-1, -1), SHADE)]))
    story += [Spacer(1, 8), table]
    if payment.reversed:
        story += [Spacer(1, 6), P(f"Reversed: {payment.reversal_reason}", "bold")]
    story += signatures("Cashier", "Payer")
    result = HttpResponse(_build(story, payment.receipt_no), content_type="application/pdf")
    result["Content-Disposition"] = f'inline; filename="{payment.receipt_no}.pdf"'
    return result
