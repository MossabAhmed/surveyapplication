import uuid

from django.db import migrations
from django.db.models import Count, Max


def backfill_survey_uuids(apps, schema_editor):
    """Surveys created before the uuid column existed may still have NULL."""
    Survey = apps.get_model("survey", "Survey")
    for survey in Survey.objects.filter(uuid__isnull=True):
        survey.uuid = uuid.uuid4()
        survey.save(update_fields=["uuid"])


def remove_duplicate_answers(apps, schema_editor):
    """Keep only the newest Answer per (response, question) so the unique
    constraint added in the next migration can be created safely."""
    Answer = apps.get_model("survey", "Answer")
    duplicates = (
        Answer.objects.values("response_id", "question_id")
        .annotate(n=Count("id"), keep=Max("id"))
        .filter(n__gt=1)
    )
    for dup in duplicates:
        Answer.objects.filter(
            response_id=dup["response_id"], question_id=dup["question_id"]
        ).exclude(id=dup["keep"]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("survey", "0044_force_cleanup_social_apps"),
    ]

    operations = [
        migrations.RunPython(backfill_survey_uuids, migrations.RunPython.noop),
        migrations.RunPython(remove_duplicate_answers, migrations.RunPython.noop),
    ]
