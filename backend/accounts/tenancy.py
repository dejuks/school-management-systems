"""Keeps the schools apart.

Every record belongs to a school. The middleware notes which school the visitor belongs to, and each query on a
SchoolOwned model is then limited to that school by the model itself, so a view cannot forget it.

Three states:
    UNSET     no web request (commands, tests, background work): nothing is filtered
    None      a request without a school (the city office, the sign-in page): school records are empty
    a number  a request inside one school
Use `Model.all_schools` for the few places that count across schools.
"""
from contextvars import ContextVar
from contextlib import contextmanager

from django.contrib.auth.models import UserManager
from django.db import connection, models
from django.urls import get_resolver

UNSET = object()
_current = ContextVar("school", default=UNSET)


def current():
    return _current.get()


@contextmanager
def in_school(school):
    """Work inside one school (an object, an id, None or UNSET)."""
    token = _current.set(getattr(school, "pk", school))
    try:
        yield
    finally:
        _current.reset(token)


def current_school_id():
    """The school a new record gets. Outside a request it is the only school there is, never a guess between two."""
    now = current()
    if now is not UNSET:
        return now
    with connection.cursor() as cursor:  # plain SQL: migrations use this before the model is complete
        if "academics_school" not in connection.introspection.table_names(cursor):
            return None
        cursor.execute("SELECT id FROM academics_school ORDER BY id LIMIT 2")
        rows = cursor.fetchall()
    return rows[0][0] if len(rows) == 1 else None


class ScopedQuerySet(models.QuerySet):
    """Adds the school filter once, also to querysets written at class level before any request exists."""

    _limited = UNSET  # the school this query is already limited to

    def _clone(self):
        copy = super()._clone()
        copy._limited = self._limited
        return copy

    def _chain(self):
        return self.limited(super()._chain())

    @staticmethod
    def limited(qs):
        now = current()
        if now is UNSET or qs._limited == now or qs.query.is_sliced or qs.query.combinator:
            return qs
        # A query limited to another school is limited again, so it finds nothing instead of leaking.
        qs._limited = now
        return qs.none() if now is None else qs.filter(school=now)


class ScopedManager(models.Manager.from_queryset(ScopedQuerySet)):
    def get_queryset(self):
        return ScopedQuerySet.limited(super().get_queryset())


class ScopedUserManager(UserManager.from_queryset(ScopedQuerySet)):
    use_in_migrations = False

    def get_queryset(self):
        return ScopedQuerySet.limited(super().get_queryset())


class SchoolOwned(models.Model):
    school = models.ForeignKey("academics.School", on_delete=models.PROTECT, default=current_school_id, editable=False, related_name="+")

    objects = ScopedManager()
    all_schools = models.Manager()

    class Meta:
        abstract = True


class SchoolMiddleware:
    """Works out the school of each request."""

    def __init__(self, get_response):
        self.get_response = get_response
        # Load all views now, outside any request. Loaded during the first visit, their queries would belong to that visitor's school.
        with in_school(UNSET):
            get_resolver().url_patterns

    def __call__(self, request):
        from academics.models import School

        with in_school(UNSET):
            user = request.user
            school = user.school_id if user.is_authenticated else None
            if request.path.startswith("/api/public/"):
                code = request.GET.get("school", "").strip()
                open_schools = School.objects.filter(active=True)
                if code:
                    school = open_schools.filter(code__iexact=code).values_list("pk", flat=True).first()
                elif school is None:
                    only = list(open_schools.values_list("pk", flat=True)[:2])
                    school = only[0] if len(only) == 1 else None
        with in_school(school):
            return self.get_response(request)
