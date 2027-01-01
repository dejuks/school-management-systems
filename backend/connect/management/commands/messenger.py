import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from connect.jobs import Messenger


class Command(BaseCommand):
    help = "Sends waiting SMS and email, bills monthly fees and makes the reminders. Keep it running next to the server."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="One turn, for a scheduler")

    def handle(self, *args, once=False, **options):
        messenger = Messenger()
        self.stdout.write("Messenger is running. Keep this window open. Messages and reminders go out from here.")
        while True:
            close_old_connections()
            messenger.turn()
            if once:
                return
            time.sleep(1)
