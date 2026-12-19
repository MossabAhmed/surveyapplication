from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from survey.models import Response, Survey
from survey.services.dashboard import attach_sparklines, get_dashboard_surveys, get_responses_overview
from survey.services.export import readable
from survey.services.live import live_version
from survey.services.responses import decorate_page, describe_answer, describe_response, format_duration
from .dashboard import _restore_or_save_list_state


@login_required
def Responses(request, page_number=1):
    """Main responses view showing all surveys with response counts and filters"""
    request.live_version = live_version(request.user)  # before the data: nothing is missed
    restored = _restore_or_save_list_state(request, 'responses_last_state', 'Responses', 'Responses_Page', page_number)
    if restored:
        return restored

    context = get_dashboard_surveys(request.user, request.GET, page_number)
    attach_sparklines(context['page'].object_list)
    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/Responses/survey_table.html', context)

    # Surveys with responses, the latest answered first (not affected by the filters)
    context['recent_surveys'] = attach_sparklines(
        Survey.objects.filter(created_by=request.user)
        .annotate(responses_count=Count('responses'), last_response=Max('responses__created_at'))
        .filter(responses_count__gt=0).order_by('-last_response')[:4])
    context['overview'] = get_responses_overview(request.user)
    return render(request, 'Responses.html', context)


@login_required
def SurveyResponseDetail(request, uuid):
    """The responses of one survey: a list of people, or a table of every answer."""
    request.live_version = live_version(request.user, uuid)  # before the data: nothing is missed
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    view_mode = 'overview' if request.GET.get('view') == 'overview' else 'individual'

    responses = (
        Response.objects.filter(survey=survey).select_related('respondent')
        .prefetch_related('answers', 'respondent__socialaccount_set').order_by('-created_at', '-id'))
    page = Paginator(responses, 20).get_page(request.GET.get('page', 1))
    questions = decorate_page(page, survey)

    context = {
        'survey': survey,
        'hub_tab': 'responses',
        'view_mode': view_mode,
        'page': page,
        'elided_page_range': page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1),
        'list_params': {'view': view_mode},
        'total_responses': page.paginator.count,
    }
    if view_mode == 'overview':
        context['questions'] = questions
        for response in page.object_list:
            values = {a.question_id: a.answer_data for a in response.answers.all()}
            response.cells = [
                {'question': q, 'answer': describe_answer(q, values.get(q.pk)), 'text': readable(values.get(q.pk))}
                for q in questions]

    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/SurveyResponseDetail/response_tabs.html', context)

    duration = responses.aggregate(n=Avg('duration_seconds'))['n']
    context['avg_time'] = format_duration(duration)
    context['last_response'] = page.paginator.object_list.first()
    context['week'] = responses.filter(created_at__gte=timezone.now() - timedelta(days=7)).count()
    return render(request, 'SurveyResponseDetail.html', context)


@login_required
def GetResponseDetail(request, response_id):
    """One response, for the side panel."""
    response = get_object_or_404(
        Response.objects.select_related('survey', 'respondent').prefetch_related('answers'),
        id=response_id, survey__created_by=request.user)
    return render(request, 'partials/SurveyResponseDetail/response_panel.html', describe_response(response))
