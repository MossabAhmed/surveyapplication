"""Public side: opening, previewing and submitting a survey."""
import logging
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string, salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin

from survey.models import Answer, Response, Survey
from survey.services.respondent import page_context
from survey.submission import parse_submission

logger = logging.getLogger(__name__)


def get_client_ip(request):
    """Best-effort client IP (first X-Forwarded-For entry when behind a proxy)."""
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def survey_Start_View(request, uuid):
    """View to start taking the survey."""
    survey = get_object_or_404(Survey, uuid=uuid, state='published')
    if not survey.anonymous_responses and not request.user.is_authenticated:
        login_url = reverse('respondent_login')
        next_url = request.path
        return redirect(f"{login_url}?next={next_url}")
        
    # One view per visitor: not the author, not a reload, not the robots that fetch a link
    # to draw its card in a chat. update() does not touch the auto_now `last_updated`.
    started_key = f'survey_started_{survey.uuid}'
    robot = re.search(r'bot|crawl|spider|preview|whatsapp|facebookexternalhit|telegram', request.META.get('HTTP_USER_AGENT', ''), re.I)
    if started_key not in request.session and request.user != survey.created_by and not robot:
        Survey.objects.filter(pk=survey.pk).update(view_count=F('view_count') + 1)

    # Remember when the respondent opened the survey (used for completion time).
    request.session[started_key] = int(timezone.now().timestamp())

    if _already_responded(request, survey):
        return _already_responded_page(request, survey)

    return render(request, 'Survey_Start.html', page_context(survey))


@login_required
@xframe_options_sameorigin
def survey_preview_view(request, uuid):
    """Read-only preview of a saved survey (owner only)"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)

    # Allow overriding the back link, but only with a safe same-site relative URL
    back_url = request.GET.get('back_url', '')
    if not (back_url.startswith('/') and url_has_allowed_host_and_scheme(
            back_url, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
        back_url = '/Dashboard'

    return render(request, 'Survey_preview.html', {
        **page_context(survey),
        'back_url': back_url,
        'embedded': 'embedded' in request.GET,
    })


PARTICIPANT_COOKIE = 'participant'


def _participant(token):
    return salted_hmac('survey.participant', token).hexdigest() if token else ''


def _already_responded(request, survey):
    """
    True when the survey takes one response per person and this one already answered.
    The owner is no exception: trying a survey without answering it is what the preview is for.
    """
    if not survey.limit_one_response:
        return False
    responses = Response.objects.filter(survey=survey)
    if request.user.is_authenticated and responses.filter(respondent=request.user).exists():
        return True
    if not survey.anonymous_responses:
        return False  # the account decides: several people may share this browser
    if request.session.get(f'responded_{survey.uuid}'):
        return True
    token = request.COOKIES.get(PARTICIPANT_COOKIE)
    return bool(token) and responses.filter(participant=_participant(token)).exists()


def _already_responded_page(request, survey):
    return render(request, 'Thanks.html', {'survey': survey, 'already_responded': True})


def _is_rate_limited(request, survey):
    """Very small per-IP throttle on submissions (best effort, per process)."""
    limit, window = getattr(settings, 'SURVEY_SUBMIT_RATE_LIMIT', (30, 60))
    key = f"submit-rate:{survey.pk}:{get_client_ip(request)}"
    cache.add(key, 0, timeout=window)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window)
        count = 1
    return count > limit


def survey_submit(request, uuid):
    """Submit the survey responses."""
    survey = get_object_or_404(Survey, uuid=uuid, state='published')

    if request.method != 'POST':
        return redirect('survey_start', uuid=survey.uuid)

    if not survey.anonymous_responses and not request.user.is_authenticated:
        next_url = reverse('survey_start', args=[survey.uuid])
        return redirect(f"{reverse('respondent_login')}?next={next_url}")

    if _is_rate_limited(request, survey):
        return render(request, '429.html', status=429)

    if _already_responded(request, survey):
        return _already_responded_page(request, survey)

    # Validate EVERYTHING before touching the database: nothing is stored for an invalid submission.
    questions = list(survey.questions.all().order_by('position'))
    result = parse_submission(questions, request.POST)
    if not result.is_valid:
        for error in result.errors[:5]:
            messages.error(request, error)
        return redirect('survey_start', uuid=survey.uuid)

    started_key = f'survey_started_{survey.uuid}'
    started_at = request.session.get(started_key)
    duration = None
    if started_at:
        elapsed = int(timezone.now().timestamp()) - int(started_at)
        if 0 <= elapsed <= 24 * 3600:
            duration = elapsed

    token = request.COOKIES.get(PARTICIPANT_COOKIE) or get_random_string(40)
    try:
        with transaction.atomic():
            if survey.limit_one_response:
                # Writing first makes two simultaneous submissions wait for each other,
                # on SQLite as on PostgreSQL; the second then finds the first.
                Survey.objects.filter(pk=survey.pk).update(limit_one_response=True)
                if _already_responded(request, survey):
                    return _already_responded_page(request, survey)
            response = Response.objects.create(
                participant=_participant(token),
                survey=survey,
                respondent=request.user if request.user.is_authenticated else None,
                duration_seconds=duration,
            )
            Answer.objects.bulk_create([
                Answer(response=response, question=question, answer_data=answer_data)
                for question, answer_data in result.answers
            ])
    except Exception:
        logger.exception("Could not save a response for survey %s", survey.pk)
        return render(request, '500.html', status=500)

    request.session.pop(started_key, None)
    if survey.limit_one_response:
        request.session[f'responded_{survey.uuid}'] = True

    # Respondents are signed out after answering; the survey owner (testing) stays signed in.
    if request.user.is_authenticated and request.user != survey.created_by:
        logout(request)
    page = render(request, 'Thanks.html', {'survey': survey})
    page.set_cookie(PARTICIPANT_COOKIE, token, max_age=2 * 365 * 24 * 3600, httponly=True,
                    samesite='Lax', secure=settings.SESSION_COOKIE_SECURE)
    return page
