from django.urls import path

from apps.keuangan import views_profile
from . import views, views_requisition, views_cogm

app_name = 'keuangan'

urlpatterns = [
    # Dashboard
    path('', views.dashboard, name='dashboard'),
    path('dashboard/', views.dashboard, name='dashboard'),
    # Activity Center API
    path('api/activity-center/', views.api_activity_center,
         name='api_activity_center'),
    # Profile URLs
    path('profile/', views_profile.profile_view, name='profile_view'),
    path('profile/edit/', views_profile.profile_edit, name='profile_edit'),
    path('profile/change-password/',
         views_profile.change_password, name='change_password'),
    path('profile/upload-document/',
         views_profile.upload_document, name='upload_document'),
    path('profile/delete-document/<int:doc_id>/',
         views_profile.delete_document, name='delete_document'),

    # Employee Rates (Legacy)
    path('employee-rates/', views.employee_rates, name='employee_rates'),
    path('employee-rates/update/<int:employee_id>/',
         views.update_employee_rate, name='update_employee_rate'),

    # Work Schedule Configuration
    path('work-schedule/', views.work_schedule_list, name='work_schedule_list'),
    path('work-schedule/create/', views.work_schedule_create,
         name='work_schedule_create'),
    path('work-schedule/edit/<int:schedule_id>/',
         views.work_schedule_edit, name='work_schedule_edit'),
    path('work-schedule/delete/<int:schedule_id>/',
         views.work_schedule_delete, name='work_schedule_delete'),

    # Employee Salaries
    path('salaries/', views.employee_salaries, name='employee_salaries'),
    path('salaries/create/', views.salary_create, name='salary_create'),
    path('salaries/edit/<int:salary_id>/',
         views.salary_edit, name='salary_edit'),
    path('salaries/delete/<int:salary_id>/',
         views.salary_delete, name='salary_delete'),
    path('salaries/bulk-create/', views.salary_bulk_create,
         name='salary_bulk_create'),

    # Salary History
    path('salary-history/', views.salary_history, name='salary_history'),

    # ==================== GENERAL REQUISITION ====================
    path('requisition/gr/', views_requisition.general_requisition_list,
         name='gr_list'),
    path('requisition/gr/<str:gr_number>/',
         views_requisition.general_requisition_detail, name='gr_detail'),
    path('requisition/gr/<str:gr_number>/approve/',
         views_requisition.general_requisition_approve, name='gr_approve'),
    path('requisition/gr/<str:gr_number>/decline/',
         views_requisition.general_requisition_decline, name='gr_decline'),

    # ==================== PURCHASE ORDER ====================
    path('requisition/po/', views_requisition.purchase_order_list,
         name='po_list'),
    path('requisition/po/create/<str:gr_number>/',
         views_requisition.purchase_order_create_from_gr, name='po_create_from_gr'),
    path('requisition/po/<str:po_number>/',
         views_requisition.purchase_order_detail, name='po_detail'),
    path('po/<str:po_number>/pdf/',
         views_requisition.purchase_order_pdf, name='po_pdf'),
    path('requisition/po/<str:po_number>/submit/',
         views_requisition.purchase_order_submit, name='po_submit'),
    path('requisition/po/<str:po_number>/approve/',
         views_requisition.purchase_order_approve, name='po_approve'),
    path('requisition/po/<str:po_number>/decline/',
         views_requisition.purchase_order_decline, name='po_decline'),
    path('po/<str:po_number>/verify/',
         views.po_verify_approval,
         name='po_verify'),

    # ==================== WORK IN PROCESS (WIP) ====================
    path('wip-report/', views.wip_report_dashboard, name='wip_report_dashboard'),
    # Indirect Materials
    path('wip-report/indirect/', views.indirect_material_report,
         name='indirect_material_report'),
    path('wip-report/<str:job_number>/',
         views.wip_report_detail, name='wip_report_detail'),

    # AJAX
    path('ajax/get-jobs/', views.ajax_get_jobs, name='ajax_get_jobs'),

    # Dashboard Export
    path('wip-report/export/excel/', views.wip_report_export_excel,
         name='wip_report_export_excel'),
    path('wip-report/export/pdf/', views.wip_report_export_pdf,
         name='wip_report_export_pdf'),

    # Detail Export
    path('wip-report/<str:job_number>/export/excel/',
         views.wip_report_detail_export_excel, name='wip_report_detail_export_excel'),
    path('wip-report/<str:job_number>/export/pdf/',
         views.wip_report_detail_export_pdf, name='wip_report_detail_export_pdf'),

    # COGM Calculation URLs
    path('cogm/', views_cogm.cogm_calculation_list, name='cogm_calculation_list'),
    path('cogm/create/<str:job_number>/',
         views_cogm.cogm_calculation_create, name='cogm_calculation_create'),
    path('cogm/<str:calculation_number>/',
         views_cogm.cogm_calculation_detail, name='cogm_calculation_detail'),
    path('cogm/<str:calculation_number>/save/',
         views_cogm.cogm_calculation_save, name='cogm_calculation_save'),
    path('cogm/<str:calculation_number>/delete/',
         views_cogm.cogm_calculation_delete, name='cogm_calculation_delete'),

    # ==================== VARIANCE ANALYSIS ====================
    path('variance/', views_cogm.variance_analysis_list,
         name='variance_analysis_list'),
    path('variance/dashboard/', views_cogm.variance_dashboard,
         name='variance_dashboard'),
    path('variance/<str:job_number>/',
         views_cogm.variance_analysis_detail,
         name='variance_analysis_detail'),

    # AJAX for variance
    path('ajax/variance-chart/<str:job_number>/',
         views_cogm.ajax_variance_chart_data,
         name='ajax_variance_chart_data'),

    # AJAX endpoints
    path('ajax/filter-indirect-material/', views_cogm.ajax_filter_indirect_material,
         name='ajax_filter_indirect_material'),
    path('ajax/get-job-values/', views_cogm.ajax_get_job_values,
         name='ajax_get_job_values'),
    path('ajax/get-work-schedule/', views.get_work_schedule_ajax,
         name='get_work_schedule_ajax'),
]
