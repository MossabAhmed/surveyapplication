from django.contrib.auth.decorators import login_required
from django.db.models import Avg
from django.shortcuts import get_object_or_404, render

from survey.models import Survey
from survey.services.analytics import (
    get_correlation_table, get_highlights, get_question_analytics, get_timeline,
    organize_survey_sections,
)
from survey.services.export import column_names
from survey.services.live import live_version
from survey.services.responses import format_duration


@login_required
def SurveyAnalytics(request, uuid):
    """The report of a survey; with htmx, only the questions of the chosen section."""
    request.live_version = live_version(request.user, uuid)  # before the data: nothing is missed
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    sections = organize_survey_sections(survey)
    selected = request.GET.get('section', 'all')
    shown = [section for section in sections if section['id'] == selected] or sections
    if len(shown) == len(sections):
        selected = 'all'
    number = 0
    for section in sections:
        for question in section['questions']:
            number += 1
            question.number = number

    total = survey.response_count
    context = {
        'survey': survey,
        'hub_tab': 'analytics',
        'analytics_data': [get_question_analytics(q) for section in shown for q in section['questions']],
        'total_responses': total,
        'sections': sections,
        'selected_section': selected,
    }
    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/SurveyAnalytics/questions.html', context)

    everything = (context['analytics_data'] if selected == 'all' else
                  [get_question_analytics(q) for section in sections for q in section['questions']])
    context.update({
        'highlights': get_highlights(everything, total),
        'timeline': get_timeline(survey),
        'completion_rate': round(survey.get_completion_rate()) if survey.view_count else None,
        'avg_time': format_duration(survey.responses.aggregate(n=Avg('duration_seconds'))['n']),
        # Texts have no number to compare.
        'comparable': [q for section in sections for q in section['questions'] if q.type_key != 'text'],
    })
    for question in context['comparable']:
        question.column_total = len(column_names(question, 'numeric'))
    return render(request, 'SurveyAnalytics.html', context)


@login_required
def correlation_table(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    questions_id = [pk for pk in request.GET.getlist('correlation_question') if pk.isdigit()]
    split_count = request.GET.get('split', 1)

    charts, legend = get_correlation_table(survey, questions_id, split_count=split_count, for_print='print' in request.GET) if questions_id else ([], [])
    return render(request, 'partials/SurveyAnalytics/correlation_table.html', {
        'charts': charts, 'legend': legend, 'survey': survey, 'asked': True})
