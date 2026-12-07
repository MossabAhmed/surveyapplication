import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    """Schema hardening: non-null uuid, unique answer per question, useful
    index, response duration tracking, one-response-per-respondent option and
    removal of two unused MultiChoice columns."""

    dependencies = [
        ("survey", "0045_data_cleanup_before_constraints"),
    ]

    operations = [
        migrations.AlterField(
            model_name="survey",
            name="uuid",
            field=models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AddField(
            model_name="survey",
            name="limit_one_response",
            field=models.BooleanField(default=False, verbose_name="Limit to One Response per Respondent"),
        ),
        migrations.AddField(
            model_name="response",
            name="duration_seconds",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.RemoveField(model_name="multichoicequestion", name="show_as_dropdown"),
        migrations.RemoveField(model_name="multichoicequestion", name="show_as_rank_Question"),
        migrations.AddIndex(
            model_name="response",
            index=models.Index(fields=["survey", "-created_at"], name="response_survey_created_idx"),
        ),
        migrations.AddConstraint(
            model_name="answer",
            constraint=models.UniqueConstraint(
                fields=("response", "question"), name="uniq_answer_per_response_question"
            ),
        ),
    ]
