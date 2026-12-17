import csv
import io
import zipfile

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.http import content_disposition_header

from survey.models import Response, SectionHeader, Survey
from survey.services.export import csv_safe_row, get_survey_data_by_sections, get_survey_export_data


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
                zip_file.writestr(filename, csv_buffer.getvalue().encode('utf-8-sig'))
                
        # Prepare response
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer, content_type='application/zip')
        response['Content-Disposition'] = content_disposition_header(
            True, f"{base_name}_Sections_{format_type}.zip")
        return response
            
    else:
        # Export as Single Flat CSV
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')  # tells Excel that the file is UTF-8, otherwise Arabic is unreadable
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
    responses_qs = Response.objects.filter(survey=survey).select_related('respondent').prefetch_related('answers').order_by('-created_at')
    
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
