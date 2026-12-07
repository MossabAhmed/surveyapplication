"""Server-side parsing and validation of a respondent's submitted answers.

The browser UI already validates most of this, but the server must never trust
the client: values are checked against the question definition (options, rows,
columns, rating range, text length ...) and nothing is stored unless the whole
submission is valid.
"""
import logging
from dataclasses import dataclass, field

from django.utils.translation import gettext as _

from .models import (
    LikertQuestion,
    MatrixQuestion,
    MultiChoiceQuestion,
    RankQuestion,
    RatingQuestion,
    SectionHeader,
    TextQuestion,
)

logger = logging.getLogger(__name__)

# Upper bound for free-text answers when the author did not set max_length.
DEFAULT_MAX_TEXT_LENGTH = 10000


@dataclass
class SubmissionResult:
    answers: list = field(default_factory=list)   # [(question, answer_data), ...]
    errors: list = field(default_factory=list)    # human readable messages

    @property
    def is_valid(self):
        return not self.errors


class _Invalid(Exception):
    """The submitted value is not acceptable for this question."""


class _Missing(Exception):
    """A required question was left unanswered."""


def _unique(values):
    seen, result = set(), []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _clean_values(post, key):
    return [v.strip() for v in post.getlist(key) if v and v.strip()]


def _parse_multi_choice(question, post):
    values = _unique(_clean_values(post, f'question_{question.position}'))
    if not values:
        return ''
    if any(v not in question.options for v in values):
        raise _Invalid
    if not question.allow_multiple:
        if len(values) != 1:
            raise _Invalid
        return values[0]
    if len(values) < (question.the_minimum_number_of_options_to_be_selected or 0):
        raise _Invalid
    # Same storage shape as before: a single selection is a plain string.
    return values if len(values) > 1 else values[0]


def _parse_likert(question, post):
    values = _clean_values(post, f'question_{question.position}')
    if not values:
        return ''
    if len(values) != 1 or values[0] not in question.options:
        raise _Invalid
    return values[0]


def _parse_rating(question, post):
    values = _clean_values(post, f'question_{question.position}')
    if not values:
        return ''
    if len(values) != 1:
        raise _Invalid
    try:
        number = int(values[0])
    except ValueError:
        raise _Invalid
    if not question.range_min <= number <= question.range_max:
        raise _Invalid
    return str(number)


def _parse_matrix(question, post):
    answer = {}
    for index, row_label in enumerate(question.rows, start=1):
        value = (post.get(f'{row_label}_row{index}') or '').strip()
        if value and value not in question.columns:
            raise _Invalid
        answer[row_label] = value
    if question.required and not all(answer.values()):
        raise _Missing
    return answer


def _parse_rank(question, post):
    values = _clean_values(post, f'question_{question.position}')
    if not values:
        return ''
    # The UI only submits a ranking once every option has been ranked.
    if len(values) != len(set(values)) or set(values) != set(question.options):
        raise _Invalid
    # First (best) item receives the highest score: same convention as before.
    return {value: str(rank) for rank, value in enumerate(values[::-1], start=1)}


def _parse_text(question, post):
    value = (post.get(f'question_{question.position}') or '').strip()
    if not value:
        return ''
    if question.min_length and len(value) < question.min_length:
        raise _Invalid
    if len(value) > (question.max_length or DEFAULT_MAX_TEXT_LENGTH):
        raise _Invalid
    return value


_PARSERS = (
    (MultiChoiceQuestion, _parse_multi_choice),
    (LikertQuestion, _parse_likert),
    (RatingQuestion, _parse_rating),
    (MatrixQuestion, _parse_matrix),
    (RankQuestion, _parse_rank),
    (TextQuestion, _parse_text),
)


def parse_submission(questions, post):
    """Validate ``post`` against ``questions`` and return a SubmissionResult."""
    result = SubmissionResult()

    for question in questions:
        if isinstance(question, SectionHeader):
            continue

        parser = next((fn for model, fn in _PARSERS if isinstance(question, model)), None)
        if parser is None:
            logger.warning("No submission parser for question type %s", type(question).__name__)
            continue

        try:
            data = parser(question, post)
            if question.required and not data:
                raise _Missing
        except _Missing:
            result.errors.append(_('The question "%(label)s" is required.') % {'label': question.label})
            continue
        except _Invalid:
            result.errors.append(_('The answer to "%(label)s" is not valid.') % {'label': question.label})
            continue

        result.answers.append((question, data))

    return result
