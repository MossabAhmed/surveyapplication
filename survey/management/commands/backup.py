import gzip
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand
from django.utils import timezone

# Rebuilt by "migrate", or worthless after a restore.
EXCLUDED = {"contenttypes.contenttype", "auth.permission", "sessions.session", "admin.logentry"}


def all_objects():
    for model in serializers.sort_dependencies([(config, None) for config in apps.get_app_configs()]):
        if model._meta.label_lower in EXCLUDED or model._meta.proxy or not model._meta.managed:
            continue
        queryset = model._default_manager.order_by(model._meta.pk.name)
        # "dumpdata" loses the common part of the questions: ask for the plain rows.
        if hasattr(queryset, "non_polymorphic"):
            queryset = queryset.non_polymorphic()
        yield from queryset.iterator()


class Command(BaseCommand):
    help = "Save every account, survey and answer to a .json.gz file. Restore it with: manage.py loaddata FILE"

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=str(settings.BASE_DIR / "backups"))
        parser.add_argument("--keep", type=int, default=14, help="How many backups to keep (default 14).")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"backup-{timezone.now():%Y%m%d-%H%M%S}.json.gz"
        with gzip.open(target, "wt", encoding="utf-8") as output:
            serializers.serialize("json", all_objects(), use_natural_foreign_keys=True, stream=output)
        for old in sorted(folder.glob("backup-*.json.gz"))[:-max(1, options["keep"])]:
            old.unlink()
        self.stdout.write(self.style.SUCCESS(f"Saved {target}"))
