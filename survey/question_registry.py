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
from django.utils.translation import gettext_lazy as _

from . import forms, models


@dataclass(frozen=True)
class QuestionTypeSpec:
    model: type
    form: type
    icon: str          # Font Awesome class shown in the editor
    description: str   # One line shown in the "add question" dialog

    @property
    def name(self):
        return self.model.NAME

    @property
    def type_key(self):
        return self.model.type_key

    @property
    def english_name(self):
        return self.model.ENGLISH_NAME


EDITOR_CARD_TEMPLATE = "partials/builder/question_card.html"


QUESTION_TYPES = [
    QuestionTypeSpec(models.MultiChoiceQuestion, forms.MultiChoiceQuestionForm,
                     "fa-list-check", _("Select one or more options from a predefined list.")),
    QuestionTypeSpec(models.LikertQuestion, forms.LikertQuestionForm,
                     "fa-face-smile", _("Measure agreement or feelings on a detailed scale.")),
    QuestionTypeSpec(models.MatrixQuestion, forms.MatrixQuestionForm,
                     "fa-table-cells", _("Evaluate multiple items using the same set of column choices.")),
    QuestionTypeSpec(models.RatingQuestion, forms.RatingQuestionForm,
                     "fa-star", _("Rate items using stars, numbers, or other icons.")),
    QuestionTypeSpec(models.RankQuestion, forms.RankQuestionForm,
                     "fa-arrow-down-wide-short", _("Rank items in order of preference.")),
    QuestionTypeSpec(models.TextQuestion, forms.TextQuestionForm,
                     "fa-pen", _("Allow respondents to enter open-ended text answers.")),
    QuestionTypeSpec(models.SectionHeader, forms.SectionHeaderForm,
                     "fa-heading", _("Add a header to organize your survey logic or sections.")),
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
