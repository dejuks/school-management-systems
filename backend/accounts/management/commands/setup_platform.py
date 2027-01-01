"""Creates the account above all schools and a first list of places. Safe to run twice.

    python manage.py setup_platform

Use it once on a new installation, and once after the update from the single-school version.
"""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Role, User
from accounts.tenancy import in_school
from network.models import Area
from network.views import new_account

# The Oromia region announced six sub-cities and 19 woredas for Adama. Check the names and numbers, then correct them on screen.
ADAMA = {"Abba Gada": 4, "Boku": 3, "Bole": 3, "Dabe": 3, "Dembela": 3, "Lugo": 3}
EAST_SHEWA = ["Adama Zuria", "Boset", "Fentale", "Lume"]


class Command(BaseCommand):
    help = __doc__

    @transaction.atomic
    def handle(self, *args, **options):
        from .setup_demo import DEMO_PASSWORD

        if not Area.objects.exists():
            region = Area.objects.create(kind="region", name="Oromia")
            city = Area.objects.create(kind="city", name="Adama", parent=region)
            number = 0
            for name, count in ADAMA.items():
                sub = Area.objects.create(kind="subcity", name=name, parent=city)
                for _ in range(count):
                    number += 1
                    Area.objects.create(kind="woreda", name=f"Woreda {number:02d}", parent=sub)
            zone = Area.objects.create(kind="zone", name="East Shewa", parent=region)
            for name in EAST_SHEWA:
                Area.objects.create(kind="woreda", name=name, parent=zone)
            self.stdout.write("Added the places: Oromia, Adama city and East Shewa zone.")
        if User.all_schools.filter(role_links__role=Role.PLATFORM).exists():
            self.stdout.write("The platform administrator is already here. Nothing was changed.")
            return
        with in_school(None):
            user, password = new_account("superadmin", "Platform", "Administrator", Role.PLATFORM)
        if settings.DEBUG and User.all_schools.filter(username="alemitu").exists():  # the demo: one password for everything
            password = DEMO_PASSWORD
            user.set_password(password)
            user.must_change_password = False
            user.save()
        self.stdout.write(f"Platform administrator: superadmin, password: {password}")
