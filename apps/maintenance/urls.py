"""
MAINTENANCE MODULE URLs
"""

from django.urls import path

from . import views_profile
from . import views

app_name = 'maintenance'

urlpatterns = [
    # ========== MAIN DASHBOARD ==========
    path('', views.dashboard, name='dashboard'),

    # ========== ANALYTICS DASHBOARD ==========
    path('analytics/', views.analytics_dashboard, name='analytics'),
    path('analytics/data/', views.analytics_data_api, name='analytics_data'),

    # ========== DAILY REPORTS ==========
    path('daily-reports/', views.daily_report_list, name='daily_report_list'),
    path('daily-reports/create/', views.daily_report_create,
         name='daily_report_create'),
    path('daily-reports/<int:report_id>/',
         views.daily_report_detail, name='daily_report_detail'),
    path('daily-reports/<int:report_id>/edit/',
         views.daily_report_edit, name='daily_report_edit'),
    path('daily-reports/<int:report_id>/delete/',
         views.daily_report_delete, name='daily_report_delete'),

    # ========== MAINTENANCE HISTORY ==========
    path('history/', views.maintenance_history, name='maintenance_history'),
    path('history/<int:log_id>/', views.maintenance_detail,
         name='maintenance_detail'),
    path('history/<int:log_id>/edit/',
         views.maintenance_edit, name='maintenance_edit'),
    path('history/<int:log_id>/delete/',
         views.maintenance_delete, name='maintenance_delete'),
    path('history/<int:log_id>/start/',
         views.maintenance_start, name='maintenance_start'),
    path('history/<int:log_id>/complete/',
         views.maintenance_complete, name='maintenance_complete'),
    path('history/create/', views.maintenance_create, name='maintenance_create'),

    # ========== MAINTENANCE SCHEDULES ==========
    path('schedules/', views.schedule_list, name='schedule_list'),
    path('schedules/create/', views.schedule_create, name='schedule_create'),
    path('schedules/<int:schedule_id>/',
         views.schedule_detail, name='schedule_detail'),
    path('schedules/<int:schedule_id>/edit/',
         views.schedule_edit, name='schedule_edit'),
    path('schedules/<int:schedule_id>/delete/',
         views.schedule_delete, name='schedule_delete'),
    path('schedules/<int:schedule_id>/complete/',
         views.schedule_mark_complete, name='schedule_complete'),

    # ========== SPARE PARTS ==========
    path('spare-parts/', views.spare_parts_log, name='spare_parts_log'),
    path('spare-parts/add/<int:log_id>/',
         views.spare_part_add, name='spare_part_add'),
    path('spare-parts/<int:part_id>/delete/',
         views.spare_part_delete, name='spare_part_delete'),

    # ========== MACHINE STATUS TOGGLE ==========
    path('machine/<int:machine_id>/toggle-status/',
         views.toggle_machine_status, name='toggle_machine_status'),
     
     # ========== PROFILE (NEW) ==========
    path('profile/', views_profile.profile_view, name='profile_view'),
    path('profile/edit/', views_profile.profile_edit, name='profile_edit'),
    path('profile/change-password/', views_profile.change_password, name='change_password'),
    path('profile/upload-document/', views_profile.upload_document, name='upload_document'),
    path('profile/delete-document/<int:doc_id>/', views_profile.delete_document, name='delete_document'),
    # ========== QUICK ACTIONS ==========
    path('quick-report/', views.quick_daily_report, name='quick_daily_report'),
]
