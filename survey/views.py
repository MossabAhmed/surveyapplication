from django import forms
from django.forms import BooleanField, HiddenInput
import csv
import json
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from django.db.models import F, Q, Count, Avg, Max, Prefetch
from django.db import transaction
from django.core.paginator import Paginator
from .models import Question as que, Survey, Response, Answer, MultiChoiceQuestion, LikertQuestion, CustomUser, Question, SectionHeader, RatingQuestion, RankQuestion, MatrixQuestion, TextQuestion
from .question_registry import resolve_question_type
from .submission import parse_submission
from .forms import MultiChoiceQuestionForm, RatingQuestionForm, SurveyForm,  LikertQuestionForm,  QuestionFormSet, MatrixQuestionForm, RankQuestionForm, TextQuestionForm, SectionHeaderForm, CustomUserCreationForm
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from datetime import timedelta, datetime
from django.views import View
from django.views.generic import CreateView, UpdateView, DeleteView, DetailView
from django.shortcuts import redirect
from django.urls import reverse
from django.contrib import messages
from django.utils.translation import gettext as _
from .utility import check_survey_structure, count_orphaned_answers, csv_safe, csv_safe_row, get_client_ip, normalize_formset_indexes, get_dashboard_surveys, get_survey_export_data,organize_survey_sections, get_question_analytics, get_correlation_table, get_survey_data_by_sections
from django.urls import reverse_lazy
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, logout
from django.conf import settings
from django.core.cache import cache
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme
import logging
from django.contrib.auth.mixins import LoginRequiredMixin
import zipfile
import io
from django.shortcuts import render
from allauth.account.views import LoginView, SignupView

logger = logging.getLogger(__name__)


# Create your views here.
class RespondentLoginView(LoginView):
    template_name = 'account/login.html'
    extra_context = {'is_respondent': True}

class RespondentSignupView(SignupView):
    template_name = 'account/signup.html'
    extra_context = {'is_respondent': True}


def _resolve_publish_state(request, forms_list, action):
    """
    Shared by create_survey / edit_survey: decide the resulting survey state for a
    save action and queue the matching flash message.
    """
    new_state = 'draft'
    if action == 'publish':
        items = [
            (isinstance(f.instance, SectionHeader), f.cleaned_data.get('label'))
            for f in forms_list
        ]
        problem = check_survey_structure(items)
        if problem == 'no_questions':
            messages.warning(request, _("Survey saved as draft. You must add at least one question to publish."))
        elif problem == 'empty_section':
            messages.warning(request, _("Survey saved as draft. All sections must contain at least one question."))
        elif problem == 'duplicates':
            messages.warning(request, _("Survey saved as draft. Duplicate questions are not allowed."))
        else:
            new_state = 'published'
            messages.success(request, _("Survey published successfully."))
    elif action == 'save_draft':
        messages.success(request, _("Survey saved as draft."))
    return new_state


@login_required
def create_survey(request):
    template_name = 'CreateSurvey.html'

    if request.method == 'GET':
        form = SurveyForm(user=request.user)
        question_formset = QuestionFormSet(queryset=que.objects.none())

        context = {
            'form': form,
            'Question_formset': question_formset,
            'question_type_list': que.get_available_type_names(),
            'form_action_url': reverse('CreateSurvey'),
        }
        return render(request, template_name, context)

    form = SurveyForm(request.POST, user=request.user)
    question_formset = QuestionFormSet(request.POST, instance=form.instance, queryset=que.objects.none())

    if form.is_valid() and question_formset.is_valid():
        if request.POST.get('action') == 'preview':
            with transaction.atomic():
                survey = form.save(commit=False)
                survey.state = 'draft' # Previewing now saves as draft
                survey.created_by = request.user
                survey.save()
                
                question_formset.instance = survey
                question_formset.save()

                survey.question_count = survey.real_question_count
                survey.save(update_fields=['question_count'])

            # Redirect to the dedicated preview view, passing the Edit URL as the "back" link
            preview_url = reverse('SurveyPreview', args=[survey.uuid])
            edit_url = reverse('EditSurvey', args=[survey.uuid])
            return redirect(f"{preview_url}?back_url={edit_url}")

        # Validation Logic
        action = request.POST.get('action')
        forms_list = [f for f in question_formset.forms if not f.cleaned_data.get('DELETE', False)]
        forms_list.sort(key=lambda x: x.cleaned_data.get('position', 0))

        new_state = _resolve_publish_state(request, forms_list, action)

        with transaction.atomic():
            survey = form.save(commit=False)
            survey.state = new_state
            survey.created_by = request.user
            survey.save()

            question_formset.instance = survey
            question_formset.save()

            survey.question_count = survey.real_question_count
            survey.save(update_fields=['question_count'])

        return redirect('/Dashboard')

    return render(request, template_name, {
        'form': form,
        'Question_formset': question_formset,
        'question_type_list': que.get_available_type_names(),
        'form_action_url': reverse('CreateSurvey'),

    })

@login_required
def edit_survey(request, uuid):
    template_name = 'CreateSurvey.html'
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)

    if request.method == 'GET':
        form = SurveyForm(instance=survey, user=request.user)
        question_formset = QuestionFormSet(instance=survey, queryset=survey.questions.all())

        return render(request, template_name, {
            'form': form,
            'Question_formset': question_formset,
            'question_type_list': que.get_available_type_names(),
            'form_action_url': reverse('EditSurvey', kwargs={'uuid': survey.uuid}),
        })

    form = SurveyForm(request.POST, instance=survey, user=request.user)
    question_formset = QuestionFormSet(request.POST, instance=survey, queryset=survey.questions.all())

    if form.is_valid() and question_formset.is_valid():
        if request.POST.get('action') == 'preview':
            with transaction.atomic():
                updated_survey = form.save(commit=False)
                updated_survey.save()

                question_formset.instance = updated_survey
                question_formset.save()

                updated_survey.question_count = updated_survey.real_question_count
                updated_survey.save(update_fields=['question_count'])

            # Redirect to the dedicated preview view, passing the Edit URL as the "back" link
            preview_url = reverse('SurveyPreview', args=[updated_survey.uuid])
            edit_url = reverse('EditSurvey', args=[updated_survey.uuid])
            return redirect(f"{preview_url}?back_url={edit_url}")

        # Validation Logic
        action = request.POST.get('action')
        forms_list = [f for f in question_formset.forms if not f.cleaned_data.get('DELETE', False)]
        forms_list.sort(key=lambda x: x.cleaned_data.get('position', 0))

        new_state = _resolve_publish_state(request, forms_list, action)

        with transaction.atomic():
            updated_survey = form.save(commit=False)
            updated_survey.state = new_state
            updated_survey.save()

            question_formset.instance = updated_survey
            question_formset.save()

            updated_survey.question_count = updated_survey.real_question_count
            updated_survey.save(update_fields=['question_count'])

        orphaned = count_orphaned_answers(updated_survey)
        if orphaned:
            messages.warning(request, _(
                "%(count)d existing response(s) contain answers that no longer match the current options. "
                "Those answers are kept but will not be counted in the charts."
            ) % {'count': orphaned})

        return redirect('/Dashboard')

    return render(request, template_name, {
        'form': form,
        'Question_formset': question_formset,
        'question_type_list': que.get_available_type_names(),
        'form_action_url': reverse('EditSurvey', kwargs={'uuid': survey.uuid}),
    })

class AddQuestionFormView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        # Get the question index (count) from the POST data.
        # This value represents the current number of questions *before* adding the new one,
        # and will be used as the index for the new formset prefix.
        question_index = int(request.POST.get('question_count_position', 0))

        data = normalize_formset_indexes(request.POST.copy(), prefix="questions")
        # Replace the request.POST with cleaned data
        request._post = data

        # Resolve the requested type from its stable key, English name or ANY translated name.
        spec = resolve_question_type(request.POST.get('question_type'))
        if spec is None:
            return HttpResponse(status=400)

        mapped_key = spec.english_name
        FormClass = spec.form

        # EXPLICITLY set the polymorphic_ctype in initial data to prevent validation errors
        # when adding questions dynamically.
        ctype = ContentType.objects.get_for_model(FormClass.Meta.model)

        form = FormClass(
            prefix=f'questions-{question_index}', 
            initial={
                'question_type': mapped_key, # IMPORTANT: Save the English key, not the translated one
                'position': question_index + 1,
                'polymorphic_ctype': ctype.id
            }
        )

        context = {
            # 'question_count': question_index + 1, # Pass the index back if the partial needs it, though not strictly for the prefix
            'form': form,
        }

        if 'DELETE' not in form.fields:
            form.fields['DELETE'] = BooleanField(
                widget=HiddenInput, 
                required=False, 
                initial=False
            )

        return render(request, spec.partial_template, context)

@login_required
def delete_survey_confirm(request, uuid):
    """
    Renders a confirmation modal for survey deletion.
    """
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    context = {'survey': survey}
    return render(request, 'partials/Dashboard/delete_modal.html', context)

@require_POST
@login_required
def DeleteSurvey(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    try:
        title = survey.title
        with transaction.atomic():
            # Manual cascade deletion to avoid SQLite Foreign Key constraints issues
            Answer.objects.filter(response__survey=survey).delete()
            survey.responses.all().delete()
            
            # Use iteration for polymorphic models to ensure correct deletion order
            for question in survey.questions.all():
                question.delete()
            
            survey.delete()
            
        messages.success(request, _('Survey "%s" was successfully deleted.') % title)
    except Exception as e:
        messages.error(request, _('An error occurred while deleting the survey: %s') % str(e))
    
    return redirect('Dashboard')

LIST_FILTER_KEYS = ['search', 'state_filter', 'responses_filter', 'start_date', 'end_date']


def _restore_or_save_list_state(request, session_key, url_name, page_url_name, page_number):
    """
    Remember the last filters/page of a list screen in the session.

    Returns a redirect to the remembered state when the user opens the screen
    with no filters (standard navigation, not HTMX); otherwise stores the
    current state and returns None.
    """
    from urllib.parse import urlencode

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


@login_required
def Index(request, page_number=1):
    restored = _restore_or_save_list_state(request, 'dashboard_last_state', 'Dashboard', 'Dashboard_Page', page_number)
    if restored:
        return restored

    context = get_dashboard_surveys(request.user, request.GET, page_number)

    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/Dashboard/table_with_oob_pagination.html', context)

    # Fresh recent surveys so they are NOT affected by the search query
    context['recent_surveys'] = Survey.objects.filter(created_by=request.user).order_by('-last_updated')[:4]
    return render(request, 'index.html', context)


@login_required
def Responses(request, page_number=1):
    """Main responses view showing all surveys with response counts and filters"""
    restored = _restore_or_save_list_state(request, 'responses_last_state', 'Responses', 'Responses_Page', page_number)
    if restored:
        return restored

    context = get_dashboard_surveys(request.user, request.GET, page_number)

    # Recent surveys with responses (not affected by search/filters)
    context['recent_surveys'] = Survey.objects.filter(created_by=request.user).annotate(
        responses_count=Count('responses')
    ).filter(responses_count__gt=0).order_by('-last_updated')[:4]

    if request.headers.get('HX-Request') == 'true':
        # Only the table + pagination container needs refreshing for HTMX requests
        return render(request, 'partials/Responses/responses_table_body.html', context)

    return render(request, 'Responses.html', context)

@login_required
def SurveyResponseDetail(request, uuid):
    """Detailed view of responses for a specific survey"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    
    # Determine View Mode: 'individual' (default) vs 'overview'
    view_mode = request.GET.get('view', 'individual') 
    page_number = request.GET.get('page', 1)
    
    context = {
        'survey': survey,
        'view_mode': view_mode,
        'active_tab': view_mode, # For template compatibility
    }
    
    if view_mode == 'overview':
        # --- Overview Logic ---
        questions = survey.questions.instance_of(Question).not_instance_of(SectionHeader).order_by('position')
        responses_list = Response.objects.filter(survey=survey).prefetch_related('answers').order_by('-created_at')
        
        paginator = Paginator(responses_list, 20)
        page_obj = paginator.get_page(page_number)
        
        table_data = []
        for response in page_obj:
            row = {'response': response, 'cells': []}
            response_answers = {a.question_id: a for a in response.answers.all()}
            for question in questions:
                answer = response_answers.get(question.id)
                val = answer.answer_data if answer else None
                # Check for empty/None values
                if val is not None and val != "":
                     row['cells'].append(val)
                else:
                     row['cells'].append("N/A")
            table_data.append(row)
            
        context.update({
            'questions': questions,
            'table_data': table_data,
            'page_obj': page_obj,
            'total_responses': responses_list.count(), # For stats if needed
        })
        
    else:
        # --- Individual Responses Logic ---
        responses = Response.objects.filter(survey=survey).order_by('-created_at')
        total_responses = responses.count()
        
        paginator = Paginator(responses, 20)
        page = paginator.get_page(page_number)
        
        context.update({
            'responses': page,
            'page': page,
            'total_responses': total_responses,
        })
    
    is_htmx = request.headers.get('HX-Request') == 'true'
    hx_target = request.headers.get('HX-Target')
    
    if is_htmx:
        # Tab Switching matches the whole container
        if hx_target == 'response-tabs-container':
            return render(request, 'partials/SurveyResponseDetail/response_tabs.html', context)
        
        # NOTE: With the consolidation of templates into response_tabs.html, we likely don't need
        # granular swaps anymore unless specific parts are targeted. 
        # But if the user's template (which I just wrote) targets #response-tabs-container for pagination too,
        # then the above block covers it.
        # If there are legacy HTMX calls targeting other IDs, we might fallback to response_tabs.html 
        # or handle them accordingly.
        # Since I updated response_tabs.html to target #response-tabs-container for EVERYTHING,
        # we can just return response_tabs.html for any HTMX request related to this view.
        
        return render(request, 'partials/SurveyResponseDetail/response_tabs.html', context)
    
    return render(request, 'SurveyResponseDetail.html', context)

@login_required
def GetResponseDetail(request, response_id):
    """Returns the detail of a single response for modal display"""
    response_obj = get_object_or_404(Response, id=response_id, survey__created_by=request.user)
    
    # 1. Get all questions for this survey to build the structure
    survey = response_obj.survey
    all_questions = survey.questions.all().order_by('position')
            
    # 2. Get answers and map them
    answers_qs = response_obj.answers.all()
    answers_map = {answer.question_id: answer for answer in answers_qs}
    
    display_items = []
    current_index = 1
    
    for q in all_questions:
        if isinstance(q, SectionHeader):
             display_items.append({
                'is_section': True,
                'question': q,
            })
        else:
            answer = answers_map.get(q.id)
            if answer:
                # Use the polymorphic question object
                answer.question = q
                answer.real_position = current_index
                display_items.append(answer)
            else:
                # Missing answer: create a temporary object for display
                # We can use the Answer model class but not save it
                dummy_answer = Answer(question=q, answer_data=None)
                dummy_answer.question = q
                dummy_answer.real_position = current_index
                display_items.append(dummy_answer)
                
            current_index += 1

    return render(request, 'partials/SurveyResponseDetail/response_detail_modal_content.html', {
        'response': response_obj,
        'answers': display_items
    })

@login_required
def SurveyAnalytics(request, uuid):
    """Analytics and charts for a specific survey"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    
    # 1. Organize into sections using helper
    sections = organize_survey_sections(survey)

    # 2. Handle Filtering
    selected_section_id = request.GET.get('section', 'all')
    questions_to_analyze = []
    current_section_label = "All Sections"

    if selected_section_id == 'all':
        # Flatten all questions from all sections
        for section in sections:
            questions_to_analyze.extend(section['questions'])
    else:
        # Find the specific section
        for section in sections:
            if section['id'] == selected_section_id:
                questions_to_analyze = section['questions']
                current_section_label = section['label']
                break
    
    # 3. Prepare analytics data using helper
    # Logic note: organize_survey_sections filters SectionHeaders out of 'questions' list already
    analytics_data = [get_question_analytics(q) for q in questions_to_analyze]
    
    context = {
        'survey': survey,
        'analytics_data': analytics_data,
        'total_responses': survey.response_count,
        'sections': sections,
        'selected_section': selected_section_id,
        'current_section_label': current_section_label,
        'displayed_question_count': len(analytics_data),
        'chart': get_correlation_table(survey, [q.id for q in questions_to_analyze]) if current_section_label != "All Sections" else None,
    }
    
    return render(request, 'SurveyAnalytics.html', context)

@login_required
def GetChartData(request, uuid, question_id):
    """API endpoint to get chart data for a specific question"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    question = get_object_or_404(que, pk=question_id, survey=survey)
    
    data = {
        'labels': [],
        'values': [],
        'question_label': question.label,
    }
    
    if isinstance(question, MultiChoiceQuestion):
        mc_question = MultiChoiceQuestion.objects.get(pk=question.pk)
        distribution = mc_question.get_answer_distribution()
        data['labels'] = list(distribution.keys())
        data['values'] = list(distribution.values())
        
    elif isinstance(question, LikertQuestion):
        likert_question = LikertQuestion.objects.get(pk=question.pk)
        distribution = likert_question.get_rating_distribution()
        data['labels'] = [str(k) for k in distribution.keys()]
        data['values'] = list(distribution.values())
        data['average'] = likert_question.get_mean()
        
    elif isinstance(question, RatingQuestion):
        rating_question = RatingQuestion.objects.get(pk=question.pk)
        distribution = rating_question.get_rating_distribution()
        data['labels'] = [str(k) for k in distribution.keys()]
        data['values'] = list(distribution.values())
        data['average'] = rating_question.get_average_rating()
        
    elif isinstance(question, RankQuestion):
        rank_question = RankQuestion.objects.get(pk=question.pk)
        distribution = rank_question.get_average_ranks()
        # distribution is {option: avg_rank}
        # We might want to sort by rank (which is already sorted in the method)
        data['labels'] = list(distribution.keys())
        data['values'] = list(distribution.values())

    elif isinstance(question, MatrixQuestion):
        mx_question = MatrixQuestion.objects.get(pk=question.pk)
        distribution = mx_question.get_matrix_distribution()
        # Complex struct for stacked bar:
        # labels = Rows
        # datasets = Columns (each col is a stack)
        data['labels'] = mx_question.rows
        data['datasets'] = []
        
        # We need a list of values for each column across all rows
        for col in mx_question.columns:
            col_values = []
            for row in mx_question.rows:
                 # get count for this cell (row, col)
                 count = distribution.get(row, {}).get(col, 0)
                 col_values.append(count)
            
            data['datasets'].append({
                'label': col,
                'data': col_values
            })
        data['is_stacked'] = True
    
    return JsonResponse(data)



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

    saved_state = request.session.get('dashboard_last_state', {})
    saved_page = saved_state.get('page_number', 1)
    saved_params = saved_state.get('params', {})

    # 3. Re-fetch Data using Helper
    context = get_dashboard_surveys(request.user, saved_params, saved_page)

    # 4. Add Recent Surveys (since these might have changed order/status too)
    context['recent_surveys'] = Survey.objects.filter(created_by=request.user).order_by('-last_updated')[:4]
    
    return render(request, 'partials/Dashboard/tabel_with_recnt_survey.html', context)

@require_POST
@login_required
def ToggleSurveyStatusConfirm(request, uuid):
    """
    Renders a confirmation modal for toggling survey status.
    """
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    return render(request, 'partials/Dashboard/status_modal.html', {'survey': survey})

def survey_Start_View(request, uuid):
    """View to start taking the survey."""
    survey = get_object_or_404(Survey, uuid=uuid, state='published')
    if not survey.anonymous_responses and not request.user.is_authenticated:
        login_url = reverse('respondent_login')
        next_url = request.path
        return redirect(f"{login_url}?next={next_url}")
        
    # Increment view count atomically; update() does not touch the auto_now `last_updated`.
    Survey.objects.filter(pk=survey.pk).update(view_count=F('view_count') + 1)

    # Remember when the respondent opened the survey (used for completion time).
    request.session[f'survey_started_{survey.uuid}'] = int(timezone.now().timestamp())

    if _already_responded(request, survey):
        messages.info(request, _("You have already responded to this survey."))
        return render(request, 'Thanks.html')

    questions = survey.questions.all().order_by('position')
    
    context = {
        'survey': survey,
        'questions': questions,
    }

    return render(request, 'Survey_Start.html', context)

@login_required
def survey_preview_view(request, uuid):
    """Read-only preview of a saved survey (owner only)"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    questions = survey.questions.all().order_by('position')
    
    # Allow overriding the back link, but only with a safe same-site relative URL
    back_url = request.GET.get('back_url', '')
    if not (back_url.startswith('/') and url_has_allowed_host_and_scheme(
            back_url, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
        back_url = '/Dashboard'

    return render(request, 'Survey_preview.html', {
        'survey': survey,
        'questions': questions,
        'back_url': back_url, 
    })

def _unique_copy_title(user, original_title):
    """'Copy of X', 'Copy of X (2)', ... never colliding with the user's other surveys."""
    max_len = Survey._meta.get_field('title').max_length
    base = f"Copy of {original_title}"[:max_len]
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
            title=_unique_copy_title(request.user, original_survey.title),
            description=original_survey.description,
            created_by=request.user,
            state='draft',
            question_count=original_survey.question_count,
            shuffle_questions=original_survey.shuffle_questions,
            anonymous_responses=original_survey.anonymous_responses,
            limit_one_response=original_survey.limit_one_response,
        )

        # Copy questions
        for question in original_survey.questions.all():
            question.pk = None
            question.id = None
            question._state.adding = True
            question.survey = new_survey
            question.save()

    return redirect('EditSurvey', uuid=new_survey.uuid)


def _already_responded(request, survey):
    """True when the survey allows one response per respondent and this one already answered."""
    if not survey.limit_one_response:
        return False
    if request.user.is_authenticated:
        if request.user == survey.created_by:
            return False  # owners can test their own survey freely
        return Response.objects.filter(survey=survey, respondent=request.user).exists()
    return bool(request.session.get(f'responded_{survey.uuid}'))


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
        return HttpResponse(_("Too many submissions. Please try again later."), status=429)

    if _already_responded(request, survey):
        messages.info(request, _("You have already responded to this survey."))
        return render(request, 'Thanks.html', {'survey': survey})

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

    try:
        with transaction.atomic():
            response = Response.objects.create(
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
        return HttpResponse(_("An error occurred while submitting the survey."), status=500)

    request.session.pop(started_key, None)
    if survey.limit_one_response:
        request.session[f'responded_{survey.uuid}'] = True

    # Respondents are signed out after answering; the survey owner (testing) stays signed in.
    if request.user.is_authenticated and request.user != survey.created_by:
        logout(request)
    return render(request, 'Thanks.html', {'survey': survey})

@login_required
def export_survey_data(request, uuid):
    """
    Export survey responses.
    - If view='flat': Returns a single CSV file.
    - If view='sections': Returns a ZIP file containing separate CSVs for each section.
    Supports customization of headers via POST request.
    """
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    
    # Parameters can come from POST (Grid Form) or GET (Direct Link)
    if request.method == 'POST':
        format_type = request.POST.get('format', 'raw')
        view_mode = request.POST.get('view', 'flat')
        custom_headers = request.POST.getlist('custom_headers')
    else:
        format_type = request.GET.get('format', 'raw')
        view_mode = request.GET.get('view', 'flat')
        custom_headers = None

    base_name = survey.title.replace(' ', '_').replace('/', '_').replace('\\', '_')

    # Check sections existence
    has_sections = survey.questions.instance_of(SectionHeader).exists()
    
    if view_mode == 'sections' and has_sections:
        # Export as ZIP containing multiple CSVs
        results = get_survey_data_by_sections(survey, format_type)
        
        # In-memory ZIP buffer
        zip_buffer = io.BytesIO()
        used_names = set()
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            header_cursor = 0
            
            for section in results:
                # Prepare CSV content for this section
                csv_buffer = io.StringIO()
                writer = csv.writer(csv_buffer)
                
                headers = section['header']
                
                # Apply custom headers if provided
                # We assume the order of custom headers matches the concatenation of all section headers
                if custom_headers:
                    count = len(headers)
                    # Safety check to ensure we don't go out of bounds
                    if header_cursor + count <= len(custom_headers):
                        headers = custom_headers[header_cursor : header_cursor + count]
                        header_cursor += count
                
                writer.writerow(csv_safe_row(headers))
                writer.writerows(csv_safe_row(row) for row in section['rows'])
                
                # Sanitize filename (and keep names unique inside the ZIP)
                safe_title = section['title'].replace('/', '_').replace('\\', '_').strip() or "Section"
                filename, counter = f"{safe_title}.csv", 1
                while filename in used_names:
                    counter += 1
                    filename = f"{safe_title} ({counter}).csv"
                used_names.add(filename)
                
                # Write CSV to ZIP
                zip_file.writestr(filename, csv_buffer.getvalue())
                
        # Prepare response
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer, content_type='application/zip')
        response['Content-Disposition'] = content_disposition_header(
            True, f"{base_name}_Sections_{format_type}.zip")
        return response
            
    else:
        # Export as Single Flat CSV
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = content_disposition_header(
            True, f"{base_name}_{view_mode}_{format_type}.csv")
        
        writer = csv.writer(response)
        
        # Export as Flat Table
        header, rows, _questions = get_survey_export_data(survey, format_type)
        
        if custom_headers:
            # Basic validation: only replace if lengths match to avoid misalignment
            if len(custom_headers) == len(header):
                header = custom_headers
        
        writer.writerow(csv_safe_row(header))
        writer.writerows(csv_safe_row(row) for row in rows)
        
        return response



@login_required
def SurveyDataGrid(request, uuid):
    """Display survey data in a table format."""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    format_type = request.GET.get('format', 'raw') # 'raw' or 'numeric'
    view_mode = request.GET.get('view', 'flat') # 'flat' or 'sections'
    
    # Check if survey has any sections to enable the toggle
    has_sections = survey.questions.instance_of(SectionHeader).exists()
    
    # Setup Pagination
    page_number = request.GET.get('page', 1)
    
    # Base Queryset
    responses_qs = Response.objects.filter(survey=survey).prefetch_related('answers').order_by('-created_at')
    
    # Determine items per page based on view mode
    if view_mode == 'sections' and has_sections:
        per_page = 8
    else:
        per_page = 13
        
    paginator = Paginator(responses_qs, per_page)
    page_obj = paginator.get_page(page_number)
    
    context = {
        'survey': survey,
        'format_type': format_type,
        'view_mode': view_mode,
        'has_sections': has_sections,
        'page_obj': page_obj,
    }
    
    if view_mode == 'sections' and has_sections:
        sections_data = get_survey_data_by_sections(survey, format_type, responses=page_obj)
        context['sections_data'] = sections_data
    else:
        header, rows, _questions = get_survey_export_data(survey, format_type, responses=page_obj)
        context['header'] = header
        context['rows'] = rows
        
    if request.headers.get('HX-Request') == 'true':
        return render(request, 'partials/SurveyDataGrid/grid_view.html', context)
        
    return render(request, 'SurveyDataGrid.html', context)

@login_required
def correlation_table(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    questions_id = request.GET.getlist('correlation_question', None)
    split_count = request.GET.get('split', 1)

    if not questions_id:
        return render(request, 'partials/SurveyAnalytics/correlation_table.html', {'charts': [], 'legend': [], 'survey': survey})

    charts, legend = get_correlation_table(survey, questions_id, split_count=split_count)
    return render(request, 'partials/SurveyAnalytics/correlation_table.html', {'charts': charts, 'legend': legend, 'survey': survey})