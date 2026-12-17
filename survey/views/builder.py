"""The survey editor: full saves, autosave and new question cards."""
import secrets

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.messages import constants
from django.db import transaction
from django.forms import BooleanField, HiddenInput
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from survey.forms import QuestionFormSet, SurveyForm
from survey.models import Answer, Question, SectionHeader, Survey
from survey.question_registry import EDITOR_CARD_TEMPLATE, QUESTION_TYPES, resolve_question_type
from survey.services.builder import check_survey_structure, count_orphaned_answers, prepare_builder_data
from .dashboard import unique_title

# Session entry: {client key of a new card / draft key of a new survey: saved id}
SESSION_KEYS = 'builder_keys'
MAX_SESSION_KEYS = 300


def _structure_error(problem):
    return {
        'no_questions': _("You must add at least one question to publish."),
        'empty_section': _("All sections must contain at least one question."),
        'duplicates': _("Duplicate questions are not allowed."),
    }[problem]


def _position_of(form):
    try:
        return int(form['position'].value() or 0)
    except (TypeError, ValueError):
        return 0


def _form_errors(form):
    return [str(error) for errors in form.errors.values() for error in errors]


def _survey_errors(form):
    return {name: [str(error) for error in errors] for name, errors in form.errors.items()}


def _editor_urls(survey):
    return {
        'edit_url': reverse('EditSurvey', args=[survey.uuid]),
        'autosave_url': reverse('autosave_survey', args=[survey.uuid]) if survey.state == 'draft' else '',
        'preview_url': reverse('SurveyPreview', args=[survey.uuid]),
    }


def _remember_ids(request, survey, ids):
    """Remember what was created, in case the browser never receives the answer."""
    keys = request.session.get(SESSION_KEYS, {})
    created = {request.POST.get(f'questions-{index}-client_key'): pk for index, pk in ids.items()}
    created[request.POST.get('draft_key')] = str(survey.uuid)
    for key, value in created.items():
        if key:
            keys.pop(key, None)
            keys[key] = value
    request.session[SESSION_KEYS] = dict(list(keys.items())[-MAX_SESSION_KEYS:])


def _render_editor(request, survey, form, formset, status=200):
    saved = survey is not None and survey.pk
    cards = sorted((f for f in formset.forms if f['DELETE'].value() in (None, False, '', 'False')), key=_position_of)
    if saved:
        answered = set(
            Answer.objects.filter(question__survey=survey).order_by().values_list('question_id', flat=True).distinct())
        for card in cards:
            card.has_answers = card.instance.pk in answered
    return render(request, 'CreateSurvey.html', {
        'survey': survey if saved else None,
        'state': survey.state if saved else 'draft',
        'form': form,
        'formset': formset,
        'cards': cards,
        'question_types': QUESTION_TYPES,
        'draft_key': request.POST.get('draft_key') or secrets.token_hex(8),
        'form_action_url': (
            reverse('EditSurvey', args=[survey.uuid]) if saved else reverse('CreateSurvey')),
        'share_url': request.build_absolute_uri(reverse('survey_start', args=[survey.uuid])) if saved else '',
    }, status=status)


def _save_survey(request, form, formset, state):
    with transaction.atomic():
        survey = form.save(commit=False)
        survey.state = state
        survey.created_by = request.user
        survey.save()

        formset.instance = survey
        formset.save()

        survey.question_count = survey.real_question_count
        survey.save(update_fields=['question_count'])
    return survey


def _handle_save(request, survey=None):
    """
    Save everything in the editor.

    Only "publish" changes the state of a survey. In particular, saving a
    published survey keeps it online, so its content must stay publishable.
    """
    # The page saves in the background; without JavaScript the form is posted as usual.
    background = request.headers.get('Accept') == 'application/json'
    data, indexes = prepare_builder_data(request.POST, survey, request.session.get(SESSION_KEYS))
    form = SurveyForm(data, request.FILES, instance=survey, user=request.user)
    state = survey.state if survey else 'draft'
    formset = QuestionFormSet(
        data, instance=form.instance,
        queryset=survey.questions.all() if survey else Question.objects.none())

    def refuse(text):
        if background:
            return JsonResponse({
                'status': 'refused', 'message': text, 'survey_errors': _survey_errors(form),
                'question_errors': {
                    index: _form_errors(f) for index, f in zip(indexes, formset.forms) if f.errors},
            })
        messages.error(request, text)
        return _render_editor(request, survey, form, formset)

    form_ok, formset_ok = form.is_valid(), formset.is_valid()
    if not (form_ok and formset_ok):
        return refuse(_("Not saved yet: please fix the highlighted fields."))

    action = request.POST.get('action')
    forms_list = [f for f in formset.forms if not f.cleaned_data.get('DELETE', False)]
    forms_list.sort(key=lambda f: f.cleaned_data.get('position') or 0)
    problem = check_survey_structure(
        (isinstance(f.instance, SectionHeader), f.cleaned_data.get('label')) for f in forms_list)

    if state == 'published' and problem:
        return refuse(_("Not saved, because this survey is online.") + ' ' + _structure_error(problem))

    publishing = action == 'publish' and not problem
    survey = _save_survey(request, form, formset, 'published' if publishing else state)
    editor_url = reverse('EditSurvey', args=[survey.uuid])

    notices = []
    if action == 'publish' and problem:
        notices.append((constants.WARNING, _("Survey saved, but not published.") + ' ' + _structure_error(problem)))
    elif publishing and state != 'published':
        notices.append((constants.SUCCESS, _("Survey published successfully.")))
    elif action != 'preview':
        notices.append((constants.SUCCESS, _("Changes saved. The survey is still online.")
                        if state == 'published' else _("Survey saved.")))

    orphaned = count_orphaned_answers(survey)
    if orphaned:
        notices.append((constants.WARNING, _(
            "%(count)d existing response(s) contain answers that no longer match the current options. "
            "Those answers are kept but will not be counted in the charts."
        ) % {'count': orphaned}))

    next_url = ''
    if action == 'preview':
        next_url = f"{reverse('SurveyPreview', args=[survey.uuid])}?back_url={editor_url}"
    elif publishing:
        next_url = f"{editor_url}#share"

    if background and not next_url:
        ids = {index: f.instance.pk for index, f in zip(indexes, formset.forms) if f.instance.pk and f in forms_list}
        _remember_ids(request, survey, ids)
        return JsonResponse({
            'status': 'saved', **_editor_urls(survey), 'ids': ids, 'survey_errors': {}, 'question_errors': {},
            'logo': survey.logo if request.FILES.get('logo_file') else None,
            'messages': [{'type': constants.DEFAULT_TAGS[level], 'text': text} for level, text in notices],
        })
    for level, text in notices:
        messages.add_message(request, level, text)
    if background:
        return JsonResponse({'status': 'redirect', 'url': next_url})
    return redirect(next_url or editor_url)


@login_required
def create_survey(request):
    if request.method == 'POST':
        # The first autosave may already have created this survey.
        uuid = request.session.get(SESSION_KEYS, {}).get(request.POST.get('draft_key'))
        survey = Survey.objects.filter(uuid=uuid, created_by=request.user).first() if uuid else None
        return _handle_save(request, survey)
    form = SurveyForm(user=request.user)
    return _render_editor(request, None, form, QuestionFormSet(queryset=Question.objects.none()))


@login_required
def edit_survey(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    if request.method == 'POST':
        return _handle_save(request, survey)
    form = SurveyForm(instance=survey, user=request.user)
    return _render_editor(request, survey, form, QuestionFormSet(instance=survey, queryset=survey.questions.all()))


@require_POST
@login_required
def autosave_survey(request, uuid=None):
    """
    Background save of a draft.

    Unlike a full save it keeps whatever is valid and reports the rest, so an
    unfinished question never blocks the others. Published and archived surveys
    are refused: what respondents see only changes on an explicit save.
    """
    keys = request.session.get(SESSION_KEYS, {})
    uuid = uuid or keys.get(request.POST.get('draft_key'))
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user) if uuid else None
    if survey and survey.state != 'draft':
        return JsonResponse({'status': 'refused'}, status=409)

    data, indexes = prepare_builder_data(request.POST, survey, keys)
    form = SurveyForm(data, request.FILES, instance=survey or Survey(created_by=request.user), user=request.user)
    form.is_valid()  # applies the valid fields to form.instance, whatever the others are
    survey_errors = {name: e for name, e in _survey_errors(form).items() if name != 'title' or data.get('title')}
    ids, question_errors = {}, {}

    with transaction.atomic():
        survey = form.instance
        if survey.pk is None:
            if not survey.title:
                survey.title = unique_title(request.user, _("Untitled survey"))
        elif 'title' in form.errors:
            survey.title = Survey.objects.values_list('title', flat=True).get(pk=survey.pk)
        survey.save()

        formset = QuestionFormSet(data, instance=survey, queryset=survey.questions.all())
        formset.is_valid()
        for index, question_form in zip(indexes, formset.forms):
            question = question_form.instance
            if formset._should_delete_form(question_form):
                # Losing answers takes an explicit save.
                if question.pk and not question.answers.exists():
                    question.delete()
            elif question_form.is_valid():
                if question.pk is None or question_form.has_changed():
                    question.survey = survey
                    question = question_form.save()
                ids[index] = question.pk
            else:
                question_errors[index] = _form_errors(question_form)
                if question.pk:
                    ids[index] = question.pk
                    Question.objects.filter(pk=question.pk).update(position=_position_of(question_form))

        survey.question_count = survey.real_question_count
        survey.save(update_fields=['question_count'])

    _remember_ids(request, survey, ids)
    return JsonResponse({
        'status': 'incomplete' if survey_errors or question_errors else 'saved',
        **_editor_urls(survey),
        'ids': ids,
        'survey_errors': survey_errors,
        'question_errors': question_errors,
        'logo': survey.logo if request.FILES.get('logo_file') else None,
    })


@require_POST
@login_required
def add_question(request):
    """Return the editor card of a new question."""
    spec = resolve_question_type(request.POST.get('question_type'))
    try:
        index = int(request.POST.get('index', 0))
    except ValueError:
        index = -1
    if spec is None or index < 0:
        return HttpResponse(status=400)

    form = spec.form(prefix=f'questions-{index}', initial={
        'question_type': spec.english_name,  # never the translated name
        'position': index + 1,
    })
    form.fields['DELETE'] = BooleanField(widget=HiddenInput, required=False, initial=False)
    return render(request, EDITOR_CARD_TEMPLATE, {'form': form, 'client_key': secrets.token_hex(8)})
