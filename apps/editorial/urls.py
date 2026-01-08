# apps/editorial/urls.py
from django.urls import path
from . import views

app_name = 'editorial'

urlpatterns = [
    # Dashboard
    path('', views.dashboard, name='dashboard'),

    # Jobs Management
    path('jobs/', views.job_list, name='job_list'),
    path('jobs/create/', views.job_create, name='job_create'),
    path('jobs/<int:pk>/', views.job_detail, name='job_detail'),
    path('jobs/<int:pk>/update/', views.job_update, name='job_update'),
    path('jobs/<int:pk>/change-status/',
         views.job_change_status, name='job_change_status'),
    path('jobs/<int:pk>/delete/', views.job_delete, name='job_delete'),

    # Daily Reports
    path('reports/', views.report_list, name='report_list'),
    path('reports/create/', views.report_create, name='report_create'),
    path('reports/<int:pk>/', views.report_detail, name='report_detail'),
    path('reports/<int:pk>/update/', views.report_update, name='report_update'),
    path('reports/<int:pk>/delete/', views.report_delete, name='report_delete'),

    # Sessions
    path('sessions/', views.session_list, name='session_list'),
    path('sessions/start/', views.session_start, name='session_start'),
    path('sessions/current/', views.session_my_current, name='session_my_current'),
    path('sessions/<int:pk>/update/', views.session_update, name='session_update'),
    path('sessions/<int:pk>/end/', views.session_end, name='session_end'),

    # Team Monitoring (Chief & Manager only)
    path('team/', views.team_monitoring, name='team_monitoring'),
    path('team/<int:user_id>/', views.team_member_detail,
         name='team_member_detail'),

    # Export
    path('export/reports/', views.export_reports_excel,
         name='export_reports_excel'),
    path('export/jobs/', views.export_jobs_excel, name='export_jobs_excel'),
]
