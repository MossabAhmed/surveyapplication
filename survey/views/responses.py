from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, render

from survey.models import Answer, Question, Response, SectionHeader, Survey
from survey.services.dashboard import get_dashboard_surveys
from .dashboard import _restore_or_save_list_state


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
