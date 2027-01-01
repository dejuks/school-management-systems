"""Transport, hostel, inventory, behaviour, complaints, alumni and certificates."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from accounts.tenancy import SchoolOwned
from django.db.models import Q

from academics.models import AcademicYear
from hr.models import Named
from students.models import Student

USER = settings.AUTH_USER_MODEL


def money(**kwargs):
    return models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0"))], **kwargs)


# ---------- Transport ----------


class Vehicle(SchoolOwned):
    plate = models.CharField(max_length=20)
    model = models.CharField(max_length=80, blank=True)
    seats = models.PositiveSmallIntegerField(default=30)
    driver = models.CharField(max_length=120)
    driver_phone = models.CharField(max_length=20, blank=True)
    licence = models.CharField(max_length=40, blank=True)
    inspection_until = models.DateField(null=True, blank=True)
    insurance_until = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "plate"], name="school_vehicle_plate")]
        ordering = ["plate"]

    def __str__(self):
        return self.plate


class Route(Named):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True)
    fare = money(default=0, help_text="Birr per month, for information. Bill it with a fee plan.")


class Stop(SchoolOwned):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=100)
    pickup = models.TimeField()
    drop = models.TimeField()

    class Meta:
        ordering = ["route__name", "pickup"]

    def __str__(self):
        return f"{self.route}: {self.name}"


class Rider(SchoolOwned):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="ride")
    stop = models.ForeignKey(Stop, on_delete=models.PROTECT, related_name="riders")

    class Meta:
        ordering = ["stop__route__name", "stop__pickup"]


# ---------- Hostel ----------


class Hostel(Named):
    kind = models.CharField(max_length=6, default="girls", choices=[("girls", "Girls"), ("boys", "Boys"), ("mixed", "Mixed")])
    warden = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=200, blank=True)


class Room(SchoolOwned):
    hostel = models.ForeignKey(Hostel, on_delete=models.PROTECT, related_name="rooms")
    number = models.CharField(max_length=20)
    type = models.CharField(max_length=60, blank=True)
    beds = models.PositiveSmallIntegerField(default=4)
    cost = money(default=0, help_text="Birr per bed")

    class Meta:
        ordering = ["hostel__name", "number"]
        constraints = [models.UniqueConstraint(fields=["hostel", "number"], name="uniq_room")]

    def __str__(self):
        return f"{self.hostel}, room {self.number}"


class Stay(SchoolOwned):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="stays")
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="stays")
    start = models.DateField()
    end = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["end", "room__hostel__name", "room__number"]
        constraints = [models.UniqueConstraint(fields=["student"], condition=Q(end=None), name="one_room_per_student")]


# ---------- Inventory ----------


class ItemCategory(Named):
    pass


class Store(Named):
    keeper = models.CharField(max_length=120, blank=True)


class Supplier(Named):
    phone = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=200, blank=True)


class Item(Named):
    category = models.ForeignKey(ItemCategory, on_delete=models.PROTECT)
    unit = models.CharField(max_length=20, default="piece")
    low_level = models.PositiveIntegerField(default=0, help_text="Warn when the stock falls to this number")


class StockIn(SchoolOwned):
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="receipts")
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price = money(default=0, help_text="Birr for one unit")
    date = models.DateField()

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.item}: {self.quantity}"


class StockOut(SchoolOwned):
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="issues")
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    staff = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="issued_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    date = models.DateField()
    return_by = models.DateField(null=True, blank=True)
    returned_on = models.DateField(null=True, blank=True, editable=False)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.item}: {self.quantity}"


# ---------- Behaviour and complaints ----------


class IncidentType(Named):
    points = models.SmallIntegerField(default=0, help_text="Positive for good behaviour, negative for bad")


class Incident(SchoolOwned):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="incidents")
    type = models.ForeignKey(IncidentType, on_delete=models.PROTECT)
    date = models.DateField()
    note = models.CharField(max_length=300, blank=True)
    action = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", editable=False)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.student}: {self.type}"


class Complaint(SchoolOwned):
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20, blank=True)
    about = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    date = models.DateField()
    assigned_to = models.CharField(max_length=120, blank=True)
    action = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="open", choices=[("open", "Open"), ("solved", "Solved")])

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.about


# ---------- Alumni ----------


class Alumnus(SchoolOwned):
    student = models.OneToOneField(Student, on_delete=models.PROTECT, related_name="alumnus")
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    occupation = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["student__first_name"]


# ---------- Certificates ----------


class CertificateTemplate(Named):
    title = models.CharField(max_length=120)
    text = models.TextField()
    signature_left = models.CharField(max_length=60, default="Registrar")
    signature_right = models.CharField(max_length=60, default="Principal")


class Certificate(SchoolOwned):
    """Register of issued certificates. The text is kept as it was printed."""

    number = models.CharField(max_length=20)
    template = models.ForeignKey(CertificateTemplate, on_delete=models.PROTECT)
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="certificates")
    text = models.TextField()
    issued_on = models.DateField()
    issued_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "number"], name="school_certificate_number")]
        ordering = ["-id"]

    def __str__(self):
        return self.number
