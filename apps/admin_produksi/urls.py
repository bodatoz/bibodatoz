# UPDATED apps/admin_produksi/urls.py

from django.urls import path
from . import views
from .views_profile import (
    profile_view, profile_edit, change_password,
    upload_document, delete_document
)
from apps.admin_produksi import views_profile
# Import streaming views
try:
    from . import views_streaming
    STREAMING_AVAILABLE = True
except ImportError:
    STREAMING_AVAILABLE = False


app_name = 'admin_produksi'

urlpatterns = [
    path('main-dashboard/', views.main_dashboard,
         name='main_dashboard'),

    path('api/activity-center/', views.api_activity_center,
         name='api_activity_center'),

    # Tambahkan ke urlpatterns:
    path('profile/', profile_view, name='profile_view'),
    path('profile/edit/', profile_edit, name='profile_edit'),
    path('profile/change-password/', change_password, name='change_password'),
    path('profile/upload-document/', upload_document, name='upload_document'),
    path('profile/delete-document/<int:doc_id>/',
         delete_document, name='delete_document'),
    path('profile/delete-signature/',  # ✅ NEW
         views_profile.delete_signature, name='delete_signature'),

    # Analytic Dashboard
    path('analytics/', views.analytic_dashboard, name='analytic_dashboard'),

    path('live-monitoring/', views.dashboard_live_monitoring,
         name='dashboard_live_monitoring'),

    # Products
    path('products/', views.products, name='products'),
    path('products/delete/<int:product_id>/',
         views.delete_product, name='delete_product'),
    path('products/publish/<int:product_id>/',
         views.publish_product, name='publish_product'),
    path('products/unpublish/<int:product_id>/',
         views.unpublish_product, name='unpublish_product'),

    # Product Fields
    path('products/<int:product_id>/fields/',
         views.product_fields, name='product_fields'),
    path('product-fields/delete/<int:field_id>/',
         views.delete_product_field, name='delete_product_field'),

    # Jobs
    path('create-jobs/', views.create_jobs, name='create_jobs'),
    path('create-jobs/<int:product_id>/',
         views.create_job_form, name='create_job_form'),
    path('job-list/', views.job_list, name='job_list'),
    path('job-detail/<str:job_number>/', views.job_detail, name='job_detail'),
    path('job/<str:job_number>/edit/', views.edit_job, name='edit_job'),
    path('job/<str:job_number>/delete/', views.delete_job, name='delete_job'),


    # Temporary debug
    path('debug/machine/<int:machine_id>/',
         views.debug_machine_cctv, name='debug_machine_cctv'),
    # Machine Management
    path('machines/', views.machines, name='machines'),
    path('machines/edit/<int:machine_id>/',
         views.edit_machine, name='edit_machine'),
    path('machines/delete/<int:machine_id>/',
         views.delete_machine, name='delete_machine'),

    # ========== NEW: CCTV Connection Tester ==========
    path('test-cctv-connection/', views.test_cctv_connection,
         name='test_cctv_connection'),

    # Non-Operator Job Types
    path('non-operator-job-types/', views.non_operator_job_types,
         name='non_operator_job_types'),
    path('non-operator-job-types/edit/<int:job_type_id>/',
         views.edit_non_operator_job_type, name='edit_non_operator_job_type'),
    path('non-operator-job-types/delete/<int:job_type_id>/',
         views.delete_non_operator_job_type, name='delete_non_operator_job_type'),

    # Product Workflows
    path('product-workflows/', views.product_workflows, name='product_workflows'),
    path('product-workflows/create/<int:product_id>/',
         views.create_workflow, name='create_workflow'),
    path('product-workflows/edit/<int:workflow_id>/',
         views.edit_workflow, name='edit_workflow'),
    path('product-workflows/delete/<int:workflow_id>/',
         views.delete_workflow, name='delete_workflow'),

    # Job Progress Tracking
    path('job-progress/', views.job_progress_list, name='job_progress_list'),
    path('job-progress/<str:job_number>/',
         views.job_progress_detail, name='job_progress_detail'),
    path('job-progress/<str:job_number>/update/',
         views.update_job_status_hasil, name='update_job_status_hasil'),

    # Daily Work Reports
    path('daily-work-reports/', views.daily_work_reports,
         name='daily_work_reports'),
    path('daily-work-reports/<int:report_id>/detail/',
         views.daily_work_report_detail, name='daily_work_report_detail'),
    path('daily-work-reports/<int:report_id>/toggle-overtime/',
         views.toggle_overtime, name='toggle_overtime'),
    path('daily-work-reports/<int:report_id>/toggle-special-overtime/',
         views.toggle_special_overtime,
         name='toggle_special_overtime'),  # Holiday overtime
    # Daily Work Reports - Edit
    path('daily-work-reports/<int:report_id>/edit/',
         views.edit_daily_report,
         name='edit_daily_report'),

    path('daily-work-reports/<int:report_id>/update/',
         views.update_daily_report,
         name='update_daily_report'),
    # ✅ NEW: Export Excel
    path('daily-work-reports/export-excel/',
         views.export_daily_reports_excel, name='export_daily_reports_excel'),

    # Waste Analysis
    path('waste-analysis/', views.waste_analysis, name='waste_analysis'),
    path('waste-analysis/<str:job_number>/',
         views.waste_analysis_detail, name='waste_analysis_detail'),
    path('waste-analysis/<str:job_number>/threshold/',
         views.waste_analysis_threshold_form, name='waste_analysis_threshold_form'),
    path('waste-analysis/<str:job_number>/save-thresholds/',
         views.save_waste_thresholds, name='save_waste_thresholds'),
    path('waste-analysis/<str:job_number>/print/',
         views.print_waste_report, name='print_waste_report'),
    # Work Duration Tracking
    path('work-duration-tracking/', views.work_duration_tracking,
         name='work_duration_tracking'),
    path('work-duration-tracking/<int:user_id>/detail/', views.work_duration_detail,
         name='work_duration_detail'),
    path('work-duration-tracking/settings/', views.work_duration_settings,
         name='work_duration_settings'),
    path('work-duration-tracking/settings/save/', views.save_work_duration_settings,
         name='save_work_duration_settings'),
    path('work-duration-tracking/export-excel/', views.export_work_duration_excel,
         name='export_work_duration_excel'),

    # ========== INVENTORY PRODUKSI ==========
    path('inventory/', views.inventory_dashboard, name='inventory_dashboard'),
    path('inventory/item/<str:job_number>/',
         views.inventory_item_detail, name='inventory_item_detail'),
    path('inventory/item/<str:job_number>/update-location/',
         views.update_inventory_location, name='update_inventory_location'),

    # Stock Out
    path('inventory/stock-out/', views.stock_out_form, name='stock_out_form'),
    path('inventory/stock-out/process/',
         views.process_stock_out, name='process_stock_out'),
    path('inventory/stock-out/history/',
         views.stock_out_history, name='stock_out_history'),
    path('inventory/stock-out/batch/<int:batch_id>/',
         views.stock_out_batch_detail, name='stock_out_batch_detail'),

    # Reports
    path('inventory/reports/', views.inventory_reports, name='inventory_reports'),
    path('inventory/reports/export-excel/',
         views.export_inventory_excel, name='export_inventory_excel'),

    # Sync
    path('inventory/sync/', views.sync_inventory_from_jobs,
         name='sync_inventory_from_jobs'),
]

# ========== HLS STREAMING ENDPOINTS ==========
if STREAMING_AVAILABLE:
    urlpatterns += [
        path('stream/hls/start/<int:machine_id>/',
             views_streaming.start_hls_stream,
             name='start_hls_stream'),

        path('stream/hls/stop/<int:machine_id>/',
             views_streaming.stop_hls_stream,
             name='stop_hls_stream'),

        path('stream/hls/status/<int:machine_id>/',
             views_streaming.check_stream_status,
             name='check_stream_status'),

        path('stream/hls/list/',
             views_streaming.list_active_streams,
             name='list_active_streams'),

        path('stream/hls/stop-all/',
             views_streaming.stop_all_streams,
             name='stop_all_streams'),

        path('stream/health/',
             views_streaming.stream_health_check,
             name='stream_health_check'),
    ]
