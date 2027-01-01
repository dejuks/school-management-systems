"""The work of the messenger program: sends waiting messages and makes the daily reminders. See manage.py messenger."""
import datetime
import logging
import time
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from academics.models import School
from accounts.api import audit
from accounts.tenancy import in_school
from students.models import Enrollment

from . import phone
from .models import OutMessage, SmsSender
from .tell import Teller

log = logging.getLogger("esms.messenger")


# ---------- Reminders ----------


def bill_due_plans(today):
    """Monthly fees whose day has come, also for students who joined later."""
    from finance import services
    from finance.models import FeePlan

    for plan in FeePlan.objects.filter(kind="monthly", bill_on__lte=today, last_day__gte=today, optional=False).exclude(year__status="closed").select_related("year"):
        with transaction.atomic():
            students = services.eligible(plan)
            if not plan.lines.exists() or not students.exists():
                continue
            made = services.bill(plan, students, not_before=today)
            teller = Teller()
            for invoice in made:
                services.tell_new(teller, invoice)
            audit(None, "fees_bill", plan, after={"invoices": len(made), "amount": sum(i.balance for i in made)}, summary=f"{plan}, billed automatically")


def remind_fees(today):
    from finance.models import Invoice

    teller = Teller()
    before, again = teller.rules["fee_due"].days, teller.rules["fee_late"].days or 0
    soon, late = {}, {}
    open_invoices = Invoice.objects.filter(cancelled=False, balance__gt=0, enrollment__status="active").select_related("enrollment__student__user").order_by("due_date")
    for i in open_invoices.filter(due_date__gte=today, due_date__lte=today + datetime.timedelta(before or 0)):
        soon.setdefault((i.enrollment.student, i.due_date), []).append(i)
    for i in open_invoices.filter(due_date__lt=today):
        late.setdefault(i.enrollment.student, []).append(i)
    for (student, due), rows in soon.items():
        amount = sum((i.balance for i in rows), Decimal(0))
        with transaction.atomic():
            teller.family("fee_due", student, f"Fee for {student.first_name}: {amount} Birr before {due:%d %b %Y}", ", ".join(i.plan.name for i in rows), f"/family/{student.pk}?tab=fees",
                          once=f"fee_due:{student.pk}:{due}", amount=amount, date=f"{due:%d/%m/%Y}")
    for student, rows in late.items():
        amount, due = sum((i.balance for i in rows), Decimal(0)), rows[0].due_date
        turn = (today - due).days // again if again else 0
        with transaction.atomic():
            teller.family("fee_late", student, f"Overdue fees for {student.first_name}: {amount} Birr", f"The last day was {due:%d %b %Y}. Please pay at the finance office.", f"/family/{student.pk}?tab=fees",
                          once=f"fee_late:{student.pk}:{due}:{turn}", student_too=False, amount=amount, date=f"{due:%d/%m/%Y}")


def remind_exams(today):
    from assessment.models import ExamSlot

    teller = Teller()
    last = today + datetime.timedelta(teller.rules["exam"].days or 0)
    rounds = {}
    for slot in ExamSlot.objects.filter(date__gte=today, term__year__status="active").select_related("assignment__curriculum__subject", "assignment__section").order_by("date", "start"):
        rounds.setdefault((slot.assignment.section, slot.term_id, slot.name), []).append(slot)
    for (section, term, name), slots in rounds.items():
        # A round that already started was announced before its first day.
        if slots[0].date > last or ExamSlot.objects.filter(assignment__section=section, term_id=term, name=name, date__lt=today).exists():
            continue
        words = ", ".join(f"{s.assignment.curriculum.subject.name} {s.date:%d/%m} {s.start:%H:%M}" for s in slots)
        for e in Enrollment.objects.filter(section=section, status="active").select_related("student__user"):
            with transaction.atomic():
                teller.family("exam", e.student, f"{name} starts on {slots[0].date:%d %b %Y}", words, "/exams", once=f"exam:{e.pk}:{term}:{name}"[:120],
                              exam=name, date=f"{slots[0].date:%d/%m/%Y}", list=words[:300], klass=str(section))


def remind_events(today):
    from campuslife.models import Event

    teller = Teller()
    days = teller.rules["meeting"].days
    if not days:
        return
    for event in Event.objects.filter(start__gt=today, start__lte=today + datetime.timedelta(days)).exclude(audience="staff"):
        with transaction.atomic():
            tell_event(teller, event, f"event:{event.pk}:{event.start}")


def tell_event(teller, event, once=""):
    when = f"{event.start:%d/%m/%Y}" + (f" to {event.end:%d/%m/%Y}" if event.end != event.start else "")
    teller.families("meeting", Enrollment.objects.filter(status="active", year__status="active"), f"{event.title}, {when}", event.note, "/calendar", once=once, title=event.title, date=when, note=event.note)


def daily(today=None):
    today = today or timezone.localdate()
    for job in (bill_due_plans, remind_fees, remind_exams, remind_events):
        try:
            job(today)
        except Exception:  # one job must not stop the others
            log.exception("%s failed", job.__name__)


# ---------- Sending ----------


def expire(now):
    """An old message is worse than none. One that was interrupted is not sent again, because it may have gone out."""
    OutMessage.objects.filter(status="queued", at__lt=now - datetime.timedelta(hours=24)).update(status="failed", error="Not sent within a day, so it was dropped.")
    OutMessage.objects.filter(status="sending", at__lt=now - datetime.timedelta(minutes=10)).update(status="failed", error="Interrupted while sending. It may have arrived.")


def claim(message):
    return OutMessage.objects.filter(pk=message.pk, status="queued").update(status="sending") == 1


def finish(message, status, error="", remote_id=""):
    OutMessage.objects.filter(pk=message.pk).update(status=status, error=error[:300], remote_id=remote_id, sent_at=None if status in ("queued", "failed") else timezone.now())


def send_emails(limit=10):
    for message in OutMessage.objects.filter(channel="email", status="queued").order_by("id")[:limit]:
        if claim(message):
            try:
                send_mail(message.subject, message.text, settings.DEFAULT_FROM_EMAIL, [message.to])
                finish(message, "sent")
            except Exception as error:
                finish(message, "failed", str(error))


def send_sms(sender):
    """Sends one SMS. Returns the seconds to wait before the next one."""
    now = timezone.now()
    if not phone.ready(sender) or (sender.retry_at and sender.retry_at > now):
        return 5
    waiting = OutMessage.objects.filter(channel="sms", status="queued")
    tests = waiting.filter(event="test")  # a test does not wait for the morning
    if not sender.from_hour <= timezone.localtime(now).hour < sender.to_hour:
        waiting = tests
    message = tests.order_by("id").first() or waiting.order_by("id").first()
    if not message:
        return 2
    sent_today = OutMessage.objects.filter(channel="sms", sent_at__date=timezone.localdate()).count()
    if sent_today >= sender.daily_limit:
        SmsSender.objects.filter(pk=sender.pk).update(error=f"Today's limit of {sender.daily_limit} SMS is reached. The rest waits for tomorrow.")
        return 60
    if not claim(message):
        return 0
    try:
        status, remote_id = phone.send(sender, message.to, message.text)
        finish(message, status, remote_id=remote_id)
        SmsSender.objects.filter(pk=sender.pk).update(error="", retry_at=None)
    except phone.Refused as error:
        finish(message, "failed", str(error))
    except (phone.Unreachable, ValueError) as error:
        finish(message, "queued")
        SmsSender.objects.filter(pk=sender.pk).update(error=str(error)[:300], retry_at=now + datetime.timedelta(seconds=60))
    return max(1, sender.pause)


def ask_phone(sender, limit=5):
    """Learns what became of the messages the phone took."""
    day = timezone.now() - datetime.timedelta(hours=24)
    OutMessage.objects.filter(status="phone").filter(Q(remote_id="") | Q(sent_at__lt=day)).update(status="sent")
    if not phone.ready(sender) or sender.way == "provider":
        return
    for message in OutMessage.objects.filter(status="phone").order_by("?")[:limit]:
        try:
            status, reason = phone.state(sender, message.remote_id)
        except (phone.Unreachable, phone.Refused, ValueError):
            return
        if status:
            OutMessage.objects.filter(pk=message.pk).update(status=status, error=reason if status == "failed" else "")


class Messenger:
    """Runs for every school in turn. Only one copy should run."""

    def __init__(self):
        self.next_sms, self.next_daily, self.next_check = {}, {}, {}

    def turn(self):
        for school in School.objects.filter(active=True):
            try:
                with in_school(school):
                    self.school(school)
            except Exception:
                log.exception("Messages of %s", school)

    def school(self, school):
        clock = time.monotonic()
        sender, _ = SmsSender.objects.get_or_create(defaults={"way": "provider" if settings.SMS_URL else "off"})
        if clock >= self.next_check.get(school.pk, 0):
            self.next_check[school.pk] = clock + 20
            SmsSender.objects.filter(pk=sender.pk).update(last_seen=timezone.now())
            expire(timezone.now())
            ask_phone(sender)
        if clock >= self.next_daily.get(school.pk, 0):
            self.next_daily[school.pk] = clock + 600
            daily()
        send_emails()
        if clock >= self.next_sms.get(school.pk, 0):
            self.next_sms[school.pk] = clock + send_sms(sender)
