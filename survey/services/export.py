"""Tabular export of the answers (CSV / ZIP / data grid)."""
from django.utils import timezone
from django.utils.translation import gettext as _

from survey.models import (
    LikertQuestion, MatrixQuestion, MultiChoiceQuestion, RankQuestion, Response, SectionHeader,
)


def base_header():
    return [_("Respondent"), _("Submitted At")]


def readable(value):
    """One answer as text, whatever its type; empty string when there is none."""
    if isinstance(value, list):
        return " | ".join(str(v) for v in value)
    if isinstance(value, dict):
        return " | ".join(f"{key}: {v}" for key, v in value.items() if v not in (None, ""))
    return "" if value is None else str(value)


def csv_safe(value):
    """Neutralise spreadsheet formula injection (=, +, -, @) in exported cells."""
    if isinstance(value, str) and value and value[0] in ('=', '+', '-', '@', '\t', '\r'):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def csv_safe_row(row):
    return [csv_safe(cell) for cell in row]


def column_names(question, format_type):
    """The columns of one question: one, or one per option in the numeric form."""
    if format_type == "numeric":
        if isinstance(question, (LikertQuestion, MultiChoiceQuestion, RankQuestion)):
            return [f"{question.label} [{option}]" for option in question.options]
        if isinstance(question, MatrixQuestion):
            return [f"{question.label} [{row} - {col}]" for row in question.rows for col in question.columns]
    return [question.label]


def describe_columns(questions, format_type):
    """For the data grid: ``[{"name", "type", "number", "is_option"}, ...]``."""
    columns = [{"name": name, "type": "", "number": ""} for name in base_header()]
    for number, question in enumerate(questions, start=1):
        names = column_names(question, format_type)
        columns += [{"name": name, "type": question.type_key, "number": number, "is_option": len(names) > 1
                     and question.type_key != "rank"} for name in names]
    return columns


def get_header_table(survey, format_type, questions_id: list = None):
    """Helper to get headers for the table."""
    header = base_header()
    questions = survey.questions.all().order_by('position').select_related('polymorphic_ctype')
   
    # 2. Database Filter (if IDs provided)
    if questions_id:
        questions = questions.filter(id__in=questions_id)

    data_questions = [q for q in questions if not isinstance(q, SectionHeader)]

    for q in data_questions:
        header.extend(column_names(q, format_type))

    return header, data_questions


def get_survey_data_by_sections(survey, format_type='raw', responses=None):     
    """Helper to organize data by survey sections."""
    sections_struct = []
    
    # 1. Group questions by section
    current_section = {"title": _("Introduction"), "questions": []}
    sections_struct.append(current_section)
    
    all_questions = survey.questions.all().select_related('polymorphic_ctype').order_by('position')
    
    for q in all_questions:
        if isinstance(q, SectionHeader):
            current_section = {"title": q.label, "questions": []}
            sections_struct.append(current_section)
        else:
            current_section["questions"].append(q)
            
    # Remove empty sections
    sections_struct = [s for s in sections_struct if s["questions"]]
    
    # 2. Build data for each section
    if responses is None:
        responses = Response.objects.filter(survey=survey).select_related('respondent').prefetch_related('answers').order_by('-created_at', '-id')

    results = []
    
    for section in sections_struct:
        title = section['title']
        questions = section['questions']
        
        # Headers
        header = base_header()
        
        for q in questions:
            header.extend(column_names(q, format_type))

        section_rows = []
        for resp in responses:
            base_info = [
                resp.respondent.username if resp.respondent else _('Anonymous'),
                timezone.localtime(resp.created_at).strftime('%Y-%m-%d %H:%M'),
            ]
            
            answers_map = {ans.question_id: ans for ans in resp.answers.all()}
            
            row_cells = []
            for q in questions:
                ans = answers_map.get(q.id)
                val = ans.answer_data if ans else None

                if format_type == 'numeric':
                    row_data = q.get_numeric_answer(val)
                    if isinstance(row_data, list):
                        row_cells.extend(row_data)
                    else:
                        row_cells.append(row_data)     
                else:
                    row_cells.append(readable(val) or "–")

            section_rows.append(base_info + row_cells)

        results.append({
            'title': title,
            'questions': questions,
            'header': header,
            'rows': section_rows
        })
        
    return results


def get_survey_export_data(survey, format_type='raw', responses=None, questions_id: list = None):
    """Helper to generate rows for survey data export/view."""

    header, data_questions = get_header_table(survey, format_type, questions_id)
      

    # Optimized Data Fetching: Prefetch answers to avoid N+1 queries
    if responses is None:
        responses = Response.objects.filter(survey=survey).select_related('respondent').prefetch_related('answers').order_by('-created_at', '-id')
    
    rows = []
    for resp in responses:
        row = [
            resp.respondent.username if resp.respondent else _('Anonymous'),
            timezone.localtime(resp.created_at).strftime('%Y-%m-%d %H:%M'),
        ]
        
        answers_map = {ans.question_id: ans for ans in resp.answers.all()}
        
        for q in data_questions:
            ans = answers_map.get(q.id)
            val = ans.answer_data if ans else None

            if format_type == 'numeric':
                row_data = q.get_numeric_answer(val)
                if isinstance(row_data, list):
                    row.extend(row_data)
                else:
                    row.append(row_data)     
            else:
                row.append(readable(val) or "–")
        rows.append(row)        
        
    return header, rows, data_questions
