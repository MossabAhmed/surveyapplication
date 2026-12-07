"""Single source of truth that maps question types to their model, form and
partial template.

Lookups never depend on a hard-coded language: a raw value coming from the
browser can be the stable ``type_key``, the English name, or the translated
``NAME`` in ANY language listed in ``settings.LANGUAGES``. Adding a new
language therefore needs no code change here.
"""
from dataclasses import dataclass

from django.conf import settings
from django.utils import translation

from . import forms, models


@dataclass(frozen=True)
class QuestionTypeSpec:
    model: type
    form: type

    @property
    def type_key(self):
        return self.model.type_key

    @property
    def english_name(self):
        return self.model.ENGLISH_NAME

    @property
    def partial_template(self):
        return f"partials/Create_survey/Questions/{self.english_name.replace(' ', '_')}.html"


QUESTION_TYPES = [
    QuestionTypeSpec(models.MultiChoiceQuestion, forms.MultiChoiceQuestionForm),
    QuestionTypeSpec(models.LikertQuestion, forms.LikertQuestionForm),
    QuestionTypeSpec(models.MatrixQuestion, forms.MatrixQuestionForm),
    QuestionTypeSpec(models.RatingQuestion, forms.RatingQuestionForm),
    QuestionTypeSpec(models.RankQuestion, forms.RankQuestionForm),
    QuestionTypeSpec(models.TextQuestion, forms.TextQuestionForm),
    QuestionTypeSpec(models.SectionHeader, forms.SectionHeaderForm),
]


def resolve_question_type(raw_value):
    """Return the QuestionTypeSpec matching ``raw_value`` or ``None``."""
    raw_value = (raw_value or "").strip()
    if not raw_value:
        return None

    for spec in QUESTION_TYPES:
        if raw_value in (spec.type_key, spec.english_name):
            return spec

    for spec in QUESTION_TYPES:
        for lang_code, _label in settings.LANGUAGES:
            with translation.override(lang_code):
                if str(spec.model.NAME) == raw_value:
                    return spec
    return None
