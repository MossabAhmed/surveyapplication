from django.urls import include, path
from django.views.generic import RedirectView
from . import views

# app_name = "survey" 

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='Dashboard'), name='home'),
    path('healthz', views.healthz, name='healthz'),
    path('robots.txt', views.robots, name='robots'),
    path('privacy', views.privacy, name='privacy'),
    path('account', views.account, name='account'),
    path('account/delete', views.delete_account, name='delete_account'),
    path('accounts/', include('allauth.urls')),
    path('respondent/login/', views.RespondentLoginView.as_view(), name='respondent_login'),
    path('respondent/signup/', views.RespondentSignupView.as_view(), name='respondent_signup'),
    path('Dashboard', views.Index, name='Dashboard'),
    path('Dashboard/<int:page_number>', views.Index, name='Dashboard_Page'),
    path('CreateSurvey', views.create_survey, name='CreateSurvey'),
    path('CreateSurvey/<uuid:uuid>/', views.edit_survey, name='EditSurvey'),
    path('create-survey/autosave/', views.autosave_survey, name='autosave_new_survey'),
    path('create-survey/<uuid:uuid>/autosave/', views.autosave_survey, name='autosave_survey'),
    path('create-survey/add-question/', views.add_question, name='add_question'),
    path('survey/<uuid:uuid>', views.survey_Start_View, name='survey_start'),
    path('survey/<uuid:uuid>/preview', views.survey_preview_view, name='SurveyPreview'),
    path("survey/<uuid:uuid>/copy", views.CopySurveyView, name="Copy"),
    path('surveys/<uuid:uuid>/delete-confirm', views.delete_survey_confirm, name='DeleteSurveyConfirmModal'),
    path("surveys/<uuid:uuid>/delete", views.DeleteSurvey, name="DeleteSurvey"),
    path('surveys/<uuid:uuid>/share', views.share_survey, name='share_survey'),
    path('survey/<uuid:uuid>/submit', views.survey_submit, name='survey_submit'),
    
    path('responses', views.Responses, name='Responses'),
    path('responses/<int:page_number>', views.Responses, name='Responses_Page'),
    path('responses/survey/<uuid:uuid>', views.SurveyResponseDetail, name='SurveyResponseDetail'),
    path('responses/detail/<int:response_id>', views.GetResponseDetail, name='GetResponseDetail'),
    path('responses/survey/<uuid:uuid>/analytics', views.SurveyAnalytics, name='SurveyAnalytics'),
    path('responses/survey/<uuid:uuid>/data-grid', views.SurveyDataGrid, name='SurveyDataGrid'),
    path('responses/survey/<uuid:uuid>/export', views.export_survey_data, name='export_survey_data'),
    path('responses/survey/<uuid:uuid>/correlation', views.correlation_table, name='correlation_table'),

    # API endpoint for chart data
    path('api/survey/<uuid:uuid>/question/<int:question_id>/chart-data', views.GetChartData, name='GetChartData'),
]

url_for_htmx = [
    path("surveys/<uuid:uuid>/toggle-status", views.ToggleSurveyStatus, name="ToggleSurveyStatus"),
    path("surveys/<uuid:uuid>/toggle-status-confirm", views.ToggleSurveyStatusConfirm, name="ToggleSurveyStatusConfirm"),
]

urlpatterns += url_for_htmx