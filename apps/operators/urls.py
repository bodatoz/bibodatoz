# ==================== TAMBAHKAN URL INI KE apps/operators/urls.py ====================

from django.urls import path
from . import views

app_name = 'operators'

urlpatterns = [
    # Dashboard (NEW - shows job list directly OR active session)
    path('dashboard/', views.dashboard, name='dashboard'),

    # ✅ Profile URLs
    path('profile/', views.profile_view, name='profile_view'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('profile/change-password/', views.change_password, name='change_password'),
    path('profile/upload-document/', views.upload_document, name='upload_document'),
    path('profile/delete-document/<int:doc_id>/', views.delete_document, name='delete_document'),

    # ✅ NEW: Orphaned Sessions (laporan tertunda)
    path('orphaned-sessions/', views.orphaned_sessions, name='orphaned_sessions'),

    # Choose job type (operator vs non-operator)
    path('choose-job-type/<str:job_number>/',
         views.choose_job_type, name='choose_job_type'),

    # Operator job (with machine + assistants)
    path('select-machine/<str:job_number>/',
         views.select_machine, name='select_machine'),

    # Non-operator job (without machine + assistants)
    path('select-non-operator-job-type/<str:job_number>/',
         views.select_non_operator_job_type, name='select_non_operator_job_type'),

    # Active Session
    path('active-session/', views.active_session, name='active_session'),
    #     path('toggle-maintenance/', views.toggle_maintenance,
    #          name='toggle_maintenance'),
    path('toggle-break/', views.toggle_break, name='toggle_break'),  # ✅ NEW
    path('get-duration/', views.get_current_duration,
         name='get_current_duration'),

    # Finish Job & Reports
    path('finish-job/', views.finish_job_form, name='finish_job_form'),
    path('save-report/', views.save_report, name='save_report'),
    path('report-preview/', views.report_preview, name='report_preview'),
    path('send-report/<int:session_id>/',
         views.send_report, name='send_report'),
    path('edit-report/<int:session_id>/',
         views.edit_report, name='edit_report'),
    path('update-report/<int:session_id>/',
         views.update_report, name='update_report'),
    path('delete-report/<int:session_id>/',
         views.delete_report, name='delete_report'),

    # History Reports (NO CSV EXPORT)
    path('history-reports/', views.history_reports, name='history_reports'),
    path('report-detail/<int:report_id>/',
         views.report_detail, name='report_detail'),
         # Di bagian akhir urlpatterns, tambahkan:

    # ✅ NEW: Manual Report
    path('manual-report/', views.manual_report_form, name='manual_report_form'),
    path('save-manual-report/', views.save_manual_report, name='save_manual_report'),
]
