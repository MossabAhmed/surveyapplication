"""One response, described in a way that a template can draw."""
from django.db.models import Q
from django.utils.translation import gettext as _

from survey.models import (
    LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion, RatingQuestion, SectionHeader, TextQuestion,
)
from .scales import scale_steps


def is_answered(value):
    if isinstance(value, dict):
        return any(v not in (None, "") for v in value.values())
    return value not in (None, "", [])


def format_duration(seconds):
    if seconds is None:
        return ""
    minutes, rest = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def describe_answer(question, value):
    """The pieces needed to draw one answer, or None when it was skipped."""
    if not is_answered(value):
        return None

    if isinstance(question, MultiChoiceQuestion):
        chosen = [str(v) for v in value] if isinstance(value, list) else [str(value)]
        options = [{"text": o, "chosen": o in chosen} for o in question.options]
        # Options renamed or removed after the answer was given are still shown.
        options += [{"text": c, "chosen": True} for c in chosen if c not in question.options]
        return {"options": options}

    if isinstance(question, LikertQuestion):
        steps = [{**step, "chosen": step["text"] == str(value)} for step in scale_steps(question.options)]
        return {"steps": steps, "text": str(value)}

    if isinstance(question, RatingQuestion):
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            return {"text": str(value)}
        return {"number": number, "max": question.range_max,
                "marks": [n <= number for n in range(question.range_min, question.range_max + 1)]}

    if isinstance(question, MatrixQuestion) and isinstance(value, dict):
        steps = {step["text"]: step for step in scale_steps(question.columns)}
        rows = []
        for index, row in enumerate(question.rows, start=1):
            picked = value.get(row) or value.get(f"{row}_row{index}") or ""
            rows.append({"label": row, "value": picked, "color": steps.get(picked, {}).get("color", "var(--scale-middle)")})
        return {"rows": rows}

    if isinstance(question, RankQuestion) and isinstance(value, dict):
        def weight(item):
            try:
                return int(item[1])
            except (TypeError, ValueError):
                return 0
        return {"ranked": [name for name, _score in sorted(value.items(), key=weight, reverse=True)]}

    return {"text": str(value)}


def describe_response(response):
    """Everything the side panel shows for one response."""
    questions = list(response.survey.questions.all().order_by("position"))
    values = {answer.question_id: answer.answer_data for answer in response.answers.all()}
    items, number, answered = [], 0, 0
    for question in questions:
        if isinstance(question, SectionHeader):
            items.append({"section": question.label})
            continue
        number += 1
        answer = describe_answer(question, values.get(question.pk))
        answered += answer is not None
        items.append({"question": question, "number": number, "answer": answer})

    others = response.survey.responses
    same, later, earlier = Q(created_at=response.created_at), Q(created_at__gt=response.created_at), Q(created_at__lt=response.created_at)
    return {
        "response": response,
        "items": items,
        "answered": answered,
        "question_total": number,
        "answered_percent": round(answered * 100 / number) if number else 0,
        "duration": format_duration(response.duration_seconds),
        "number": others.filter(earlier | same & Q(id__lte=response.pk)).count(),
        "total": others.count(),
        "newer": others.filter(later | same & Q(id__gt=response.pk)).order_by("created_at", "id").first(),
        "older": others.filter(earlier | same & Q(id__lt=response.pk)).order_by("-created_at", "-id").first(),
    }


def decorate_page(page, survey):
    """Add to every response of a page: its number, how much was answered and a quote."""
    questions = [q for q in survey.questions.all() if not isinstance(q, SectionHeader)]
    texts = [q.pk for q in questions if isinstance(q, TextQuestion)]
    for index, response in enumerate(page.object_list):
        values = {a.question_id: a.answer_data for a in response.answers.all()}
        response.number = page.paginator.count - page.start_index() - index + 1
        response.answered = sum(is_answered(values.get(q.pk)) for q in questions)
        response.answered_percent = round(response.answered * 100 / len(questions)) if questions else 0
        response.duration = format_duration(response.duration_seconds)
        response.quote = next((str(values[pk]) for pk in texts if is_answered(values.get(pk))), "")
    return questions


def person_name(response):
    if not response.respondent:
        return _("Anonymous")
    return response.respondent.get_full_name() or response.respondent.username
