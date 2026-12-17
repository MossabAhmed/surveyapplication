import django.db.models.functions.text
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("survey", "0048_rename_duplicate_titles")]
    operations = [
        migrations.AddConstraint(
            model_name="survey",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("title"), models.F("created_by"),
                name="uniq_survey_title_per_user"),
        ),
    ]
