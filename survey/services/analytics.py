"""Numbers shown on the analytics page."""
import math

from django.utils.translation import get_language, gettext as _

from survey.models import (
    Answer, LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion, RatingQuestion, SectionHeader,
    TextQuestion,
)
from .export import get_survey_export_data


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


def get_question_analytics(question):
    """
    Calculate and return analytics data for a single question.
    """
    # One answer per respondent and question, so counting answers counts respondents.
    unique_respondents = sum(n for value, n in question.answer_counts() if value not in (None, ''))

    data = {
        'question': question,
        'type': type(question).__name__,
        'total_question_answers': unique_respondents 
    }
    
    # Polymorphic handling - optimization: use 'question' directly if it's already the child instance
    # (Django Polymorphic handles this if QuerySet was polymorphic, otherwise check type)
    
    if isinstance(question, MultiChoiceQuestion):
        data['distribution'] = question.get_answer_distribution()
        data['chart_type'] = 'bar'
        
    elif isinstance(question, LikertQuestion):
        data.update(question.get_statistic())
        data['distribution'] = question.get_rating_distribution()
        data['chart_type'] = 'bar'
        
    elif isinstance(question, RatingQuestion):
        data.update(question.get_statistic())
        data['distribution'] = question.get_rating_distribution()
        data['average'] = question.get_average_rating()
        data['chart_type'] = 'bar'
        
    elif isinstance(question, RankQuestion):
        data['distribution'] = question.get_average_ranks()
        data['chart_type'] = 'bar'
        
    elif isinstance(question, TextQuestion):
        answers = Answer.objects.filter(question=question).exclude(answer_data='').order_by('-response__created_at')
        data['latest_texts'] = list(answers.values_list('answer_data', 'response__created_at')[:8])

    elif isinstance(question, MatrixQuestion):
        # Override total_question_answers for MatrixQuestion to exclude empty submissions
        # (Matrix answers are saved as dicts with empty strings, so generic exclude fails)
        valid_responses_count = sum(
            n for value, n in question.answer_counts() if isinstance(value, dict) and any(value.values()))
        data['total_question_answers'] = valid_responses_count

        distribution = question.get_matrix_distribution()
        stats = question.get_row_statistics()
        
        # Calculate respondents count per row
        # This assumes distribution[row] has counts for each column
        # total for row = sum(cols.values())
        
        rows_data = []
        for row, cols in distribution.items():
            row_stat = stats.get(row, {'mean': 0, 'median': 0, 'interpretation': 'N/A', 't_test': 0})
            row_respondents = sum(cols.values())
            
            rows_data.append({
                'label': row,
                'cols': cols,
                'mean': row_stat['mean'],
                'median': row_stat['median'],
                'interpretation': row_stat.get('interpretation', 'N/A'),
                't_stat': row_stat.get('t_stat', 0),
                'total_responses': row_respondents
            })

        data['matrix_rows'] = rows_data
        data['columns'] = question.columns
        data['chart_type'] = 'stacked-bar'
        
    return data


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


def get_correlation_table(survey, questions_id=None, split_count=1):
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
    starts = range(0, len(columns), size)
    return [
        {
            "columns": [name for _code, name, _vector in columns[left:left + size]],
            "rows": [
                {"label": columns[i][1], "cells": [cell(i, j) for j in range(left, min(left + size, len(columns)))]}
                for i in range(top, min(top + size, len(columns)))
            ],
        }
        for top in starts for left in starts
    ], legend
