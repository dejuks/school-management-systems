"""Keeps people out of what is sent: phone numbers, emails, long numbers and full names become marks, and come back in the answer."""
import re

from accounts.models import User
from students.models import Guardian, Student

NUMBERS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s().-]{6,}\d")


def known_names():
    """Two names together, such as Hana Girma, of everybody in the school."""
    found = set()
    for first, father in Student.objects.values_list("first_name", "father_name"):
        found.add(f"{first} {father}")
    for full in Guardian.objects.values_list("full_name", flat=True):
        found.add(" ".join(full.split()[:2]))
    for first, last in User.objects.values_list("first_name", "last_name"):
        found.add(f"{first} {last}")
    return {n.strip() for n in found if len(n.split()) >= 2}


class Cover:
    def __init__(self):
        self.marks = {}

    def _mark(self, kind, text):
        for mark, old in self.marks.items():
            if old == text:
                return mark
        mark = f"[{kind}{len(self.marks) + 1}]"
        self.marks[mark] = text
        return mark

    def hide(self, text):
        # A date such as 12/01/2027 or 2019-04-23 stays, because the message needs it.
        text = NUMBERS.sub(lambda m: m.group() if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", m.group().strip()) else self._mark("CONTACT", m.group()), text)
        lowered = text.lower()
        for name in sorted((n for n in known_names() if n.lower() in lowered), key=len, reverse=True):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", lambda m: self._mark("NAME", m.group()), text, flags=re.IGNORECASE)
        return text

    def show(self, text):
        for mark, old in self.marks.items():
            text = text.replace(mark, old)
        return text

    def lost(self, text):
        return [old for mark, old in self.marks.items() if mark not in text]
