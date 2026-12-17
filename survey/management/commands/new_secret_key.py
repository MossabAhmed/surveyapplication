from django.core.management.base import BaseCommand
from django.core.management.utils import get_random_secret_key


class Command(BaseCommand):
    help = "Print a new random value for SECRET_KEY."
    requires_system_checks = []

    def handle(self, *args, **options):
        # Letters and digits only: safe in a .env file and in any control panel.
        self.stdout.write("".join(c if c.isalnum() else "x" for c in get_random_secret_key()))
