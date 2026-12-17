from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Everything to run after uploading a new version: migrations, site address, static files, clean-up."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False)
        call_command("bootstrap_deployment")
        call_command("collectstatic", interactive=False, verbosity=0)
        call_command("clearsessions")
        self.stdout.write(self.style.SUCCESS("Ready. Restart (reload) the web app to use the new version."))
