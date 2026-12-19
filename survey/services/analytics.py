"""Numbers shown on the analytics page."""
import math
import re
from collections import Counter
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import ExtractHour, ExtractWeekDay, TruncDate
from django.utils import timezone
from django.utils.dates import WEEKDAYS
from django.utils.translation import get_language, gettext as _

from survey.models import (
    Answer, LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion, RatingQuestion, SectionHeader,
    TextQuestion,
)
from .export import get_survey_export_data
from .responses import is_answered
from .scales import scale_color, scale_direction, scale_steps


def organize_survey_sections(survey):
    """
    Organize survey questions into sections based on SectionHeader questions.
    Returns a list of section dictionaries.
    """
    all_questions = survey.questions.all().order_by('position')
    sections = []
    # Create a default "General" or first section
    current_section = {'id': 'initial', 'label': _("Introduction"), 'questions': []}
    sections.append(current_section)
    
    for q in all_questions:
        if isinstance(q, SectionHeader):
            # Start a new section
            current_section = {'id': str(q.id), 'label': q.label, 'questions': []}
            sections.append(current_section)
        else:
            # Add to current section
            current_section['questions'].append(q)
            
    # Remove empty initial section if the first question is a SectionHeader
    if not sections[0]['questions'] and len(sections) > 1:
        sections.pop(0)
    
    return sections


def _percent(part, whole):
    return round(part * 100 / whole) if whole else 0


def _position(value, low, high):
    """Where a mean stands on its scale, 0 to 100."""
    return round((value - low) * 100 / (high - low)) if high > low else 0


OPTION_TONES = ("teal", "coral", "violet", "sun", "sky", "rose")


def get_question_analytics(question):
    """Everything one card of the report shows."""
    data = {
        'question': question,
        'type': question.type_key,
        'total_question_answers': sum(n for value, n in question.answer_counts() if is_answered(value)),
    }
    total = data['total_question_answers']

    if isinstance(question, MultiChoiceQuestion):
        counts = question.get_answer_distribution()
        few = len(counts) <= len(OPTION_TONES)  # beyond that, colours stop telling options apart
        bars = [
            {'label': option, 'count': n, 'percent': _percent(n, total), 'tone': OPTION_TONES[i] if few else 'sky'}
            for i, (option, n) in enumerate(counts.items())]
        data['bars'] = sorted(bars, key=lambda bar: -bar['count'])
        data['donut'] = bars if few and not question.allow_multiple and total else None

    elif isinstance(question, LikertQuestion):
        data.update(question.get_statistic())
        counts = question.get_rating_distribution()
        data['bars'] = [
            {**step, 'label': step['text'], 'count': counts[step['text']], 'percent': _percent(counts[step['text']], total)}
            for step in scale_steps(question.options)]
        data['scale_max'] = len(question.options)
        data['direction'] = scale_direction(question.options)
        if total:
            data['score'] = _position(data['mean'], 1, len(question.options))

    elif isinstance(question, RatingQuestion):
        data.update(question.get_statistic())
        counts = question.get_rating_distribution()
        top = max(counts.values(), default=0)
        data['columns'] = [
            {'label': value, 'count': n, 'percent': _percent(n, total), 'height': _percent(n, top),
             'color': scale_color(value - question.range_min, len(counts))}
            for value, n in counts.items()]
        data['scale_max'] = question.range_max
        data['direction'] = 1
        if total:
            data['score'] = _position(data['mean'], question.range_min, question.range_max)
        if total and (question.range_min, question.range_max) == (0, 10):
            promoters = sum(n for value, n in counts.items() if value >= 9)
            detractors = sum(n for value, n in counts.items() if value <= 6)
            data['nps'] = {
                'score': round((promoters - detractors) * 100 / total),
                'promoters': _percent(promoters, total), 'detractors': _percent(detractors, total),
                'passives': _percent(total - promoters - detractors, total)}

    elif isinstance(question, RankQuestion):
        ranks = question.get_average_ranks()
        best = len(question.options)
        data['bars'] = [
            {'label': option, 'average': average, 'percent': _percent(average, best)} for option, average in ranks.items()]
        data['scale_max'] = best

    elif isinstance(question, TextQuestion):
        answers = Answer.objects.filter(question=question).exclude(answer_data='').order_by('-response__created_at')
        data['latest_texts'] = list(answers.values_list('answer_data', 'response__created_at', 'response_id')[:6])
        data['words'] = _frequent_words(answers.values_list('answer_data', flat=True)[:1000])

    elif isinstance(question, MatrixQuestion):
        statistics = question.get_row_statistics()
        steps = scale_steps(question.columns)
        data['direction'] = scale_direction(question.columns)
        data['steps'] = steps
        data['scale_max'] = len(question.columns)
        data['rows'] = []
        for label, counts in question.get_matrix_distribution().items():
            n = sum(counts.values())
            data['rows'].append({
                'label': label, 'total': n, **statistics[label],
                'score': _position(statistics[label]['mean'], 1, len(question.columns)) if n else None,
                'parts': [{**step, 'count': counts[step['text']], 'percent': _percent(counts[step['text']], n)} for step in steps],
            })
    return data


COMMON_WORDS = set("""
من في على إلى الى عن مع هذا هذه ذلك التي الذي كان كانت يكون هو هي هم أن ان إن لا ما لم لن قد كل بعض أو او ثم حتى لكن بل
جدا جداً أكثر اكثر بعد قبل عند غير أنا انا نحن لي لكم لنا به بها له لها فيه فيها منه منها كما أي اي هل نعم يوجد توجد
the and for was with that this are you your not but have has had very they them our from would could should there their what
which were been all can more than when will just about also any some its it's is it in on of to a an my me we i so be as at or if
""".split())


def _frequent_words(texts, limit=14):
    """The words found in the most answers, with a size from 1 to 4 for the display."""
    counts = Counter()
    for text in texts:
        words = set(re.findall(r"[^\W\d_]{3,24}", str(text).lower()))
        counts.update(words - COMMON_WORDS)
    words = [(word, n) for word, n in counts.most_common(limit) if n > 1]
    top = words[0][1] if words else 1
    return [{'text': word, 'count': n, 'size': 1 + round(3 * n / top)} for word, n in words]


def get_timeline(survey):
    """When the answers arrived: per day since the first one, and by day of the week and time."""
    responses = survey.responses.order_by()
    per_day = dict(responses.annotate(day=TruncDate('created_at')).values_list('day').annotate(n=Count('id')))
    if not per_day:
        return None
    today = timezone.localdate()
    first = max(min(per_day), today - timedelta(days=364))
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]

    slots = {}  # (weekday from Saturday, 4-hour slot) -> answers
    rows = responses.annotate(w=ExtractWeekDay('created_at'), h=ExtractHour('created_at')).values_list('w', 'h').annotate(n=Count('id'))
    for weekday, hour, n in rows:
        key = (weekday % 7, hour // 4)  # Django: Sunday is 1, Saturday is 7
        slots[key] = slots.get(key, 0) + n
    top = max(slots.values())
    busiest = max(slots, key=slots.get)
    names = [WEEKDAYS[(i + 5) % 7] for i in range(7)]  # WEEKDAYS starts on Monday

    month = timedelta(days=30)
    recent = sum(n for day, n in per_day.items() if day > today - month)
    previous = sum(n for day, n in per_day.items() if today - 2 * month < day <= today - month)
    return {
        'days': [{'date': day.isoformat(), 'n': per_day.get(day, 0)} for day in days],
        'week': [
            {'name': names[w], 'cells': [
                {'count': slots.get((w, s), 0), 'share': _percent(slots.get((w, s), 0), top), 'from': s * 4, 'to': s * 4 + 4}
                for s in range(6)]} for w in range(7)],
        'busiest': {'day': names[busiest[0]], 'from': busiest[1] * 4, 'to': busiest[1] * 4 + 4},
        'recent': recent,
        'change': round((recent - previous) * 100 / previous) if previous else None,
    }


def get_highlights(analytics, total_responses):
    """Up to four findings worth reading first. Scales whose good end is unknown are left out."""
    scored = []
    for data in analytics:
        if data.get('direction') and data.get('score') is not None:
            score = data['score'] if data['direction'] > 0 else 100 - data['score']
            scored.append((score, data['question'].label, data['question'].pk))
        for row in data.get('rows', []):
            if data['direction'] and row['score'] is not None:
                score = row['score'] if data['direction'] > 0 else 100 - row['score']
                scored.append((score, f"{data['question'].label}: {row['label']}", data['question'].pk))
    found = []
    if scored:
        best = max(scored)
        found.append({'tone': 'teal', 'icon': 'fa-arrow-trend-up', 'title': _("Strongest point"), 'value': best[0], 'label': best[1], 'pk': best[2]})
        worst = min(scored)
        if worst[0] < best[0]:
            found.append({'tone': 'coral', 'icon': 'fa-arrow-trend-down', 'title': _("Needs attention"), 'value': worst[0], 'label': worst[1], 'pk': worst[2]})
    choices = [(d['bars'][0]['percent'], d) for d in analytics if d['type'] == 'multi_choice' and d['bars'] and d['total_question_answers']]
    if choices:
        share, data = max(choices, key=lambda item: item[0])
        found.append({'tone': 'violet', 'icon': 'fa-check-double', 'title': _("Most agreed choice"), 'value': share,
                      'label': f"{data['bars'][0]['label']} ({data['question'].label})", 'pk': data['question'].pk})
    skipped = [(100 - _percent(d['total_question_answers'], total_responses), d['question']) for d in analytics]
    if skipped and total_responses:
        share, question = max(skipped, key=lambda item: item[0])
        if share >= 5:
            found.append({'tone': 'sun', 'icon': 'fa-forward', 'title': _("Most skipped question"), 'value': share, 'label': question.label, 'pk': question.pk})
    return found


_sumprod = getattr(math, "sumprod", lambda a, b: sum(x * y for x, y in zip(a, b)))


def _to_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _unit_vector(values):
    """Centre and scale a column so that a dot product gives Pearson's r (None if constant)."""
    mean = math.fsum(values) / len(values)
    centred = [v - mean for v in values]
    norm = math.sqrt(_sumprod(centred, centred))
    return [v / norm for v in centred] if norm > 1e-12 else None


PRINT_COLUMNS = 10  # what fits on a portrait page and stays readable


def get_correlation_table(survey, questions_id=None, split_count=1, for_print=False):
    """
    Pearson correlation between the numeric form of the answers.

    Returns ``(blocks, legend)``. A block is a piece of the matrix ready to be
    drawn as a heatmap: ``{"columns": [...], "rows": [{"label", "cells"}]}``.
    Unanswered cells count as 0; constant columns correlate at 0.
    """
    head, rows, questions = get_survey_export_data(survey, format_type="numeric", questions_id=questions_id)
    if not rows or len(head) < 2:
        return [], []

    prefix = "س" if (get_language() or "").startswith("ar") else "Q"
    names, legend = [], []
    for number, question in enumerate(questions, start=1):
        code = f"{prefix}{number}"
        if isinstance(question, MatrixQuestion):
            parts = [f"{row} - {col}" for row in question.rows for col in question.columns]
        elif isinstance(question, (LikertQuestion, MultiChoiceQuestion, RankQuestion)):
            parts = question.options
        else:
            parts = [None]
        names += [(code, f"{code} [{part}]" if part is not None else code) for part in parts]
        legend.append({"code": code, "label": question.label})

    # The first two columns are the respondent and the date.
    columns = []
    for position, (code, name) in enumerate(names, start=2):
        values = [_to_number(row[position]) if position < len(row) else None for row in rows]
        if any(v is not None for v in values):  # text questions have no number at all
            columns.append((code, name, _unit_vector([v or 0.0 for v in values])))
    plotted = {code for code, _name, _vector in columns}
    legend = [item for item in legend if item["code"] in plotted]
    if len(columns) < 2:
        return [], []

    def cell(i, j):
        a, b = columns[i][2], columns[j][2]
        value = _sumprod(a, b) if a and b else 0.0
        value = max(-1.0, min(1.0, value))
        return {"value": f"{value + 0.0:.2f}".replace("-0.00", "0.00"),
                "sign": "pos" if value >= 0 else "neg",
                "strength": round(abs(value) * 100)}

    try:
        split_count = min(4, max(1, int(split_count)))
    except (TypeError, ValueError):
        split_count = 1
    if len(columns) // split_count < 2:
        split_count = 1
    size = math.ceil(len(columns) / split_count)
    tall = size
    if for_print:  # slices of the table, each with all the rows
        # slices of equal width rather than a last one of a single column
        size, tall = math.ceil(len(columns) / math.ceil(len(columns) / PRINT_COLUMNS)), len(columns)
    starts = range(0, len(columns), size)
    return [
        {
            "columns": [name for _code, name, _vector in columns[left:left + size]],
            "rows": [
                {"label": columns[i][1], "cells": [cell(i, j) for j in range(left, min(left + size, len(columns)))]}
                for i in range(top, min(top + tall, len(columns)))
            ],
        }
        for top in range(0, len(columns), tall) for left in starts
    ], legend
