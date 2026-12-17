"""Helpers for the survey editor: publishing rules and formset data."""
import re

from django.http import QueryDict

from survey.models import Answer, LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion


def check_survey_structure(items):
    """
    Shared publish-time validation used by create / edit / toggle-status.

    ``items`` is an iterable of ``(is_section, label)`` tuples in display order.
    Returns one of: None (publishable), 'no_questions', 'empty_section', 'duplicates'.
    """
    items = list(items)
    has_questions = any(not is_section for is_section, _label in items)
    if not has_questions:
        return 'no_questions'

    active_section = False
    section_has_questions = False
    for is_section, _label in items:
        if is_section:
            if active_section and not section_has_questions:
                return 'empty_section'
            active_section = True
            section_has_questions = False
        else:
            section_has_questions = True
    if active_section and not section_has_questions:
        return 'empty_section'

    labels = [(label or '').strip().lower() for is_section, label in items if not is_section and label]
    if len(labels) != len(set(labels)):
        return 'duplicates'
    return None


def count_orphaned_answers(survey):
    """
    Number of stored answers whose value no longer exists in the question's
    current options / rows / columns (e.g. after an option was renamed or
    removed on a survey that already has responses).
    """
    orphaned = 0
    for question in survey.questions.all():
        if isinstance(question, (MultiChoiceQuestion, LikertQuestion, RankQuestion)):
            valid = set(question.options)
        elif isinstance(question, MatrixQuestion):
            valid = set(question.columns)
        else:
            continue

        for answer in Answer.objects.filter(question=question):
            data = answer.answer_data
            if isinstance(data, list):
                values = data
            elif isinstance(data, dict):
                values = list(data.values()) if isinstance(question, MatrixQuestion) else list(data.keys())
            elif data in (None, ''):
                continue
            else:
                values = [data]
            values = [v for v in values if v not in (None, '')]
            if any(v not in valid for v in values):
                orphaned += 1
    return orphaned


_FIELD_RE = re.compile(r"questions-(\d+)-(.+)")


def prepare_builder_data(post, survey=None, client_keys=None):
    """
    Turn what the editor posted into data a Django formset accepts.

    The editor keeps the index a card was created with, whatever happens next:
    cards move, disappear, and get an id once autosaved. Django expects
    consecutive indexes with the already saved questions first, so forms are
    regrouped here. Returns ``(data, original_indexes)`` where
    ``original_indexes[i]`` is the editor's index of form ``i``.

    ``client_keys`` maps the random key of a new card to the id it was saved
    under, so that a save whose reply got lost is not stored twice.
    """
    from django.contrib.contenttypes.models import ContentType

    from survey.question_registry import resolve_question_type

    client_keys = client_keys or {}
    data, groups = QueryDict(mutable=True), {}
    for key, values in post.lists():
        match = _FIELD_RE.fullmatch(key)
        if match:
            groups.setdefault(int(match[1]), {})[match[2]] = values[-1]
        elif not key.startswith("questions-"):
            data.setlist(key, values)

    existing_ids = set(survey.questions.values_list("pk", flat=True)) if survey and survey.pk else set()
    saved, new = [], []
    for index in sorted(groups):
        fields = groups[index]
        pk = fields.get("id") or client_keys.get(fields.get("client_key")) or ""
        if str(pk).isdigit() and int(pk) in existing_ids:
            existing_ids.discard(int(pk))
            fields["id"] = str(pk)
            saved.append((index, fields))
            continue
        # Unsaved card, or a question removed meanwhile (undo, another tab): create it.
        spec = resolve_question_type(fields.get("question_type"))
        if spec is None or fields.get("DELETE", "") not in ("", "False", "false"):
            continue
        fields["id"] = ""
        fields["polymorphic_ctype"] = str(ContentType.objects.get_for_model(spec.model).pk)
        new.append((index, fields))

    ordered = saved + new
    for i, (_index, fields) in enumerate(ordered):
        for name, value in fields.items():
            data[f"questions-{i}-{name}"] = value
    data["questions-TOTAL_FORMS"] = str(len(ordered))
    data["questions-INITIAL_FORMS"] = str(len(saved))
    return data, [index for index, _fields in ordered]
