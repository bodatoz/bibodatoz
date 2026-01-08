from django.urls import path

from apps.supervisor import views_profile
from . import views

app_name = 'supervisor'

urlpatterns = [
    # ============================================
    # DASHBOARD
    # ============================================
    path('', views.dashboard, name='dashboard'),

    # Profile URLs
    path('profile/', views_profile.profile_view, name='profile_view'),
    path('profile/edit/', views_profile.profile_edit, name='profile_edit'),
    path('profile/change-password/',
         views_profile.change_password, name='change_password'),
    path('profile/upload-document/',
         views_profile.upload_document, name='upload_document'),
    path('profile/delete-document/<int:doc_id>/',
         views_profile.delete_document, name='delete_document'),
    path('profile/delete-signature/',  # ✅ NEW
         views_profile.delete_signature, name='delete_signature'),
    # ==================== PRODUCTIONS TEAMS MANAGEMENT ====================
    path('teams/', views.teams_list, name='teams_list'),
    path('teams/<int:user_id>/profile/',
         views.team_member_profile, name='team_member_profile'),
    path('teams/<int:user_id>/upload-document/',
         views.team_upload_document, name='team_upload_document'),
    path('teams/document/<int:doc_id>/delete/',
         views.team_delete_document, name='team_delete_document'),


    # ==================== MAINTENANCE TEAMS (NEW) ====================
    path('maintenance-teams/', views.maintenance_teams_list,
         name='maintenance_teams_list'),
    path('maintenance-teams/<int:user_id>/profile/',
         views.maintenance_team_member_profile, name='maintenance_team_member_profile'),
    path('maintenance-teams/<int:user_id>/upload-document/',
         views.maintenance_team_upload_document, name='maintenance_team_upload_document'),
    path('maintenance-teams/document/<int:doc_id>/delete/',
         views.maintenance_team_delete_document, name='maintenance_team_delete_document'),

    # Head Departments Teams
    path('head-departments/', views.head_departments_teams_list,
         name='head_departments_teams_list'),
    path('head-departments/<int:user_id>/', views.head_department_member_profile,
         name='head_department_member_profile'),
    path('head-departments/<int:user_id>/upload-document/',
         views.head_dept_upload_document, name='head_dept_upload_document'),
    path('head-departments/delete-document/<int:doc_id>/',
         views.head_dept_delete_document, name='head_dept_delete_document'),

    # NEW: Production Monitoring URLs
    path('jobs/', views.jobs_list, name='jobs_list'),
    path('jobs/<str:job_number>/progress/',
         views.job_progress_detail, name='job_progress_detail'),
    path('live-monitor/', views.live_monitor, name='live_monitor'),
    # ============================================
    # FINANCIAL DASHBOARD (NEW)
    # ============================================
    path('financial/', views.financial_dashboard, name='financial_dashboard'),
    path('api/financial-overview/', views.api_financial_overview,
         name='api_financial_overview'),

    # ============================================
    # MACHINE ACTIVITY API (NEW)
    # ============================================
    path('api/machine-activity-today/', views.api_machine_activity_today,
         name='api_machine_activity_today'),

    # ============================================
    # JOB SEARCH AUTOCOMPLETE API (NEW)
    # ============================================
    path('api/search-jobs/', views.api_search_jobs, name='api_search_jobs'),
    # ============================================
    # DASHBOARD CHART APIS (NEW)
    # ============================================
    path('api/monthly-jobs-chart/', views.api_monthly_jobs_chart,
         name='api_monthly_jobs_chart'),
    path('api/top-jobs-ranking/', views.api_top_jobs_ranking,
         name='api_top_jobs_ranking'),
    path('api/activity-center/', views.api_activity_center,
         name='api_activity_center'),

    # ============================================
    # PRODUCT SIZE MANAGER (NEW - Multi Product)
    # ============================================
    # === Product Size Manager ===
    path('product-sizes/', views.product_size_manager,
         name='product_size_manager'),
    path('product-sizes/create/', views.product_size_create,
         name='product_size_create'),

    # Update & Delete (Aksi Form)
    path('product-sizes/<int:pk>/update/',
         views.product_size_update, name='product_size_update'),
    path('product-sizes/<int:pk>/toggle/',
         views.product_size_toggle_status, name='product_size_toggle_status'),

    # API Detail (INI YANG HILANG / MENYEBABKAN ERROR 404)
    path('api/product-size/<int:pk>/', views.product_size_detail_api,
         name='product_size_detail_api'),



    # ============================================
    # MATERIAL LINKS MANAGEMENT
    # ============================================
    path('material-links/', views.material_links_list, name='material_links_list'),
    path('material-links/create/', views.material_link_create,
         name='material_link_create'),
    path('material-links/<int:pk>/delete/',
         views.material_link_delete, name='material_link_delete'),
    path('material-links/<int:pk>/set-default/',
         views.material_link_set_default, name='material_link_set_default'),

    # ============================================
    # PRICE CALCULATOR
    # ============================================
    path('price-calculator/', views.price_calculator, name='price_calculator'),
    path('price-calculator/calculate/',
         views.calculate_price, name='calculate_price'),
    path('price-calculator/save-draft/',
         views.save_as_draft, name='save_as_draft'),

    # ============================================
    # DRAFT MANAGEMENT
    # ============================================
    path('drafts/', views.drafts_list, name='drafts_list'),
    path('drafts/<int:pk>/', views.draft_detail, name='draft_detail'),
    path('drafts/<int:pk>/approve/', views.draft_approve, name='draft_approve'),
    path('drafts/<int:pk>/delete/', views.draft_delete, name='draft_delete'),

    # ============================================
    # SAVED JOBS
    # ============================================
    path('saved-jobs/', views.saved_jobs_list, name='saved_jobs_list'),
    path('saved-jobs/<str:job_number>/',
         views.saved_jobs_detail, name='saved_jobs_detail'),
    path('saved-jobs/<str:job_number>/variance/',
         views.variance_analysis, name='variance_analysis'),
    path('saved-jobs/<str:job_number>/revert/',
         views.revert_to_draft, name='revert_to_draft'),
    path('saved-jobs/<str:job_number>/send-to-production/',
         views.send_to_production, name='send_to_production'),
    # Production Status Tracking
    path('jobs/refresh/<str:job_number>/',
         views.refresh_production_status,
         name='refresh_production_status'),

    path('jobs/batch-sync/',
         views.batch_sync_production_status,
         name='batch_sync_production_status'),

    # PDF EXPORT
    # ============================================
    path('saved-jobs/<str:job_number>/pdf/',
         views.export_job_pdf, name='export_job_pdf'),

    # ============================================
    # API ENDPOINTS
    # ============================================
    path('api/material-price/', views.api_get_material_price,
         name='api_get_material_price'),
    path('api/book-type-materials/', views.api_book_type_materials,
         name='api_book_type_materials'),
    path('api/drafts/<int:pk>/recalculate/',
         views.api_recalculate_draft, name='api_recalculate_draft'),
    path('api/budget/<str:job_number>/',
         views.api_product_budget_info,
         name='api_product_budget_info'),

    path('api/budget/<str:job_number>/materials/',
         views.api_job_materials,
         name='api_job_materials'),



    # General Requisition Approval (Supervisor - 1 Level)
    path('gr-approval/', views.gr_approval_list, name='gr_approval_list'),
    path('gr-approval/<str:gr_number>/',
         views.gr_approval_detail, name='gr_approval_detail'),
    path('gr-approval/<str:gr_number>/approve/',
         views.gr_approve_action, name='gr_approve_action'),
    path('gr-approval/<str:gr_number>/decline/',
         views.gr_decline_action, name='gr_decline_action'),
    path('api/pending-gr-count/', views.get_pending_gr_count,
         name='get_pending_gr_count'),

    # Purchase Order Approval (Manager - 1 Level)
    path('po-approval/', views.po_approval_list, name='po_approval_list'),
    path('po-approval/<str:po_number>/',
         views.po_approval_detail, name='po_approval_detail'),
    path('po-approval/<str:po_number>/approve/',
         views.po_approve_action, name='po_approve_action'),
    path('po-approval/<str:po_number>/decline/',
         views.po_decline_action, name='po_decline_action'),
    path('po-approval/<str:po_number>/pdf/',
         views.po_approval_pdf, name='po_approval_pdf'),
    path('api/pending-po-count/', views.get_pending_po_count,
         name='get_pending_po_count'),
    path('po-approval/export/excel/', views.po_approval_export_excel,
         name='po_approval_export_excel'),

    # Job Requisition Approval (2-Level: Supervisor → Manager)
    path('job-req-approval/', views.job_req_approval_list,
         name='job_req_approval_list'),
    path('job-req-approval/<str:req_number>/',
         views.job_req_approval_detail, name='job_req_approval_detail'),
    path('job-req-approval/<str:req_number>/approve/',
         views.job_req_approve_action, name='job_req_approve_action'),
    path('job-req-approval/<str:req_number>/reject/',
         views.job_req_reject_action, name='job_req_reject_action'),
    # ✅ NEW: PDF View
    path('job-requisition/approval/<str:req_number>/pdf/',
         views.job_req_pdf_view,
         name='job_req_pdf_view'),
    path('api/pending-job-req-count/', views.get_pending_job_req_count,
         name='get_pending_job_req_count'),

    # Indirect Requisition Approval (2-Level: Supervisor → Manager)
    path('indirect-req-approval/', views.indirect_req_approval_list,
         name='indirect_req_approval_list'),
    path('indirect-req-approval/<str:req_number>/',
         views.indirect_req_approval_detail, name='indirect_req_approval_detail'),
    path('indirect-req-approval/<str:req_number>/approve/',
         views.indirect_req_approve_action, name='indirect_req_approve_action'),
    path('indirect-req-approval/<str:req_number>/reject/',
         views.indirect_req_reject_action, name='indirect_req_reject_action'),
    path('api/pending-indirect-req-count/', views.get_pending_indirect_req_count,
         name='get_pending_indirect_req_count'),

    # ==================== ANALYTICS V2 ====================
    path('analytics/', views.analytics_dashboard_v2,
         name='analytics_dashboard_v2'),

    # Overview APIs
    path('api/overview/monthly-production/', views.api_overview_monthly_production,
         name='api_overview_monthly_production'),
    path('api/overview/machine-utilization/', views.api_overview_machine_utilization,
         name='api_overview_machine_utilization'),
    path('api/overview/budget-summary/', views.api_overview_budget_summary,
         name='api_overview_budget_summary'),

    # Job Analysis API
    path('api/job-analysis/', views.api_job_analysis, name='api_job_analysis'),

    # Operator Performance API
    path('api/operator-performance/', views.api_operator_performance,
         name='api_operator_performance'),
]
