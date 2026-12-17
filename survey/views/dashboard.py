from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from survey.models import SectionHeader, Survey
from survey.services.builder import check_survey_structure
from survey.services.dashboard import attach_sparklines, get_activity, get_dashboard_stats, get_dashboard_surveys


@login_required
def delete_survey_confirm(request, uuid):
    """
    Renders a confirmation modal for survey deletion.
    """
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    context = {'survey': survey}
    return render(request, 'partials/Dashboard/delete_modal.html', context)


@login_required
def share_survey(request, uuid):
    """The "share" dialog: link, QR code and social buttons."""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    return render(request, 'partials/Dashboard/share_modal.html', {
        'survey': survey,
        'share_url': request.build_absolute_uri(reverse('survey_start', args=[survey.uuid])),
    })


@require_POST
@login_required
def DeleteSurvey(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    title = survey.title
    survey.delete()  # with its questions, responses and answers
    messages.success(request, _('Survey "%s" was successfully deleted.') % title)
    return redirect('Dashboard')


LIST_FILTER_KEYS = ['search', 'state_filter', 'responses_filter', 'start_date', 'end_date']


def _restore_or_save_list_state(request, session_key, url_name, page_url_name, page_number):
    """
    Remember the last filters/page of a list screen in the session.

    Returns a redirect to the remembered state when the user opens the screen
    with no filters (standard navigation, not HTMX); otherwise stores the
    current state and returns None.
    """
    has_filters = any(request.GET.get(key) for key in LIST_FILTER_KEYS) or page_number > 1

    if not has_filters and page_number == 1 and not request.headers.get('HX-Request'):
        saved_state = request.session.get(session_key)
        if saved_state:
            saved_page = saved_state.get('page_number', 1)
            clean_params = {k: v for k, v in saved_state.get('params', {}).items() if v}

            if saved_page != 1 or clean_params:
                if saved_page > 1:
                    url = reverse(page_url_name, kwargs={'page_number': saved_page})
                else:
                    url = reverse(url_name)
                if clean_params:
                    url += f"?{urlencode(clean_params)}"
                return redirect(url)

    request.session[session_key] = {
        'page_number': page_number,
        'params': {key: request.GET.get(key, '').strip() for key in LIST_FILTER_KEYS},
    }
    return None


def _recent_surveys(user):
    return attach_sparklines(
        Survey.objects.filter(created_by=user).annotate(responses_count=Count('responses')).order_by('-last_updated')[:4])


@login_required
def Index(request, page_number=1):
    restored = _restore_or_save_list_state(request, 'dashboard_last_state', 'Dashboard', 'Dashboard_Page', page_number)
    if restored:
        return restored

    context = get_dashboard_surveys(request.user, request.GET, page_number)
    attach_sparklines(context['page'].object_list)

    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/Dashboard/table_with_oob_pagination.html', context)

    # Fresh recent surveys so they are NOT affected by the search query
    context['recent_surveys'] = _recent_surveys(request.user)
    context['stats'] = get_dashboard_stats(request.user)
    context['activity'] = get_activity(request.user)
    context['activity_total'] = sum(day['n'] for day in context['activity'])
    return render(request, 'index.html', context)


@require_POST
@login_required
def ToggleSurveyStatus(request, uuid):
    """Toggle survey status between 'draft' and 'published'."""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    
    if survey.state == 'published':
        survey.state = 'archived'
    elif survey.state == 'draft':
        # Validation before publishing (same rules as create/edit)
        questions = survey.questions.all().select_related('polymorphic_ctype').order_by('position')
        problem = check_survey_structure(
            (isinstance(q, SectionHeader), q.label) for q in questions
        )
        errors = {
            'no_questions': _("You cannot publish a survey with no questions."),
            'empty_section': _("All sections must contain at least one question."),
            'duplicates': _("You cannot publish a survey with duplicate questions."),
        }
        if problem:
            return render(request, 'partials/Dashboard/status_modal.html', {
                'survey': survey,
                'error': errors[problem],
            })

        survey.state = 'published'
    elif survey.state == 'archived':
        survey.state = 'draft'
        
    survey.save()
    messages.success(request, {
        'published': _("The survey is online. You can share its link."),
        'archived': _("The survey is closed. Its answers are kept."),
        'draft': _("The survey is a draft again."),
    }[survey.state])

    saved_state = request.session.get('dashboard_last_state', {})
    saved_page = saved_state.get('page_number', 1)
    saved_params = saved_state.get('params', {})

    # 3. Re-fetch Data using Helper
    context = get_dashboard_surveys(request.user, saved_params, saved_page)

    # 4. Add Recent Surveys (since these might have changed order/status too)
    attach_sparklines(context['page'].object_list)
    context['recent_surveys'] = _recent_surveys(request.user)
    
    return render(request, 'partials/Dashboard/tabel_with_recnt_survey.html', context)


@require_POST
@login_required
def ToggleSurveyStatusConfirm(request, uuid):
    """
    Renders a confirmation modal for toggling survey status.
    """
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    return render(request, 'partials/Dashboard/status_modal.html', {'survey': survey})


def unique_title(user, wanted):
    """``wanted``, or "wanted (2)", "wanted (3)"... if the user already has such a survey."""
    max_len = Survey._meta.get_field('title').max_length
    base = wanted[:max_len]
    candidate, counter = base, 1
    while Survey.objects.filter(created_by=user, title__iexact=candidate).exists():
        counter += 1
        suffix = f" ({counter})"
        candidate = f"{base[:max_len - len(suffix)]}{suffix}"
    return candidate


@require_POST
@login_required
def CopySurveyView(request, uuid):
    """Copy one of the user's own surveys (POST only) and open the copy for editing."""
    original_survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)

    with transaction.atomic():
        new_survey = Survey.objects.create(
            title=unique_title(request.user, _("Copy of %s") % original_survey.title),
            description=original_survey.description,
            created_by=request.user,
            state='draft',
            question_count=original_survey.question_count,
            shuffle_questions=original_survey.shuffle_questions,
            anonymous_responses=original_survey.anonymous_responses,
            limit_one_response=original_survey.limit_one_response,
            display_mode=original_survey.display_mode,
            brand_color=original_survey.brand_color,
            logo=original_survey.logo,
        )

        # Copy questions
        for question in original_survey.questions.all():
            question.pk = None
            question.id = None
            question._state.adding = True
            question.survey = new_survey
            question.save()

    return redirect('EditSurvey', uuid=new_survey.uuid)
