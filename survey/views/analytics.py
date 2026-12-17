from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _

from survey.models import (
    LikertQuestion, MatrixQuestion, MultiChoiceQuestion, Question, RankQuestion, RatingQuestion, Survey,
)
from survey.services.analytics import get_correlation_table, get_question_analytics, organize_survey_sections


@login_required
def SurveyAnalytics(request, uuid):
    """Analytics and charts for a specific survey"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    
    # 1. Organize into sections using helper
    sections = organize_survey_sections(survey)

    # 2. Handle Filtering
    selected_section_id = request.GET.get('section', 'all')
    questions_to_analyze = []
    current_section_label = _("All Sections")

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
    }
    
    return render(request, 'SurveyAnalytics.html', context)


@login_required
def GetChartData(request, uuid, question_id):
    """API endpoint to get chart data for a specific question"""
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    question = get_object_or_404(Question, pk=question_id, survey=survey)
    
    data = {
        'labels': [],
        'values': [],
        'question_label': question.label,
    }
    
    if isinstance(question, MultiChoiceQuestion):
        distribution = question.get_answer_distribution()
        data['labels'] = list(distribution.keys())
        data['values'] = list(distribution.values())
        
    elif isinstance(question, LikertQuestion):
        distribution = question.get_rating_distribution()
        data['labels'] = [str(k) for k in distribution.keys()]
        data['values'] = list(distribution.values())
        data['average'] = question.get_mean()
        
    elif isinstance(question, RatingQuestion):
        distribution = question.get_rating_distribution()
        data['labels'] = [str(k) for k in distribution.keys()]
        data['values'] = list(distribution.values())
        data['average'] = question.get_average_rating()
        
    elif isinstance(question, RankQuestion):
        distribution = question.get_average_ranks()
        # distribution is {option: avg_rank}
        # We might want to sort by rank (which is already sorted in the method)
        data['labels'] = list(distribution.keys())
        data['values'] = list(distribution.values())

    elif isinstance(question, MatrixQuestion):
        distribution = question.get_matrix_distribution()
        # Complex struct for stacked bar:
        # labels = Rows
        # datasets = Columns (each col is a stack)
        data['labels'] = question.rows
        data['datasets'] = []
        
        # We need a list of values for each column across all rows
        for col in question.columns:
            col_values = []
            for row in question.rows:
                 # get count for this cell (row, col)
                 count = distribution.get(row, {}).get(col, 0)
                 col_values.append(count)
            
            data['datasets'].append({
                'label': col,
                'data': col_values
            })
        data['is_stacked'] = True
    
    return JsonResponse(data)


@login_required
def correlation_table(request, uuid):
    survey = get_object_or_404(Survey, uuid=uuid, created_by=request.user)
    questions_id = [pk for pk in request.GET.getlist('correlation_question') if pk.isdigit()]
    split_count = request.GET.get('split', 1)

    if not questions_id:
        return render(request, 'partials/SurveyAnalytics/correlation_table.html', {'charts': [], 'legend': [], 'survey': survey})

    charts, legend = get_correlation_table(survey, questions_id, split_count=split_count)
    return render(request, 'partials/SurveyAnalytics/correlation_table.html', {'charts': charts, 'legend': legend, 'survey': survey})
