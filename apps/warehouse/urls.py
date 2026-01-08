from django.urls import path
from . import views, views_requisition
from . import views_profile
app_name = 'warehouse'

urlpatterns = [
    # Dashboard
    path('dashboard/', views.dashboard, name='dashboard'),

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

    # Categories
    path('categories/', views.categories_list, name='categories_list'),
    path('categories/create/', views.category_create, name='category_create'),
    path('categories/<str:code>/edit/',
         views.category_edit, name='category_edit'),
    path('categories/<str:code>/delete/',
         views.category_delete, name='category_delete'),

    # Suppliers
    path('suppliers/', views.suppliers_list, name='suppliers_list'),
    path('suppliers/create/', views.supplier_create, name='supplier_create'),
    path('suppliers/<str:code>/edit/', views.supplier_edit, name='supplier_edit'),
    path('suppliers/<str:code>/delete/',
         views.supplier_delete, name='supplier_delete'),

    # Locations
    path('locations/', views.locations_list, name='locations_list'),
    path('locations/create/', views.location_create, name='location_create'),
    path('locations/<str:code>/edit/', views.location_edit, name='location_edit'),
    path('locations/<str:code>/delete/',
         views.location_delete, name='location_delete'),

    # Items
    path('items/', views.items_list, name='items_list'),
    path('items/create/', views.item_create, name='item_create'),
    path('items/<str:sku>/edit/', views.item_edit, name='item_edit'),
    path('items/<str:sku>/delete/', views.item_delete, name='item_delete'),
    path('item/<str:sku>/movements/',
         views.item_movement_detail, name='item_movement'),


    # Production Return Management
    path('production-return/', views.production_return_list,
         name='production_return_list'),
    path('production-return/create/', views.production_return_create,
         name='production_return_create'),
    path('production-return/<str:return_number>/',
         views.production_return_detail, name='production_return_detail'),
    path('production-return/<str:return_number>/submit/',
         views.production_return_submit, name='production_return_submit'),
    path('production-return/<str:return_number>/approve/',
         views.production_return_approve, name='production_return_approve'),
    path('production-return/<str:return_number>/reject/',
         views.production_return_reject, name='production_return_reject'),
    path('production-return/<str:return_number>/complete/',
         views.production_return_complete, name='production_return_complete'),
    path('production-return/<str:return_number>/cancel/',
         views.production_return_cancel, name='production_return_cancel'),

    # Job Material Movement Report
    path('job-material-movement/', views.job_material_movement_list,
         name='job_material_movement_list'),
    path('job-material-movement/<str:job_number>/',
         views.job_material_movement_detail, name='job_material_movement_detail'),
    path('job-material-movement/<str:job_number>/print/',
         views.job_material_movement_print, name='job_material_movement_print'),

    # ============================================================
    # WAREHOUSE REPORTS DASHBOARD
    # ============================================================
    path('reports/dashboard/', views.warehouse_reports_dashboard,
         name='warehouse_reports_dashboard'),

    # Stock Card Report (FIFO Tracking)
    path('reports/stock-card/', views.stock_card_report, name='stock_card_report'),
    path('reports/stock-card/export/pdf/',
         views.stock_card_export_pdf, name='stock_card_export_pdf'),
    path('reports/stock-card/export/excel/',
         views.stock_card_export_excel, name='stock_card_export_excel'),

    # Low Stock Report
    path('reports/low-stock-alert/', views.low_stock_alert_report,
         name='low_stock_alert_report'),
    path('reports/low-stock-alert/export/pdf/',
         views.low_stock_alert_export_pdf, name='low_stock_alert_export_pdf'),


    # Stock Adjustment Management (SUPERADMIN ONLY)
    path('stock-adjustment/', views.stock_adjustment_list,
         name='stock_adjustment_list'),
    path('stock-adjustment/create/', views.stock_adjustment_create,
         name='stock_adjustment_create'),
    path('stock-adjustment/<str:adjustment_number>/',
         views.stock_adjustment_detail, name='stock_adjustment_detail'),
    path('stock-adjustment/<str:adjustment_number>/submit/',
         views.stock_adjustment_submit, name='stock_adjustment_submit'),
    path('stock-adjustment/<str:adjustment_number>/approve/',
         views.stock_adjustment_approve, name='stock_adjustment_approve'),
    path('stock-adjustment/<str:adjustment_number>/reject/',
         views.stock_adjustment_reject, name='stock_adjustment_reject'),
    path('stock-adjustment/<str:adjustment_number>/cancel/',
         views.stock_adjustment_cancel, name='stock_adjustment_cancel'),


    # ============================================================
    # GENERAL REQUISITION URLS
    # ============================================================
    path('general-requisition/', views_requisition.general_requisition_list,
         name='general_requisition_list'),
    path('general-requisition/create/', views_requisition.general_requisition_create,
         name='general_requisition_create'),
    path('general-requisition/<str:gr_number>/',
         views_requisition.general_requisition_detail, name='general_requisition_detail'),
    path('general-requisition/<str:gr_number>/submit/',
         views_requisition.general_requisition_submit, name='general_requisition_submit'),
    path('general-requisition/<str:gr_number>/delete/',
         views_requisition.general_requisition_delete, name='general_requisition_delete'),
    path('gr/<str:gr_number>/verify/',
         views.general_requisition_verify,
         name='general_requisition_verify'),
    path('general-requisition/<str:gr_number>/pdf/',
         views_requisition.general_requisition_pdf,
         name='general_requisition_pdf'),

    # ============================================================
    # PURCHASE ORDER URLS
    # ============================================================
    path('purchase-order/', views_requisition.purchase_order_list,
         name='purchase_order_list'),
    path('purchase-order/create-from-gr/<str:gr_number>/',
         views_requisition.purchase_order_create_from_gr, name='purchase_order_create_from_gr'),
    path('purchase-order/<str:po_number>/',
         views_requisition.purchase_order_detail, name='purchase_order_detail'),
    path('purchase-order/<str:po_number>/submit/',
         views_requisition.purchase_order_submit, name='purchase_order_submit'),
    path('purchase-order/<str:po_number>/approve/',
         views_requisition.purchase_order_approve, name='purchase_order_approve'),
    path('purchase-order/<str:po_number>/decline/',
         views_requisition.purchase_order_decline, name='purchase_order_decline'),

    # ============================================================
    # INCOMING GOODS URLS
    # ============================================================
    path('incoming-goods/', views_requisition.incoming_goods_list,
         name='incoming_goods_list'),
    path('incoming-goods/<str:po_number>/receive/',
         views_requisition.incoming_goods_receive, name='incoming_goods_receive'),
    path('incoming-goods/<str:po_number>/print-grn/',
         views_requisition.incoming_goods_print_grn, name='incoming_goods_print_grn'),


    #   URL DAN VIEWS GRN HANYA UNTUK MENCETAK PRINT DARI HASIL PURCHASE ORDER SAJA, TIDAK BISA IMPACT KE STOK #
    path('grn/', views.grn_list, name='grn_list'),
    path('grn/<str:grn_number>/', views.grn_detail, name='grn_detail'),

    # ============================================================
    # JOB REQUISITION URLS (2-LEVEL APPROVAL)
    # ============================================================

    # List & Create
    path('job-requisition/',
         views_requisition.job_requisition_list,
         name='job_requisition_list'),

    path('job-requisition/create/',
         views_requisition.job_requisition_create,
         name='job_requisition_create'),

    # Detail & Submit
    path('job-requisition/<str:req_number>/',
         views_requisition.job_requisition_detail,
         name='job_requisition_detail'),

    path('job-requisition/<str:req_number>/submit/',
         views_requisition.job_requisition_submit,
         name='job_requisition_submit'),

    path('job-requisition/<str:req_number>/delete/',  # ✅ NEW
         views_requisition.job_requisition_delete,
         name='job_requisition_delete'),

    path('job-requisition/<str:req_number>/pdf/',  # ✅ NEW
         views_requisition.job_requisition_pdf,
         name='job_requisition_pdf'),

    path('job-req/<str:req_number>/verify/',  # ✅ NEW
         views_requisition.job_requisition_verify,
         name='job_requisition_verify'),

    # ============================================================
    # INDIRECT REQUISITION URLS (2-LEVEL APPROVAL)
    # ============================================================

    # List & Create
    path('indirect-requisition/',
         views_requisition.indirect_requisition_list,
         name='indirect_requisition_list'),

    path('indirect-requisition/create/',
         views_requisition.indirect_requisition_create,
         name='indirect_requisition_create'),

    # Detail & Submit
    path('indirect-requisition/<str:req_number>/',
         views_requisition.indirect_requisition_detail,
         name='indirect_requisition_detail'),

    path('indirect-requisition/<str:req_number>/submit/',
         views_requisition.indirect_requisition_submit,
         name='indirect_requisition_submit'),

    # LEVEL 1 APPROVAL (Supervisor)
    path('indirect-requisition/<str:req_number>/approve-supervisor/',
         views_requisition.indirect_requisition_approve_supervisor,
         name='indirect_requisition_approve_supervisor'),

    path('indirect-requisition/<str:req_number>/reject-supervisor/',
         views_requisition.indirect_requisition_reject_supervisor,
         name='indirect_requisition_reject_supervisor'),

    # LEVEL 2 APPROVAL (Manager - Final)
    path('indirect-requisition/<str:req_number>/approve-manager/',
         views_requisition.indirect_requisition_approve_manager,
         name='indirect_requisition_approve_manager'),

    path('indirect-requisition/<str:req_number>/reject-manager/',
         views_requisition.indirect_requisition_reject_manager,
         name='indirect_requisition_reject_manager'),
    # Di bagian API URLS FOR REQUISITION
    path('api/indirect-items/<str:category_type>/',
         views_requisition.api_get_indirect_items_by_category,
         name='api_get_indirect_items_by_category'),

    # ============================================================
    # OUTGOING GOODS URLS (Updated untuk Job & Indirect)
    # ============================================================
    path('outgoing-goods/', views_requisition.outgoing_goods_list,
         name='outgoing_goods_list'),
    path('outgoing-goods/job/<str:req_number>/process/',
         views_requisition.outgoing_goods_process, name='outgoing_goods_process'),
    path('outgoing-goods/indirect/<str:req_number>/process/',
         views_requisition.outgoing_goods_process_indirect, name='outgoing_goods_process_indirect'),

    # ============================================================
    # INDIRECT MATERIAL COST REPORT (Updated - dari Requisition)
    # ============================================================
    path('reports/indirect-material-cost/',
         views_requisition.indirect_material_cost_report, name='indirect_material_cost_report'),

    # ============================================================
    # API URLS FOR REQUISITION
    # ============================================================
    path('api/gr/<str:gr_number>/items/',
         views_requisition.api_get_gr_items, name='api_get_gr_items'),
    path('api/jobs-search/', views_requisition.api_search_jobs,
         name='api_search_jobs'),

    # ============================================================
    # AJAX / API ENDPOINTS - ORDER MATTERS!
    # ============================================================

    # SPECIFIC endpoints dulu (more specific patterns first)
    path('api/stock/current/', views.get_current_stock_ajax,
         name='get_current_stock_ajax'),  # <-- Pindahkan ke ATAS

    path('api/job/<str:job_number>/issued-materials/',
         views.get_job_issued_materials, name='get_job_issued_materials'),

    # GENERIC endpoints di bawah (less specific patterns last)
    path('api/item/<str:sku>/', views.api_get_item_details,
         name='api_get_item_details'),

    path('api/stock/<str:sku>/<str:location_code>/',
         views.api_get_stock_by_location, name='api_get_stock_by_location'),
]
