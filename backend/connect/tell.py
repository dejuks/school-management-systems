"""One place that tells parents something: in the app, by SMS and by email, as the school chose for each event."""
import re
import uuid

from accounts.api import notify
from students.access import family_users
from students.models import StudentGuardian

from . import phone
from .models import MessageRule, OutMessage, SmsSender, Told

# key: label, when it is sent, days (default, label), what "everyone" means, SMS by default, text
EVENTS = {
    "registered": ("Student registered", "As soon as the student is registered.", None, "", False, "{school}: {student} is registered in {class}. Student number {number}."),
    "attendance": ("Daily attendance", "When the teacher saves attendance, or the ID card is scanned.", None, "Also tell parents of students who are present, every day", True, "{school}: {student} was {status} on {date}."),
    "fee_new": ("New fee to pay", "When a fee is billed.", None, "", False, "{school}: {fee} for {student}, {amount} Birr. Please pay before {date}."),
    "fee_due": ("Fee reminder before the last day", "Once, this many days before the last day to pay.", (7, "Days before"), "", True, "{school}: {amount} Birr for {student} must be paid before {date}."),
    "fee_late": ("Fee not paid in time", "After the last day to pay, and again after this many days. 0 sends it only once.", (7, "Repeat after days"), "", True, "{school}: {amount} Birr for {student} is not paid yet. The last day was {date}."),
    "payment": ("Payment received", "When the accountant saves a payment.", None, "", False, "{school}: we received {amount} Birr for {student}. Receipt {number}."),
    "exam": ("Examination timetable", "Once, this many days before the first exam.", (3, "Days before"), "", True, "{school}: {exam} of {student} starts on {date}. {list}"),
    "results": ("Semester results", "When the principal publishes the results.", None, "", True, "{school}: {term} result of {student}: average {average}, rank {rank}."),
    "promotion": ("Yearly result", "When the principal approves the yearly result.", None, "", True, "{school}: yearly result of {student}: {result}."),
    "meeting": ("Meetings and events", "When the date is added to the calendar, and again this many days before.", (1, "Days before"), "", True, "{school}: {title}, {date}. {note}"),
    "notice": ("Notice board", "When a notice for families is written.", None, "", False, "{school}: {title}. {note}"),
    "homework": ("Homework", "When a teacher gives homework.", None, "", False, "{school}: homework for {student}, {title}. Ready before {date}."),
    "behaviour": ("Behaviour", "When a behaviour record is shared with the family.", None, "", False, "{school}: {student}, {title}."),
}


def default_rule(event):
    spec = EVENTS[event]
    return MessageRule(event=event, app=True, sms=spec[4], days=spec[2] and spec[2][0], text="")


def rules():
    saved = {r.event: r for r in MessageRule.objects.all()}
    return {event: saved.get(event) or default_rule(event) for event in EVENTS}


def fill(text, values):
    """Puts the values in. Unknown names stay out, so a typing mistake never stops a message."""
    filled = re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), "") or ""), text)
    return re.sub(r"\s+", " ", filled).strip()


def parts(text):
    """How many SMS the network counts: 160 Latin letters, or 70 Amharic letters; less when a message is split."""
    one, more = (160, 153) if text.isascii() else (70, 67)
    return 1 if len(text) <= one else -(-len(text) // more)


class Teller:
    def __init__(self, user=None):
        from django.conf import settings

        from academics.models import School

        self.user, self.rules, self.batch = user, rules(), uuid.uuid4().hex
        self.sender = SmsSender.objects.first()
        self.sms, self.email = phone.ready(self.sender), bool(settings.EMAIL_HOST)
        self.school = School.get().name

    def _once(self, key):
        return not key or Told.objects.get_or_create(key=key)[1]

    def _queue(self, event, people, title, values):
        """people: [(name, phone, email)]"""
        rule, rows = self.rules[event], {}
        text = fill(rule.text or EVENTS[event][5], {"school": self.school, **values})[:600]
        for name, number, email in people:
            if rule.sms and self.sms and (to := phone.number(number)):
                rows["sms", to] = name
            if rule.email and self.email and email:
                rows["email", email] = name
        OutMessage.objects.bulk_create([
            OutMessage(batch=self.batch, event=event, channel=channel, name=name[:160], to=to, subject=title[:160] if channel == "email" else "", text=text, sent_by=self.user)
            for (channel, to), name in rows.items()
        ])

    def family(self, event, student, title, body="", link="", /, once="", student_too=True, **values):
        """Tells the family of one student."""
        rule = self.rules[event]
        if not (rule.app or rule.sms or rule.email) or not self._once(once):
            return False
        if rule.app:
            notify([u for u in family_users(student) if student_too or u.pk != student.user_id], title, body, link)
        if (rule.sms and self.sms) or (rule.email and self.email):
            links = list(student.guardian_links.filter(portal_access=True).select_related("guardian"))
            if not (self.sender and self.sender.both_parents):
                reach = [l for l in links if phone.number(l.guardian.phone)]
                links = (reach or links)[:1]
            self._queue(event, [(l.guardian.full_name, l.guardian.phone, l.guardian.email) for l in links], title,
                        {"student": student.first_name, "name": student.full_name, **values, **({"class": values["klass"]} if "klass" in values else {})})
        return True

    def families(self, event, enrollments, title, body="", link="", /, once="", **values):
        """The same words for many families. A parent of three children gets them once."""
        rule = self.rules[event]
        if not self._once(once):
            return
        links = list(StudentGuardian.objects.filter(portal_access=True, student__in=enrollments.values("student")).select_related("guardian__user", "student__user"))
        if rule.app:
            notify([l.guardian.user for l in links] + [l.student.user for l in links], title, body, link)
        if rule.sms or rule.email:
            if not (self.sender and self.sender.both_parents):
                first = {}
                for l in links:
                    if phone.number(l.guardian.phone):
                        first.setdefault(l.student_id, l)
                links = first.values()
            self._queue(event, [(l.guardian.full_name, l.guardian.phone, l.guardian.email) for l in links], title, values)
