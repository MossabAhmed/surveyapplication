from django.db import migrations


def rename_duplicates(apps, schema_editor):
    """The next migration makes titles unique per user: number the repeated ones."""
    Survey = apps.get_model("survey", "Survey")
    seen = {}
    for survey in Survey.objects.order_by("created_by_id", "id").only("id", "title", "created_by_id"):
        titles = seen.setdefault(survey.created_by_id, set())
        title, counter = survey.title, 1
        while title.lower() in titles or (counter > 1 and Survey.objects.filter(
                created_by_id=survey.created_by_id, title__iexact=title).exists()):
            counter += 1
            suffix = f" ({counter})"
            title = survey.title[:100 - len(suffix)] + suffix
        titles.add(title.lower())
        if title != survey.title:
            Survey.objects.filter(pk=survey.pk).update(title=title)


class Migration(migrations.Migration):
    dependencies = [("survey", "0047_survey_presentation")]
    operations = [migrations.RunPython(rename_duplicates, migrations.RunPython.noop)]
