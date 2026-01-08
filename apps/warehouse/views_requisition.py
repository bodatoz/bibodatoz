"""
Views untuk workflow requisition baru:
- General Requisition
- Purchase Order
- Incoming Goods
- Job Requisition
- Outgoing Goods
"""
from django.urls import reverse
from apps.warehouse.utils.pdf_generators import generate_gr_pdf
from .models import Item, JobRequisition, JobRequisitionItem, Stock, StockBatch, StockTransaction
from django.db.models.functions import Coalesce
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum, Q, F, Prefetch
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone
from decimal import Decimal, InvalidOperation
import json
# Import Job model from admin_produksi app
from apps.admin_produksi.models import Job
from .models_requisition import (
    GeneralRequisition, GeneralRequisitionItem, IndirectRequisition, IndirectRequisitionItem,
    PurchaseOrder, PurchaseOrderItem,
    JobRequisition, JobRequisitionItem,
)
from .models import GRNItem, GoodsReceiptNote, Item, Supplier, Stock, WarehouseLocation, StockBatch
from apps.admin_produksi.models import Job
from .helpers import (
    check_can_approve_indirect_req_supervisor, check_can_approve_indirect_req_manager, check_can_create_indirect_req, check_warehouse_staff, check_can_create_gr, check_can_approve_gr,
    check_can_create_po, check_can_approve_po,
    check_can_create_job_req, check_can_approve_job_req_supervisor, check_can_approve_job_req_manager,
    check_superadmin,
    generate_gr_number, generate_irq_number, generate_po_number, generate_req_number, generate_grn_number
)


def check_acces_warehouse(user):
    """Helper function to check if user is warehouse admin or superadmin"""
    return user.role == 'warehouse_admin' or user.is_superuser or user.role == 'superadmin' or user.role == 'admin' or user.role == 'supervisor'


def check_warehouse_admin(user):
    """Helper function to check if user is warehouse admin or superadmin"""
    return user.role == 'warehouse_admin' or user.is_superuser or user.role == 'superadmin'

# ============================================================
# GENERAL REQUISITION VIEWS
# ============================================================


@login_required
def general_requisition_list(request):
    """List all General Requisitions"""
    if not check_can_create_gr(request.user) and not check_can_approve_gr(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    jenis_filter = request.GET.get('jenis', '')

    grs = GeneralRequisition.objects.select_related(
        'created_by', 'approved_by', 'declined_by'
    ).all().order_by('-created_at')

    if search_query:
        grs = grs.filter(
            Q(gr_number__icontains=search_query) |
            Q(created_by_fullname__icontains=search_query)
        )

    if status_filter:
        grs = grs.filter(status=status_filter)

    if jenis_filter:
        grs = grs.filter(jenis_permintaan=jenis_filter)

    # Calculate stats
    stats = {
        'total': grs.count(),
        'draft': grs.filter(status='draft').count(),
        'pending': grs.filter(status='pending_approval').count(),
        'approved': grs.filter(status='approved').count(),
        'declined': grs.filter(status='declined').count(),
    }

    # Add item counts
    grs_with_details = []
    for gr in grs:
        grs_with_details.append({
            'gr': gr,
            'total_items': gr.get_total_items(),
        })

    context = {
        'grs': grs_with_details,
        'stats': stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'jenis_filter': jenis_filter,
        'STATUS_CHOICES': GeneralRequisition.STATUS_CHOICES,
        'JENIS_CHOICES': GeneralRequisition.JENIS_PERMINTAAN_CHOICES,
        'can_create': check_can_create_gr(request.user),
        'can_approve': check_can_approve_gr(request.user),
    }

    return render(request, 'warehouse/gr_list.html', context)


@login_required
def general_requisition_create(request):
    """Create new General Requisition"""
    if not check_can_create_gr(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk membuat General Requisition.')
        return redirect('warehouse:general_requisition_list')

    items = Item.objects.filter(is_active=True).select_related(
        'category').order_by('name')

    if request.method == 'POST':
        try:
            with transaction.atomic():
                gr_number = request.POST.get('gr_number', '').strip().upper()
                jenis_permintaan = request.POST.get('jenis_permintaan')

                # Validation
                if not gr_number or not jenis_permintaan:
                    messages.error(
                        request, 'GR Number dan Jenis Permintaan wajib diisi!')
                    return redirect('warehouse:general_requisition_create')

                # Check duplicate
                if GeneralRequisition.objects.filter(gr_number=gr_number).exists():
                    messages.error(
                        request, f'GR Number "{gr_number}" sudah digunakan!')
                    return redirect('warehouse:general_requisition_create')

                # Create GR
                gr = GeneralRequisition.objects.create(
                    gr_number=gr_number,
                    jenis_permintaan=jenis_permintaan,
                    created_by=request.user,
                    created_by_role=request.user.role,
                    created_by_fullname=request.user.full_name,
                    status='draft'
                )

                # Parse items
                items_data = request.POST.get('items_data', '[]')
                items_list = json.loads(items_data)

                if not items_list:
                    messages.error(request, 'Minimal harus ada 1 item!')
                    gr.delete()
                    return redirect('warehouse:general_requisition_create')

                # Create GR items
                for item_data in items_list:
                    item = get_object_or_404(Item, sku=item_data['sku'])

                    GeneralRequisitionItem.objects.create(
                        gr=gr,
                        item=item,
                        quantity_requested=Decimal(item_data['quantity']),
                        notes=item_data.get('notes', '')
                    )

                messages.success(
                    request, f'✓ General Requisition {gr_number} berhasil dibuat! Status: Draft')
                return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('warehouse:general_requisition_create')

    # Suggest GR number
    suggested_gr_number = generate_gr_number()

    context = {
        'items': items,
        'suggested_gr_number': suggested_gr_number,
        'JENIS_CHOICES': GeneralRequisition.JENIS_PERMINTAAN_CHOICES,
    }

    return render(request, 'warehouse/gr_form.html', context)


@login_required
def general_requisition_detail(request, gr_number):
    """
    ✅ UPDATED: Detail General Requisition - Removed approval actions
    Approval will be done in supervisor app
    """
    if not check_can_create_gr(request.user) and not check_can_approve_gr(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    gr = get_object_or_404(
        GeneralRequisition.objects.select_related(
            'created_by', 'approved_by', 'declined_by'),
        gr_number=gr_number
    )

    items = gr.items.select_related('item').all()

    # Build timeline
    timeline = [
        {
            'status': 'draft',
            'label': 'Draft Created',
            'timestamp': gr.created_at,
            'user': gr.created_by,
            'completed': True,
            'icon': 'fa-file-alt',
            'color': 'gray',
        }
    ]

    if gr.status in ['pending_approval', 'approved', 'declined']:
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted with Digital Signature',
            'timestamp': gr.created_at,  # or add submitted_at field
            'user': gr.created_by,
            'completed': True,
            'icon': 'fa-signature',
            'color': 'blue',
        })

    if gr.status in ['pending_approval', 'approved', 'declined']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Pending Supervisor Approval',
            'timestamp': None,
            'user': None,
            'completed': gr.status in ['approved', 'declined'],
            'icon': 'fa-hourglass-half',
            'color': 'yellow',
        })

    if gr.status == 'approved':
        timeline.append({
            'status': 'approved',
            'label': 'Approved by Supervisor',
            'timestamp': gr.approved_at,
            'user': gr.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'green',
        })

    if gr.status == 'declined':
        timeline.append({
            'status': 'declined',
            'label': 'Declined by Supervisor',
            'timestamp': gr.declined_at,
            'user': gr.declined_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'red',
        })

    context = {
        'gr': gr,
        'items': items,
        'timeline': timeline,
        # ✅ REMOVED: can_approve flag - approval now in supervisor app only
    }

    return render(request, 'warehouse/gr_detail.html', context)


@login_required
@require_POST
def general_requisition_submit(request, gr_number):
    """
    ✅ UPDATED: Submit GR for approval with digital signature
    """
    if not check_can_create_gr(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk submit GR.')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)

    # Only creator can submit
    if gr.created_by != request.user:
        messages.error(
            request, 'Anda hanya bisa submit GR yang Anda buat sendiri.')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    # ✅ Get signature data
    signature_data = request.POST.get('signature_data', '')

    # ✅ Validate signature
    if not signature_data or not signature_data.startswith('data:image'):
        messages.error(
            request, '❌ Digital signature is required to submit GR!')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    # ✅ Validate signature is not blank (minimum size check)
    try:
        import base64
        if 'base64,' in signature_data:
            sig_data = signature_data.split('base64,')[1]
            decoded = base64.b64decode(sig_data)
            if len(decoded) < 1000:  # Minimum 1KB to prevent blank signatures
                messages.error(
                    request, '❌ Please provide a valid signature (signature appears blank)')
                return redirect('warehouse:general_requisition_detail', gr_number=gr_number)
    except Exception as e:
        messages.error(request, f'❌ Invalid signature data: {str(e)}')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    # ✅ Save signature and submit
    if gr.can_be_submitted():
        gr.submitter_signature = signature_data
        gr.status = 'pending_approval'
        gr.save()

        messages.success(
            request,
            f'✓ GR {gr_number} successfully submitted for supervisor approval with digital signature!'
        )
    else:
        messages.error(
            request,
            'GR tidak dapat disubmit. Pastikan ada item dan status masih draft.'
        )

    return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

# apps/warehouse/views_requisition.py


@login_required
def general_requisition_pdf(request, gr_number):
    """
    Generate PDF for General Requisition
    Supports both view and download mode
    """
    if not check_can_create_gr(request.user) and not check_can_approve_gr(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    gr = get_object_or_404(
        GeneralRequisition.objects.select_related(
            'created_by', 'approved_by', 'declined_by'
        ),
        gr_number=gr_number
    )

    # Only allow PDF for non-draft status
    if gr.status == 'draft':
        messages.warning(
            request,
            '⚠️ Cannot generate PDF for draft GR. Please submit for approval first.'
        )
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    # Generate PDF
    pdf_data = generate_gr_pdf(gr, request=request)

    # Check if download mode or view mode
    download_mode = request.GET.get('download', '0') == '1'

    # Return PDF response
    response = HttpResponse(pdf_data, content_type='application/pdf')

    if download_mode:
        # Download mode - use attachment
        response['Content-Disposition'] = f'attachment; filename="GR-{gr.gr_number}.pdf"'
    else:
        # View mode - use inline (display in browser)
        response['Content-Disposition'] = f'inline; filename="GR-{gr.gr_number}.pdf"'

    return response


@login_required
@require_POST
def general_requisition_delete(request, gr_number):
    """Delete GR (only draft status)"""
    if not check_can_create_gr(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk menghapus GR.')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)

    # Only creator can delete their own GR
    if gr.created_by != request.user:
        messages.error(
            request, 'Anda hanya bisa menghapus GR yang Anda buat sendiri.')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    # Only draft can be deleted
    if gr.status != 'draft':
        messages.error(
            request, f'GR dengan status "{gr.get_status_display()}" tidak dapat dihapus. Hanya GR dengan status Draft yang bisa dihapus.')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    try:
        with transaction.atomic():
            gr_number_deleted = gr.gr_number
            # Delete will cascade to GeneralRequisitionItem
            gr.delete()
            messages.success(
                request, f'✓ GR {gr_number_deleted} berhasil dihapus!')
            return redirect('warehouse:general_requisition_list')
    except Exception as e:
        messages.error(request, f'Error saat menghapus GR: {str(e)}')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)


# ============================================================
# PURCHASE ORDER VIEWS
# ============================================================

@login_required
def purchase_order_list(request):
    """List all Purchase Orders"""
    if not check_can_create_po(request.user) and not check_can_approve_po(request.user) and not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    supplier_filter = request.GET.get('supplier', '')

    pos = PurchaseOrder.objects.select_related(
        'gr', 'supplier', 'created_by', 'approved_by'
    ).all().order_by('-created_at')

    if search_query:
        pos = pos.filter(
            Q(po_number__icontains=search_query) |
            Q(gr__gr_number__icontains=search_query)
        )

    if status_filter:
        pos = pos.filter(status=status_filter)

    if supplier_filter:
        pos = pos.filter(supplier__code=supplier_filter)

    # Calculate stats
    stats = {
        'total': pos.count(),
        'draft': pos.filter(status='draft').count(),
        'pending': pos.filter(status='pending_approval').count(),
        'approved': pos.filter(status='approved').count(),
        'partial': pos.filter(status='partial').count(),
        'completed': pos.filter(status='completed').count(),
    }

    # Add details
    pos_with_details = []
    for po in pos:
        pos_with_details.append({
            'po': po,
            'total_items': po.get_total_items(),
            'total_amount': po.get_total_amount(),
            'received_percentage': po.get_received_percentage(),
        })

    # Get suppliers for filter
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    context = {
        'pos': pos_with_details,
        'stats': stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'supplier_filter': supplier_filter,
        'suppliers': suppliers,
        'STATUS_CHOICES': PurchaseOrder.STATUS_CHOICES,
        'can_create': check_can_create_po(request.user),
        'can_approve': check_can_approve_po(request.user),
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/po_list.html', context)


@login_required
def purchase_order_create_from_gr(request, gr_number):
    """Create PO from approved GR"""
    if not check_can_create_po(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk membuat Purchase Order.')
        return redirect('warehouse:purchase_order_list')

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)

    # Validate GR status
    if gr.status != 'approved':
        messages.error(
            request, 'Hanya GR yang sudah approved yang bisa dibuat PO!')
        return redirect('warehouse:general_requisition_detail', gr_number=gr_number)

    gr_items = gr.items.select_related('item').all()
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    if request.method == 'POST':
        try:
            with transaction.atomic():
                po_number = request.POST.get('po_number', '').strip().upper()
                supplier_code = request.POST.get('supplier')
                po_date = request.POST.get('po_date')
                expected_delivery = request.POST.get(
                    'expected_delivery_date', '').strip()
                notes = request.POST.get('notes', '').strip()

                # Validation
                if not po_number or not supplier_code or not po_date:
                    messages.error(
                        request, 'PO Number, Supplier, dan PO Date wajib diisi!')
                    return redirect('warehouse:purchase_order_create_from_gr', gr_number=gr_number)

                # Check duplicate
                if PurchaseOrder.objects.filter(po_number=po_number).exists():
                    messages.error(
                        request, f'PO Number "{po_number}" sudah digunakan!')
                    return redirect('warehouse:purchase_order_create_from_gr', gr_number=gr_number)

                supplier = get_object_or_404(Supplier, code=supplier_code)

                # Create PO
                po = PurchaseOrder.objects.create(
                    po_number=po_number,
                    gr=gr,
                    supplier=supplier,
                    po_date=po_date,
                    expected_delivery_date=expected_delivery if expected_delivery else None,
                    notes=notes,
                    created_by=request.user,
                    status='draft'
                )

                # Parse prices from JSON
                prices_data = request.POST.get('prices_data', '[]')
                prices_list = json.loads(prices_data)
                prices_dict = {p['sku']: Decimal(
                    p['unit_price']) for p in prices_list}

                # Create PO items from GR items
                for gr_item in gr_items:
                    unit_price = prices_dict.get(
                        gr_item.item.sku, Decimal('0.00'))

                    if unit_price <= 0:
                        raise ValueError(
                            f'Unit price untuk {gr_item.item.sku} harus lebih dari 0!')

                    PurchaseOrderItem.objects.create(
                        po=po,
                        item=gr_item.item,
                        quantity_ordered=gr_item.quantity_requested,
                        unit_price=unit_price,
                        notes=gr_item.notes
                    )

                # Update GR status
                gr.status = 'completed'
                gr.save()

                messages.success(
                    request, f'✓ Purchase Order {po_number} berhasil dibuat! Status: Draft')
                return redirect('warehouse:purchase_order_detail', po_number=po_number)

        except ValueError as e:
            messages.error(request, str(e))
            return redirect('warehouse:purchase_order_create_from_gr', gr_number=gr_number)
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('warehouse:purchase_order_create_from_gr', gr_number=gr_number)

    # Suggest PO number
    suggested_po_number = generate_po_number()

    context = {
        'gr': gr,
        'gr_items': gr_items,
        'suppliers': suppliers,
        'suggested_po_number': suggested_po_number,
    }

    return render(request, 'warehouse/po_form.html', context)


@login_required
def purchase_order_detail(request, po_number):
    """Detail Purchase Order"""
    if not check_can_create_po(request.user) and not check_can_approve_po(request.user) and not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            'gr', 'supplier', 'created_by', 'approved_by'),
        po_number=po_number
    )

    items = po.items.select_related('item').all()

    # Build timeline
    timeline = [
        {
            'status': 'draft',
            'label': 'PO Created',
            'timestamp': po.created_at,
            'user': po.created_by,
            'completed': True,
            'icon': 'fa-file-alt',
            'color': 'gray',
        }
    ]

    if po.status in ['pending_approval', 'approved', 'declined', 'partial', 'completed']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submitted for Approval',
            'timestamp': po.created_at,
            'user': po.created_by,
            'completed': True,
            'icon': 'fa-hourglass-half',
            'color': 'yellow',
        })

    if po.status in ['approved', 'partial', 'completed']:
        timeline.append({
            'status': 'approved',
            'label': 'Approved',
            'timestamp': po.approved_at,
            'user': po.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'green',
        })

    if po.status in ['partial', 'completed']:
        timeline.append({
            'status': 'receiving',
            'label': 'Receiving Goods',
            'timestamp': None,
            'user': None,
            'completed': po.status == 'completed',
            'icon': 'fa-truck',
            'color': 'blue' if po.status == 'partial' else 'green',
        })

    context = {
        'po': po,
        'items': items,
        'timeline': timeline,
        'total_amount': po.get_total_amount(),
        'received_percentage': po.get_received_percentage(),
        'can_approve': check_can_approve_po(request.user),
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/po_detail.html', context)


@login_required
@require_POST
def purchase_order_submit(request, po_number):
    """Submit PO for approval"""
    if not check_can_create_po(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk submit PO.')
        return redirect('warehouse:purchase_order_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    if po.submit_for_approval():
        messages.success(
            request, f'✓ PO {po_number} berhasil disubmit untuk approval!')
    else:
        messages.error(request, 'PO tidak dapat disubmit.')

    return redirect('warehouse:purchase_order_detail', po_number=po_number)


@login_required
@require_POST
def purchase_order_approve(request, po_number):
    """Approve PO"""
    if not check_can_approve_po(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk approve PO.')
        return redirect('warehouse:purchase_order_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)
    notes = request.POST.get('notes', '').strip()

    if po.approve(request.user, notes):
        messages.success(
            request, f'✓ PO {po_number} telah APPROVED! Menunggu barang datang.')
    else:
        messages.error(request, 'PO tidak dapat di-approve.')

    return redirect('warehouse:purchase_order_detail', po_number=po_number)


@login_required
@require_POST
def purchase_order_decline(request, po_number):
    """Decline PO"""
    if not check_can_approve_po(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk decline PO.')
        return redirect('warehouse:purchase_order_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, 'Alasan decline wajib diisi!')
        return redirect('warehouse:purchase_order_detail', po_number=po_number)

    if po.decline(request.user, reason):
        messages.warning(request, f'PO {po_number} telah di-decline.')
    else:
        messages.error(request, 'PO tidak dapat di-decline.')

    return redirect('warehouse:purchase_order_detail', po_number=po_number)


# ============================================================
# INCOMING GOODS VIEWS
# ============================================================

@login_required
def incoming_goods_list(request):
    """List approved POs untuk receiving"""
    if not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')

    # Get approved POs
    pos = PurchaseOrder.objects.filter(
        status__in=['approved', 'partial', 'completed']
    ).select_related('gr', 'supplier').order_by('-approved_at')

    if search_query:
        pos = pos.filter(
            Q(po_number__icontains=search_query) |
            Q(supplier__name__icontains=search_query)
        )

    if status_filter:
        pos = pos.filter(status=status_filter)

    # Add details
    pos_with_details = []
    for po in pos:
        pos_with_details.append({
            'po': po,
            'total_items': po.get_total_items(),
            'received_percentage': po.get_received_percentage(),
            'is_completed': po.status == 'completed',
        })

    context = {
        'pos': pos_with_details,
        'search_query': search_query,
        'status_filter': status_filter,
    }

    return render(request, 'warehouse/incoming_goods_list.html', context)


@login_required
def incoming_goods_receive(request, po_number):
    """Process receiving goods from PO"""
    if not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    po = get_object_or_404(
        PurchaseOrder.objects.select_related('gr', 'supplier'),
        po_number=po_number
    )

    # Only approved or partial POs can receive goods
    if po.status not in ['approved', 'partial']:
        messages.error(request, 'PO ini tidak dapat menerima barang!')
        return redirect('warehouse:incoming_goods_list')

    po_items = po.items.select_related('item').all()
    locations = WarehouseLocation.objects.filter(
        is_active=True).order_by('code')

    # Prepare items with current stock info
    items_with_stock = []
    for po_item in po_items:
        # Get current stock for this item (sum across all locations)
        current_stock = Stock.objects.filter(
            item=po_item.item
        ).aggregate(
            total=Sum('quantity_on_hand')
        )['total'] or Decimal('0.00')

        items_with_stock.append({
            'po_item': po_item,
            'item': po_item.item,
            'quantity_ordered': po_item.quantity_ordered,
            'quantity_received': po_item.quantity_received,
            'remaining_quantity': po_item.get_remaining_quantity(),
            'current_stock': current_stock,
        })

    # Calculate received percentage
    total_ordered = sum(item['quantity_ordered'] for item in items_with_stock)
    total_received = sum(item['quantity_received']
                         for item in items_with_stock)
    received_percentage = (total_received / total_ordered *
                           100) if total_ordered > 0 else 0

    if request.method == 'POST':
        try:
            with transaction.atomic():
                receiving_date = request.POST.get('receiving_date')
                notes = request.POST.get('notes', '').strip()

                has_items = False

                # Process each item
                for po_item in po_items:
                    qty_key = f'quantity_{po_item.item.sku}'
                    location_key = f'location_{po_item.item.sku}'
                    batch_key = f'batch_{po_item.item.sku}'

                    qty_received_str = request.POST.get(qty_key, '').strip()
                    location_code = request.POST.get(location_key, '').strip()
                    batch_number = request.POST.get(batch_key, '').strip()

                    if not qty_received_str or not location_code:
                        continue

                    try:
                        qty_received_now = Decimal(qty_received_str)
                    except (ValueError, InvalidOperation):
                        continue

                    if qty_received_now <= 0:
                        continue

                    has_items = True

                    # Validate quantity
                    remaining = po_item.get_remaining_quantity()
                    if qty_received_now > remaining:
                        raise ValueError(
                            f'Quantity untuk {po_item.item.name} melebihi sisa yang dipesan! '
                            f'Sisa: {remaining}, Diterima: {qty_received_now}'
                        )

                    location = get_object_or_404(
                        WarehouseLocation, code=location_code)

                    # Handle batch if item is batch tracked
                    batch = None
                    if hasattr(po_item.item, 'is_batch_tracked') and po_item.item.is_batch_tracked and batch_number:
                        batch, created = StockBatch.objects.get_or_create(
                            batch_number=batch_number,
                            item=po_item.item,
                            defaults={
                                'supplier': po.supplier,
                                'received_quantity': qty_received_now,
                            }
                        )
                        if not created:
                            batch.received_quantity += qty_received_now
                            batch.save()

                    # Convert to stock UoM if needed
                    if hasattr(po_item.item, 'purchase_to_stock_factor'):
                        conversion_factor = po_item.item.purchase_to_stock_factor
                    else:
                        conversion_factor = Decimal('1.00')

                    qty_in_stock_uom = qty_received_now * conversion_factor

                    # Get or create stock record
                    stock, created = Stock.objects.get_or_create(
                        item=po_item.item,
                        location=location,
                        batch=batch,
                        defaults={
                            'quantity_on_hand': Decimal('0.00'),
                            'quantity_allocated': Decimal('0.00'),
                            'unit_cost': po_item.unit_price,
                            'total_value': Decimal('0.00'),
                        }
                    )

                    # Calculate weighted average cost
                    old_qty = stock.quantity_on_hand
                    old_value = stock.total_value
                    new_qty = old_qty + qty_in_stock_uom
                    new_value = old_value + \
                        (qty_in_stock_uom * po_item.unit_price)

                    stock.quantity_on_hand = new_qty
                    stock.total_value = new_value
                    if new_qty > 0:
                        stock.unit_cost = new_value / new_qty
                    stock.save()

                    # Update PO item
                    po_item.quantity_received += qty_received_now
                    po_item.save()

                    # ✅ LOG TO TRANSACTION LEDGER
                    StockTransaction.log_incoming(
                        item=po_item.item,
                        location=location,
                        batch=batch,
                        quantity=qty_in_stock_uom,  # Quantity dalam stock UoM
                        unit_cost=po_item.unit_price,
                        reference_number=po.po_number,
                        user=request.user,
                        job=None,  # Incoming tidak terkait job
                        notes=f"Incoming from PO - Supplier: {po.supplier.name}"
                    )

                if not has_items:
                    messages.error(
                        request, 'Tidak ada barang yang diterima! Masukkan quantity untuk minimal 1 item.')
                    return redirect('warehouse:incoming_goods_receive', po_number=po_number)

                # Update PO status
                po.update_completion_status()

                messages.success(
                    request,
                    f'✓ Barang berhasil diterima untuk PO {po_number}! '
                    f'Status: {po.get_status_display()}'
                )
                return redirect('warehouse:incoming_goods_list')

        except ValueError as e:
            messages.error(request, str(e))
            return redirect('warehouse:incoming_goods_receive', po_number=po_number)
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            import traceback
            print(traceback.format_exc())
            return redirect('warehouse:incoming_goods_receive', po_number=po_number)

    context = {
        'po': po,
        'items': items_with_stock,
        'locations': locations,
        'received_percentage': received_percentage,
    }

    return render(request, 'warehouse/incoming_goods_receive.html', context)


@login_required
def incoming_goods_print_grn(request, po_number):
    """
    Generate GRN (Goods Receipt Note) untuk PO yang sudah completed.

    IMPORTANT - WORKFLOW CLARIFICATION:
    ===================================
    Function ini HANYA membuat dokumen GRN untuk keperluan administrasi.

    STOCK SUDAH DI-UPDATE sebelum function ini dipanggil!
    Stock di-update di: incoming_goods_receive() view (line ~850)

    GRN Flow:
    1. User receive barang di incoming_goods_receive() 
       → Stock UPDATED dengan weighted average di sini
       → StockTransaction logged di sini
    2. PO status berubah jadi 'completed'
    3. User klik "Print GRN" (function ini)
       → Generate nomor GRN
       → COPY data dari PO items (quantity & price)
       → Create GRN document untuk print
       → TIDAK mengubah stock (stock sudah diubah di step 1)

    GRN adalah DOKUMENTASI saja, bukan business logic.
    """
    if not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    # Validation: Only completed POs can generate GRN
    if po.status != 'completed':
        messages.error(
            request,
            'Hanya PO yang sudah completed yang bisa dicetak GRN! '
            'Barang harus diterima dulu melalui Incoming Goods.'
        )
        return redirect('warehouse:incoming_goods_list')

    # Check if GRN already exists for this PO
    existing_grn = GoodsReceiptNote.objects.filter(purchase_order=po).first()

    if not existing_grn:
        # Create new GRN document (COPY data from PO, NO stock changes)
        grn_number = generate_grn_number()

        grn = GoodsReceiptNote.objects.create(
            grn_number=grn_number,
            purchase_order=po,
            supplier=po.supplier,
            receipt_date=timezone.now().date(),
            supplier_invoice_number='',  # Can be filled manually
            supplier_delivery_note=po.po_number,
            notes=f'Auto-generated from PO {po.po_number}',
            received_by=request.user,
            status='completed',
            completed_at=timezone.now()
        )

        # Create GRN items (COPY from PO items - NO stock update)
        for po_item in po.items.all():
            # Find where stock was received (for documentation)
            stocks = Stock.objects.filter(item=po_item.item)

            for stock in stocks:
                if stock.quantity_on_hand > 0:
                    # Create GRN item (documentation only)
                    GRNItem.objects.create(
                        grn=grn,
                        item=po_item.item,
                        batch=stock.batch,
                        quantity_received=po_item.quantity_received,  # COPY from PO
                        unit_cost=po_item.unit_price,  # COPY from PO
                        location=stock.location,
                        quality_status='accepted'
                    )
                    break  # One GRN item per PO item
    else:
        grn = existing_grn

    # Redirect to GRN detail for printing
    messages.success(
        request,
        f'GRN {grn.grn_number} berhasil dibuat! '
        f'(Dokumen untuk administrasi - stock sudah di-update sebelumnya)'
    )
    return redirect('warehouse:grn_detail', grn_number=grn.grn_number)


# ============================================================
# JOB REQUISITION VIEWS
# ============================================================


@login_required
def job_requisition_list(request):
    """List all Job Requisitions"""
    if not check_can_create_job_req(request.user) and \
       not check_can_approve_job_req_supervisor(request.user) and \
       not check_can_approve_job_req_manager(request.user) and \
       not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')

    reqs = JobRequisition.objects.select_related(
        'job_number',
        'created_by',
        'supervisor_approved_by',
        'supervisor_rejected_by',
        'manager_approved_by',
        'manager_rejected_by'
    ).prefetch_related('items').all().order_by('-created_at')

    if search_query:
        reqs = reqs.filter(
            Q(req_number__icontains=search_query) |
            Q(manual_job_number__icontains=search_query) |
            Q(job_number__job_number__icontains=search_query)
        )

    if status_filter:
        reqs = reqs.filter(status=status_filter)

    # Calculate stats with new statuses
    stats = {
        'total': reqs.count(),
        'draft': reqs.filter(status='draft').count(),
        'pending_supervisor': reqs.filter(status='pending_supervisor').count(),
        'pending_manager': reqs.filter(status='pending_manager').count(),
        'approved': reqs.filter(status='approved').count(),
        'processing': reqs.filter(status='processing').count(),
        'completed': reqs.filter(status='completed').count(),
        'rejected': reqs.filter(status__in=['rejected_supervisor', 'rejected']).count(),
    }

    context = {
        'requisitions': reqs,
        'stats': stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'STATUS_CHOICES': JobRequisition.STATUS_CHOICES,
        'can_create': check_can_create_job_req(request.user),
        'can_approve_supervisor': check_can_approve_job_req_supervisor(request.user),
        'can_approve_manager': check_can_approve_job_req_manager(request.user),
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/job_req_list.html', context)


@login_required
def job_requisition_create(request):
    """Create new Job Requisition"""
    if not check_can_create_job_req(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk membuat Job Requisition.')
        return redirect('warehouse:job_requisition_list')

    # Query Items & Stock
    stock_prefetch = Prefetch(
        'stock_records',
        queryset=Stock.objects.filter(
            is_active=True,
            quantity_on_hand__gt=0
        ).select_related('location', 'batch'),
        to_attr='active_stocks'
    )

    items = Item.objects.filter(is_active=True).select_related('category') \
        .annotate(
            sum_hand=Coalesce(Sum('stock_records__quantity_on_hand',
                                  filter=Q(stock_records__is_active=True)), Decimal('0')),
            sum_allocated=Coalesce(Sum('stock_records__quantity_allocated',
                                       filter=Q(stock_records__is_active=True)), Decimal('0'))
    ) \
        .annotate(
            available_qty=F('sum_hand') - F('sum_allocated')
    ) \
        .prefetch_related(stock_prefetch) \
        .order_by('name')

    # Query Jobs
    from apps.admin_produksi.models import Job
    jobs = Job.objects.filter(
        status__in=['IDLE', 'ONGOING']
    ).select_related('product').order_by('-created_at')[:50]

    if request.method == 'POST':
        try:
            with transaction.atomic():
                req_number = request.POST.get('req_number', '').strip().upper()
                job_number_id = request.POST.get('job_id', '').strip()
                manual_job_number = request.POST.get(
                    'manual_job_number', '').strip()

                # Validasi
                if not req_number:
                    raise ValueError('Requisition Number wajib diisi!')

                if JobRequisition.objects.filter(req_number=req_number).exists():
                    raise ValueError(
                        f'Requisition Number "{req_number}" sudah digunakan!')

                # Job validation
                job_obj = None
                is_super = request.user.is_superuser

                if is_super and manual_job_number and not job_number_id:
                    pass
                elif job_number_id:
                    try:
                        job_obj = Job.objects.get(job_number=job_number_id)
                    except Job.DoesNotExist:
                        raise ValueError(
                            f'Job {job_number_id} tidak ditemukan!')
                else:
                    raise ValueError('Job Number wajib dipilih!')

                # Create Requisition
                req = JobRequisition.objects.create(
                    req_number=req_number,
                    job_number=job_obj,
                    manual_job_number=manual_job_number,
                    created_by=request.user,
                    created_by_role=getattr(request.user, 'role', 'User'),
                    created_by_fullname=request.user.get_full_name() or request.user.username,
                    status='draft'
                )

                # Process Items
                has_items = False
                for item_obj in items:
                    qty_key = f'quantity_{item_obj.sku}'
                    batch_key = f'batch_{item_obj.sku}'
                    notes_key = f'notes_{item_obj.sku}'

                    qty_str = request.POST.get(qty_key, '').strip()
                    batch_number = request.POST.get(batch_key, '').strip()
                    notes = request.POST.get(notes_key, '').strip()

                    if not qty_str:
                        continue

                    try:
                        qty = Decimal(qty_str)
                    except (ValueError, InvalidOperation):
                        continue

                    if qty <= 0:
                        continue

                    has_items = True

                    batch = None
                    if item_obj.is_batch_tracked and batch_number:
                        batch = StockBatch.objects.filter(
                            batch_number=batch_number,
                            item=item_obj
                        ).first()

                    JobRequisitionItem.objects.create(
                        requisition=req,
                        item=item_obj,
                        batch=batch,
                        quantity_requested=qty,
                        notes=notes
                    )

                if not has_items:
                    raise ValueError('Minimal harus ada 1 item yang dipilih!')

                messages.success(
                    request, f'✓ Job Requisition {req_number} berhasil dibuat! Status: Draft')
                return redirect('warehouse:job_requisition_list')

        except Exception as e:
            messages.error(request, f'Gagal membuat requisition: {str(e)}')

    # Suggest REQ Number
    import datetime
    suggested_req_number = f"REQ-{datetime.date.today().strftime('%y%m')}-XXXX"

    context = {
        'available_items': items,
        'available_jobs': jobs,
        'suggested_req_number': suggested_req_number,
        'is_superadmin': request.user.is_superuser,
    }

    return render(request, 'warehouse/job_req_form.html', context)


@login_required
def api_search_jobs(request):
    """API endpoint to search jobs for requisition"""
    query = request.GET.get('q', '').strip()

    if len(query) < 2:
        return JsonResponse({'jobs': []})

    try:
        # Import Job from admin_produksi
        from apps.admin_produksi.models import Job

        # Search jobs - match with actual Job model fields
        jobs = Job.objects.filter(
            Q(job_number__icontains=query) |
            Q(item_name__icontains=query) |
            Q(product_name_snapshot__icontains=query),
            status__in=['IDLE', 'ONGOING']
        ).select_related('product')[:20]  # Limit to 20 results

        # Format response
        jobs_list = []
        for job in jobs:
            # Get product name dari berbagai sumber
            product_name = job.item_name  # Prioritas pertama: item_name
            if not product_name:
                if job.product:
                    product_name = job.product.name
                elif job.product_name_snapshot:
                    product_name = job.product_name_snapshot
                else:
                    product_name = 'Unknown Product'

            # Get customer name jika ada
            customer_name = '-'
            # Check if Job model has customer relation
            if hasattr(job, 'customer') and job.customer:
                customer_name = job.customer.name

            jobs_list.append({
                'id': job.job_number,
                'job_number': job.job_number,
                'product_name': product_name,
                'customer_name': customer_name,
                'status': job.status,
            })

        return JsonResponse({'jobs': jobs_list})

    except Exception as e:
        print(f"Error in api_search_jobs: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return JsonResponse({'jobs': [], 'error': str(e)}, status=500)


# ============================================================
# API ENDPOINTS
# ============================================================

# @login_required
# def api_search_jobs(request):
#     """API endpoint to search jobs"""
#     query = request.GET.get('q', '').strip()

#     if len(query) < 2:
#         return JsonResponse({'jobs': []})

#     # Search jobs from admin_produksi
#     jobs = Job.objects.filter(
#         Q(job_number__icontains=query) |
#         Q(item_name__icontains=query) |
#         Q(product_name_snapshot__icontains=query),
#         status__in=['IDLE', 'ONGOING']
#     ).values(
#         'job_number',
#         'item_name',
#         'product_name_snapshot',
#         'status'
#     )[:10]

#     # Format response
#     jobs_list = []
#     for job in jobs:
#         jobs_list.append({
#             'id': job['job_number'],
#             'job_number': job['job_number'],
#             'product_name': job['item_name'] or job['product_name_snapshot'] or 'Unknown',
#             'customer_name': '-',  # Add if you have customer info
#             'status': job['status'],
#         })

#     return JsonResponse({'jobs': jobs_list})


@login_required
def job_requisition_detail(request, req_number):
    """
    ✅ UPDATED: Detail Job Requisition - Removed approval actions
    Approval will be done in supervisor app
    """
    if not check_can_create_job_req(request.user) and \
       not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    req = get_object_or_404(
        JobRequisition.objects.select_related(
            'job_number',
            'created_by',
            'supervisor_approved_by',
            'supervisor_rejected_by',
            'manager_approved_by',
            'manager_rejected_by',
            'processed_by'
        ),
        req_number=req_number
    )

    items = req.items.select_related('item', 'batch', 'location').all()

    # Build timeline with 2-level approval
    timeline = [
        {
            'status': 'draft',
            'label': 'Requisition Created',
            'timestamp': req.created_at,
            'user': req.created_by,
            'role': req.created_by_role,
            'completed': True,
            'icon': 'fa-file-alt',
            'color': 'gray',
        }
    ]

    # Submitted for approval
    if req.status in ['pending_supervisor', 'approved_supervisor', 'rejected_supervisor',
                      'pending_manager', 'approved', 'rejected', 'processing', 'completed']:
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted with Digital Signature',
            'timestamp': req.created_at,
            'user': req.created_by,
            'role': req.created_by_role,
            'completed': True,
            'icon': 'fa-signature',
            'color': 'blue',
        })

    # Supervisor approval/rejection
    if req.status in ['pending_supervisor', 'approved_supervisor', 'rejected_supervisor',
                      'pending_manager', 'approved', 'rejected', 'processing', 'completed']:
        timeline.append({
            'status': 'pending_supervisor',
            'label': 'Pending Supervisor Approval',
            'timestamp': None,
            'user': None,
            'completed': req.status not in ['pending_supervisor'],
            'icon': 'fa-hourglass-half',
            'color': 'yellow',
        })

    if req.supervisor_approved_by:
        timeline.append({
            'status': 'approved_supervisor',
            'label': 'Approved by Supervisor',
            'timestamp': req.supervisor_approved_at,
            'user': req.supervisor_approved_by,
            'role': 'Supervisor',
            'notes': req.supervisor_approval_notes,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
        })

    if req.supervisor_rejected_by:
        timeline.append({
            'status': 'rejected_supervisor',
            'label': 'Rejected by Supervisor',
            'timestamp': req.supervisor_rejected_at,
            'user': req.supervisor_rejected_by,
            'role': 'Supervisor',
            'reason': req.supervisor_rejection_reason,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
        })

    # Manager approval (only if supervisor approved)
    if req.status in ['pending_manager', 'approved', 'rejected', 'processing', 'completed']:
        timeline.append({
            'status': 'pending_manager',
            'label': 'Pending Manager Approval',
            'timestamp': req.supervisor_approved_at,
            'user': None,
            'completed': req.status not in ['pending_manager'],
            'icon': 'fa-hourglass-half',
            'color': 'amber',
        })

    if req.manager_approved_by:
        timeline.append({
            'status': 'approved',
            'label': 'Approved by Manager (Final)',
            'timestamp': req.manager_approved_at,
            'user': req.manager_approved_by,
            'role': 'Manager',
            'notes': req.manager_approval_notes,
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'emerald',
        })

    if req.manager_rejected_by:
        timeline.append({
            'status': 'rejected',
            'label': 'Rejected by Manager (Final)',
            'timestamp': req.manager_rejected_at,
            'user': req.manager_rejected_by,
            'role': 'Manager',
            'reason': req.manager_rejection_reason,
            'completed': True,
            'icon': 'fa-ban',
            'color': 'rose',
        })

    # Processing
    if req.status in ['processing', 'completed']:
        timeline.append({
            'status': 'processing',
            'label': 'Processing at Outgoing Goods',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'role': 'Warehouse',
            'completed': req.status == 'completed',
            'icon': 'fa-cogs',
            'color': 'blue' if req.status == 'processing' else 'indigo',
        })

    if req.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'role': 'Warehouse',
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'indigo',
        })

    # Check permissions for current user
    can_submit = (req.status == 'draft' and
                  req.created_by == request.user and
                  check_can_create_job_req(request.user))

    can_delete = (req.status == 'draft' and
                  req.created_by == request.user and
                  check_can_create_job_req(request.user))

    context = {
        'req': req,
        'items': items,
        'timeline': timeline,
        'can_submit': can_submit,
        'can_delete': can_delete,
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/job_req_detail.html', context)


# ✅ NEW: Submit with digital signature
@login_required
@require_POST
def job_requisition_submit(request, req_number):
    """
    ✅ UPDATED: Submit requisition for approval with digital signature
    """
    if not check_can_create_job_req(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk submit requisition.')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    req = get_object_or_404(JobRequisition, req_number=req_number)

    # Only creator can submit
    if req.created_by != request.user:
        messages.error(
            request, 'Anda hanya bisa submit requisition yang Anda buat sendiri.')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    # ✅ Get signature data
    signature_data = request.POST.get('signature_data', '')

    # ✅ Validate signature
    if not signature_data or not signature_data.startswith('data:image'):
        messages.error(
            request, '❌ Digital signature is required to submit requisition!')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    # ✅ Validate signature is not blank (minimum size check)
    try:
        import base64
        if 'base64,' in signature_data:
            sig_data = signature_data.split('base64,')[1]
            decoded = base64.b64decode(sig_data)
            if len(decoded) < 1000:  # Minimum 1KB to prevent blank signatures
                messages.error(
                    request, '❌ Please provide a valid signature (signature appears blank)')
                return redirect('warehouse:job_requisition_detail', req_number=req_number)
    except Exception as e:
        messages.error(request, f'❌ Invalid signature data: {str(e)}')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    # ✅ Save signature and submit
    if req.can_be_submitted():
        req.submitter_signature = signature_data
        req.status = 'pending_supervisor'
        req.save()

        messages.success(
            request,
            f'✓ Requisition {req_number} successfully submitted for supervisor approval with digital signature!'
        )
    else:
        messages.error(
            request,
            'Requisition tidak dapat disubmit. Pastikan ada item dan status masih draft.'
        )

    return redirect('warehouse:job_requisition_detail', req_number=req_number)


# ✅ NEW: PDF Generation
@login_required
def job_requisition_pdf(request, req_number):
    """
    Generate PDF for Job Requisition
    Supports both view and download mode
    """
    if not check_can_create_job_req(request.user) and not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    req = get_object_or_404(
        JobRequisition.objects.select_related(
            'job_number',
            'created_by',
            'supervisor_approved_by',
            'supervisor_rejected_by',
            'manager_approved_by',
            'manager_rejected_by'
        ),
        req_number=req_number
    )

    # Only allow PDF for non-draft status
    if req.status == 'draft':
        messages.warning(
            request,
            '⚠️ Cannot generate PDF for draft requisition. Please submit for approval first.'
        )
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    # Generate PDF
    from .utils.pdf_generators import generate_job_req_pdf
    pdf_data = generate_job_req_pdf(req, request=request)

    # Check if download mode or view mode
    download_mode = request.GET.get('download', '0') == '1'

    # Return PDF response
    response = HttpResponse(pdf_data, content_type='application/pdf')

    if download_mode:
        # Download mode - use attachment
        response['Content-Disposition'] = f'attachment; filename="JobReq-{req.req_number}.pdf"'
    else:
        # View mode - use inline (display in browser)
        response['Content-Disposition'] = f'inline; filename="JobReq-{req.req_number}.pdf"'

    return response


# ✅ NEW: Delete Job Requisition (draft only, creator only)
@login_required
@require_POST
def job_requisition_delete(request, req_number):
    """Delete Job Requisition (only draft status, creator only)"""
    if not check_can_create_job_req(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk menghapus requisition.')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    req = get_object_or_404(JobRequisition, req_number=req_number)

    # Only creator can delete their own requisition
    if req.created_by != request.user:
        messages.error(
            request, 'Anda hanya bisa menghapus requisition yang Anda buat sendiri.')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    # Only draft can be deleted
    if req.status != 'draft':
        messages.error(
            request, f'Requisition dengan status "{req.get_status_display()}" tidak dapat dihapus. Hanya requisition dengan status Draft yang bisa dihapus.')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)

    try:
        with transaction.atomic():
            req_number_deleted = req.req_number
            # Delete will cascade to JobRequisitionItem
            req.delete()
            messages.success(
                request, f'✓ Job Requisition {req_number_deleted} berhasil dihapus!')
            return redirect('warehouse:job_requisition_list')
    except Exception as e:
        messages.error(request, f'Error saat menghapus requisition: {str(e)}')
        return redirect('warehouse:job_requisition_detail', req_number=req_number)


def job_requisition_verify(request, req_number):
    """
    ✅ Job Requisition Verification Page
    - Redirect to login portal if not authenticated
    - Multi-role access control
    """

    # ✅ Check if user is authenticated
    if not request.user.is_authenticated:
        # ✅ Redirect to login portal with next parameter
        login_portal_url = reverse('landing:login_portal')
        next_url = request.get_full_path()
        return redirect(f'{login_portal_url}?next={next_url}')

    # ✅ Check user role - only specific roles can verify
    ALLOWED_VERIFY_ROLES = [
        'superadmin',
        'manager',
        'admin',
        'warehouse_admin',
        'head_maintenance',
        'supervisor',
        'admin_produksi',
        'keuangan',
        'staff_keuangan',
    ]

    if request.user.role not in ALLOWED_VERIFY_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            f'❌ Access Denied. Only authorized personnel can verify Job Requisition documents.<br>'
            f'Your role: <strong>{request.user.get_role_display()}</strong><br>'
            f'Allowed roles: Manager, Supervisor, Warehouse Admin, etc.'
        )

        # Redirect to appropriate dashboard based on role
        if request.user.role in ['operator', 'non-operator']:
            return redirect('operator:dashboard')
        elif request.user.role in ['supervisor', 'manager']:
            return redirect('supervisor:dashboard')
        elif request.user.role in ['admin_produksi']:
            return redirect('admin_produksi:dashboard')
        elif request.user.role in ['warehouse_admin']:
            return redirect('warehouse:dashboard')
        elif request.user.role in ['maintenance', 'head_maintenance']:
            return redirect('maintenance:dashboard')
        else:
            return redirect('landing:login_portal')

    req = get_object_or_404(
        JobRequisition.objects.select_related(
            'job_number',
            'created_by',
            'supervisor_approved_by',
            'supervisor_rejected_by',
            'manager_approved_by',
            'manager_rejected_by'
        ),
        req_number=req_number
    )

    # ✅ Check if requisition is approved
    if req.status not in ['approved', 'processing', 'completed']:
        messages.warning(
            request,
            f'⚠️ This Job Requisition ({req_number}) has not been fully approved yet.<br>'
            f'Current status: <strong>{req.get_status_display()}</strong>'
        )

    # ✅ Signature verification data
    signature_data = {
        'submitter': {
            'exists': bool(req.submitter_signature),
            'user': req.created_by,
            'timestamp': req.created_at,
        },
        'supervisor': {
            'exists': bool(req.supervisor_signature),
            'user': req.supervisor_approved_by,
            'timestamp': req.supervisor_approved_at,
        },
        'manager': {
            'exists': bool(req.manager_signature),
            'user': req.manager_approved_by,
            'timestamp': req.manager_approved_at,
        }
    }

    context = {
        'req': req,
        'page_title': f'Verification - {req_number}',
        'signature_data': signature_data,
        'verifier': request.user,
        'verification_time': timezone.now(),
    }

    return render(request, 'warehouse/job_req_verify.html', context)

# ============================================================
# UPDATE OUTGOING GOODS LIST - Tambahkan Indirect
# ============================================================


@login_required
def outgoing_goods_list(request):
    """
    Unified outgoing goods list dengan tab system untuk:
    - Job Requisitions (Direct Material)
    - Indirect Requisitions (Overhead Material)
    """
    # Permission check - warehouse staff only
    if not check_warehouse_staff(request.user):
        messages.error(
            request, 'You do not have permission to access outgoing goods.')
        return redirect('warehouse:dashboard')

    # Get active tab (default: job)
    active_tab = request.GET.get('tab', 'job')

    # Get filters
    search_query = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    category_filter = request.GET.get('category', '')  # For indirect only

    # Base queryset depending on active tab
    if active_tab == 'indirect':
        # Indirect Requisitions
        base_qs = IndirectRequisition.objects.filter(
            status__in=['approved', 'processing', 'completed']
        ).select_related('created_by')

        # Apply search
        if search_query:
            base_qs = base_qs.filter(
                Q(req_number__icontains=search_query) |
                Q(purpose__icontains=search_query) |
                Q(department__icontains=search_query)
            )

        # Apply status filter
        if status_filter:
            base_qs = base_qs.filter(status=status_filter)

        # Apply category filter
        if category_filter:
            base_qs = base_qs.filter(category_type=category_filter)

        # Annotate with item counts and issue progress
        requisitions_data = []
        for req in base_qs.order_by('-created_at'):
            items = IndirectRequisitionItem.objects.filter(requisition=req)
            total_items = items.count()

            if total_items > 0:
                # Calculate issue percentage
                total_requested = sum(
                    item.quantity_requested for item in items)
                total_issued = sum(item.quantity_issued or 0 for item in items)

                issue_percentage = (
                    total_issued / total_requested * 100) if total_requested > 0 else 0
                is_completed = req.status == 'completed'

                requisitions_data.append({
                    'req': req,
                    'total_items': total_items,
                    'issue_percentage': round(issue_percentage, 2),
                    'is_completed': is_completed,
                })

        # Count for badge
        indirect_count = IndirectRequisition.objects.filter(
            status__in=['approved', 'processing']
        ).count()
        job_count = JobRequisition.objects.filter(
            status__in=['approved', 'processing']
        ).count()

    else:
        # Job Requisitions (default)
        base_qs = JobRequisition.objects.filter(
            status__in=['approved', 'processing', 'completed']
        ).select_related('job_number', 'created_by')

        # Apply search
        if search_query:
            base_qs = base_qs.filter(
                Q(req_number__icontains=search_query) |
                Q(job_number__job_number__icontains=search_query) |
                Q(manual_job_number__icontains=search_query) |
                Q(job_number__item_name__icontains=search_query)
            )

        # Apply status filter
        if status_filter:
            base_qs = base_qs.filter(status=status_filter)

        # Annotate with item counts and issue progress
        requisitions_data = []
        for req in base_qs.order_by('-created_at'):
            items = JobRequisitionItem.objects.filter(requisition=req)
            total_items = items.count()

            if total_items > 0:
                # Calculate issue percentage
                total_requested = sum(
                    item.quantity_requested for item in items)
                total_issued = sum(item.quantity_issued or 0 for item in items)

                issue_percentage = (
                    total_issued / total_requested * 100) if total_requested > 0 else 0
                is_completed = req.status == 'completed'

                # Get created by info
                created_by_fullname = req.created_by.get_full_name(
                ) if req.created_by.full_name else req.created_by.username
                created_by_role = req.created_by.role if hasattr(
                    req.created_by, 'role') else 'Unknown'

                requisitions_data.append({
                    'req': req,
                    'total_items': total_items,
                    'issue_percentage': round(issue_percentage, 2),
                    'is_completed': is_completed,
                    'req.created_by_fullname': created_by_fullname,
                    'req.created_by_role': created_by_role,
                })

        # Count for badge
        job_count = JobRequisition.objects.filter(
            status__in=['approved', 'processing']
        ).count()
        indirect_count = IndirectRequisition.objects.filter(
            status__in=['approved', 'processing']
        ).count()

    context = {
        'requisitions': requisitions_data,
        'active_tab': active_tab,
        'search_query': search_query,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'job_count': job_count,
        'indirect_count': indirect_count,
    }

    return render(request, 'warehouse/outgoing_goods_list.html', context)


@login_required
def outgoing_goods_process_indirect(request, req_number):
    """Process issuing goods for Indirect Requisition"""
    if not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    req = get_object_or_404(
        IndirectRequisition.objects.select_related('created_by'),
        req_number=req_number
    )

    # Only approved or processing requisitions can be processed
    if req.status not in ['approved', 'processing']:
        messages.error(request, 'Requisition ini tidak dapat diproses!')
        return redirect('warehouse:outgoing_goods_list')

    req_items = req.items.select_related('item', 'batch').all()

    # Prepare items with available stock info
    items_with_stock = []
    for req_item in req_items:
        # Get available stock by location for this item
        available_stock = Stock.objects.filter(
            item=req_item.item,
            is_active=True
        ).values(
            'location__code',
            'location__name',
            'batch__batch_number'
        ).annotate(
            total_qty=Sum('quantity_on_hand')
        ).filter(total_qty__gt=0).order_by('location__name')

        total_available = sum(stock['total_qty'] for stock in available_stock)

        items_with_stock.append({
            'req_item': req_item,
            'item': req_item.item,
            'quantity_requested': req_item.quantity_requested,
            'quantity_issued': req_item.quantity_issued or Decimal('0.00'),
            'remaining_quantity': req_item.get_remaining_quantity(),
            'available_stock_by_location': list(available_stock),
            'total_available_stock': total_available,
        })

    # Calculate overall issue percentage
    total_requested = sum(item['quantity_requested']
                          for item in items_with_stock)
    total_issued = sum(item['quantity_issued'] for item in items_with_stock)
    issue_percentage = (total_issued / total_requested *
                        100) if total_requested > 0 else 0

    if request.method == 'POST':
        try:
            with transaction.atomic():
                issue_date = request.POST.get('issue_date')
                notes = request.POST.get('notes', '').strip()

                has_items = False

                # Mark as processing if first time
                if req.status == 'approved':
                    req.status = 'processing'
                    req.processed_by = request.user
                    req.processed_at = timezone.now()
                    req.save()

                # Process each item
                for req_item in req_items:
                    qty_key = f'quantity_{req_item.item.sku}'
                    location_key = f'location_{req_item.item.sku}'
                    batch_key = f'batch_{req_item.item.sku}'
                    notes_key = f'item_notes_{req_item.item.sku}'

                    qty_issued_str = request.POST.get(qty_key, '').strip()
                    location_code = request.POST.get(location_key, '').strip()
                    batch_number = request.POST.get(batch_key, '').strip()
                    item_notes = request.POST.get(notes_key, '').strip()

                    if not qty_issued_str or not location_code:
                        continue

                    try:
                        qty_issued_now = Decimal(qty_issued_str)
                    except (ValueError, InvalidOperation):
                        continue

                    if qty_issued_now <= 0:
                        continue

                    has_items = True

                    # Validate quantity
                    remaining = req_item.get_remaining_quantity()
                    if qty_issued_now > remaining:
                        raise ValueError(
                            f'Quantity untuk {req_item.item.name} melebihi sisa yang diminta! '
                            f'Sisa: {remaining}, Issue: {qty_issued_now}'
                        )

                    location = get_object_or_404(
                        WarehouseLocation, code=location_code)

                    # Get batch if specified
                    batch = None
                    if req_item.item.is_batch_tracked and batch_number:
                        try:
                            batch = StockBatch.objects.get(
                                batch_number=batch_number,
                                item=req_item.item
                            )
                        except StockBatch.DoesNotExist:
                            pass

                    # Get stock
                    stock = Stock.objects.filter(
                        item=req_item.item,
                        location=location,
                        batch=batch,
                        is_active=True
                    ).first()

                    if not stock:
                        raise ValueError(
                            f'Stock tidak ditemukan untuk {req_item.item.name} di {location.name}'
                        )

                    # Check availability
                    available = stock.get_available_quantity()
                    if available < qty_issued_now:
                        raise ValueError(
                            f'Stock tidak cukup untuk {req_item.item.name}. '
                            f'Tersedia: {available}, Diminta: {qty_issued_now}'
                        )

                    # IMPORTANT: Simpan unit_cost SEBELUM stock berkurang
                    item_unit_cost = stock.unit_cost

                    # Update requisition item
                    req_item.quantity_issued = (
                        req_item.quantity_issued or Decimal('0.00')) + qty_issued_now
                    req_item.location = location
                    req_item.batch = batch
                    req_item.unit_cost = item_unit_cost  # Gunakan unit cost yang disimpan
                    req_item.total_cost = req_item.quantity_issued * req_item.unit_cost
                    if item_notes:
                        req_item.notes = item_notes
                    req_item.save()

                    # Reduce stock
                    stock.quantity_on_hand -= qty_issued_now
                    if stock.quantity_on_hand < 0:
                        stock.quantity_on_hand = Decimal('0.00')
                    stock.save()

                    # ✅ LOG TO TRANSACTION LEDGER
                    StockTransaction.log_outgoing(
                        item=req_item.item,
                        location=location,
                        batch=batch,
                        quantity=qty_issued_now,  # Quantity yang dikeluarkan
                        unit_cost=item_unit_cost,  # Gunakan unit cost yang disimpan
                        reference_number=req.req_number,
                        user=request.user,
                        job=None,  # Indirect tidak ada job
                        is_indirect=True,  # Ini indirect material
                        notes=f"Outgoing Indirect - {req.get_category_type_display()} - {req.purpose[:50]}"
                    )

                if not has_items:
                    messages.error(
                        request, 'Tidak ada barang yang dikeluarkan! Masukkan quantity untuk minimal 1 item.')
                    return redirect('warehouse:outgoing_goods_process_indirect', req_number=req_number)

                # Check if all items fully issued
                all_complete = all(
                    item.quantity_issued >= item.quantity_requested
                    for item in req.items.all()
                )

                if all_complete:
                    req.status = 'completed'
                    req.save()

                messages.success(
                    request,
                    f'✓ Barang berhasil dikeluarkan untuk Requisition {req_number}! '
                    f'Status: {req.get_status_display()}'
                )
                return redirect('warehouse:outgoing_goods_list')

        except ValueError as e:
            messages.error(request, str(e))
            return redirect('warehouse:outgoing_goods_process_indirect', req_number=req_number)
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            import traceback
            print(traceback.format_exc())
            return redirect('warehouse:outgoing_goods_process_indirect', req_number=req_number)

    context = {
        'req': req,
        'items': items_with_stock,
        'issue_percentage': issue_percentage,
        'is_indirect': True,  # Flag untuk template
    }

    return render(request, 'warehouse/outgoing_goods_process.html', context)


@login_required
def outgoing_goods_process(request, req_number):
    """Process issuing goods for Job Requisition"""
    if not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    req = get_object_or_404(
        JobRequisition.objects.select_related('job_number', 'created_by'),
        req_number=req_number
    )

    # Only approved or processing requisitions can be processed
    if req.status not in ['approved', 'processing']:
        messages.error(request, 'Requisition ini tidak dapat diproses!')
        return redirect('warehouse:outgoing_goods_list')

    req_items = req.items.select_related('item', 'batch').all()

    # Prepare items with available stock info
    items_with_stock = []
    for req_item in req_items:
        # Get available stock by location for this item
        available_stock = Stock.objects.filter(
            item=req_item.item,
            is_active=True
        ).values(
            'location__code',
            'location__name',
            'batch__batch_number'
        ).annotate(
            total_qty=Sum('quantity_on_hand')
        ).filter(total_qty__gt=0).order_by('location__name')

        # Calculate total available stock
        total_available = sum(stock['total_qty'] for stock in available_stock)

        items_with_stock.append({
            'req_item': req_item,
            'item': req_item.item,
            'quantity_requested': req_item.quantity_requested,
            'quantity_issued': req_item.quantity_issued or Decimal('0.00'),
            'remaining_quantity': req_item.get_remaining_quantity(),
            'available_stock_by_location': list(available_stock),
            'total_available_stock': total_available,
        })

    # Calculate overall issue percentage
    total_requested = sum(item['quantity_requested']
                          for item in items_with_stock)
    total_issued = sum(item['quantity_issued'] for item in items_with_stock)
    issue_percentage = (total_issued / total_requested *
                        100) if total_requested > 0 else 0

    if request.method == 'POST':
        try:
            with transaction.atomic():
                issue_date = request.POST.get('issue_date')
                notes = request.POST.get('notes', '').strip()

                has_items = False

                # Mark as processing if first time
                if req.status == 'approved':
                    req.status = 'processing'
                    req.processed_by = request.user
                    req.processed_at = timezone.now()
                    req.save()

                # Process each item
                for req_item in req_items:
                    qty_key = f'quantity_{req_item.item.sku}'
                    location_key = f'location_{req_item.item.sku}'
                    batch_key = f'batch_{req_item.item.sku}'
                    notes_key = f'item_notes_{req_item.item.sku}'

                    qty_issued_str = request.POST.get(qty_key, '').strip()
                    location_code = request.POST.get(location_key, '').strip()
                    batch_number = request.POST.get(batch_key, '').strip()
                    item_notes = request.POST.get(notes_key, '').strip()

                    if not qty_issued_str or not location_code:
                        continue

                    try:
                        qty_issued_now = Decimal(qty_issued_str)
                    except (ValueError, InvalidOperation):
                        continue

                    if qty_issued_now <= 0:
                        continue

                    has_items = True

                    # Validate quantity
                    remaining = req_item.get_remaining_quantity()
                    if qty_issued_now > remaining:
                        raise ValueError(
                            f'Quantity untuk {req_item.item.name} melebihi sisa yang diminta! '
                            f'Sisa: {remaining}, Issue: {qty_issued_now}'
                        )

                    location = get_object_or_404(
                        WarehouseLocation, code=location_code)

                    # Get batch if specified
                    batch = None
                    if req_item.item.is_batch_tracked and batch_number:
                        try:
                            batch = StockBatch.objects.get(
                                batch_number=batch_number,
                                item=req_item.item
                            )
                        except StockBatch.DoesNotExist:
                            pass

                    # Get stock
                    stock = Stock.objects.filter(
                        item=req_item.item,
                        location=location,
                        batch=batch,
                        is_active=True
                    ).first()

                    if not stock:
                        raise ValueError(
                            f'Stock tidak ditemukan untuk {req_item.item.name} di {location.name}'
                        )

                    # Check availability
                    available = stock.get_available_quantity()
                    if available < qty_issued_now:
                        raise ValueError(
                            f'Stock tidak cukup untuk {req_item.item.name}. '
                            f'Tersedia: {available}, Diminta: {qty_issued_now}'
                        )

                    # IMPORTANT: Simpan unit_cost SEBELUM stock berkurang
                    item_unit_cost = stock.unit_cost

                    # Update requisition item
                    req_item.quantity_issued = (
                        req_item.quantity_issued or Decimal('0.00')) + qty_issued_now
                    req_item.location = location
                    req_item.batch = batch
                    req_item.unit_cost = item_unit_cost  # Gunakan unit cost yang disimpan
                    req_item.total_cost = req_item.quantity_issued * req_item.unit_cost
                    if item_notes:
                        req_item.notes = item_notes
                    req_item.save()

                    # Reduce stock (quantity_on_hand)
                    stock.quantity_on_hand -= qty_issued_now
                    if stock.quantity_on_hand < 0:
                        stock.quantity_on_hand = Decimal('0.00')
                    stock.save()

                    # ✅ LOG TO TRANSACTION LEDGER
                    StockTransaction.log_outgoing(
                        item=req_item.item,
                        location=location,
                        batch=batch,
                        quantity=qty_issued_now,  # Quantity yang dikeluarkan
                        unit_cost=item_unit_cost,  # Gunakan unit cost yang disimpan
                        reference_number=req.req_number,
                        user=request.user,
                        job=req.job_number,  # Link ke job
                        is_indirect=False,  # Ini job material (direct)
                        notes=f"Outgoing for Job {req.get_job_reference()}"
                    )

                if not has_items:
                    messages.error(
                        request, 'Tidak ada barang yang dikeluarkan! Masukkan quantity untuk minimal 1 item.')
                    return redirect('warehouse:outgoing_goods_process', req_number=req_number)

                # Check if all items fully issued
                all_complete = all(
                    item.quantity_issued >= item.quantity_requested
                    for item in req.items.all()
                )

                if all_complete:
                    req.status = 'completed'
                    req.save()

                messages.success(
                    request,
                    f'✓ Barang berhasil dikeluarkan untuk Requisition {req_number}! '
                    f'Status: {req.get_status_display()}'
                )
                return redirect('warehouse:outgoing_goods_list')

        except ValueError as e:
            messages.error(request, str(e))
            return redirect('warehouse:outgoing_goods_process', req_number=req_number)
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            import traceback
            print(traceback.format_exc())
            return redirect('warehouse:outgoing_goods_process', req_number=req_number)

    context = {
        'req': req,
        'items': items_with_stock,
        'issue_percentage': issue_percentage,
    }

    return render(request, 'warehouse/outgoing_goods_process.html', context)


# ============================================================
# API ENDPOINTS
# ============================================================

@login_required
def api_get_gr_items(request, gr_number):
    """Get GR items for PO creation"""
    if not check_can_create_po(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        gr = GeneralRequisition.objects.get(gr_number=gr_number)

        items_data = []
        for item in gr.items.select_related('item').all():
            items_data.append({
                'sku': item.item.sku,
                'name': item.item.name,
                'quantity': float(item.quantity_requested),
                'uom': item.item.uom_purchase,
            })

        return JsonResponse({'items': items_data})
    except GeneralRequisition.DoesNotExist:
        return JsonResponse({'error': 'GR not found'}, status=404)


@login_required
def api_search_jobs(request):
    """Search jobs for requisition"""
    if not check_can_create_job_req(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    query = request.GET.get('q', '').strip()

    jobs = Job.objects.filter(
        status__in=['IDLE', 'ONGOING']
    )

    if query:
        jobs = jobs.filter(
            Q(job_number__icontains=query) |
            Q(item_name__icontains=query)
        )

    jobs = jobs.order_by('-created_at')[:20]

    jobs_data = [{
        'job_number': job.job_number,
        'item_name': job.item_name,
        'status': job.status,
    } for job in jobs]

    return JsonResponse({'jobs': jobs_data})


# ============================================================
# INDIRECT REQUISITION VIEWS - ADD THESE TO views_requisition.py
# ============================================================

@login_required
def indirect_requisition_create(request):
    """Create new Indirect Requisition"""
    if not check_can_create_indirect_req(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk membuat Indirect Requisition.')
        return redirect('warehouse:indirect_requisition_list')

    # NOTE: Tidak perlu load semua items di view, karena akan di-load via AJAX
    # Hanya pass category_choices saja

    if request.method == 'POST':
        try:
            with transaction.atomic():
                req_number = request.POST.get('req_number', '').strip().upper()
                category_type = request.POST.get('category_type')
                issue_date = request.POST.get('issue_date')
                period_month = int(request.POST.get('period_month'))
                period_year = int(request.POST.get('period_year'))
                department = request.POST.get('department', '').strip()
                purpose = request.POST.get('purpose', '').strip()
                notes = request.POST.get('notes', '').strip()

                # Validation
                if not req_number or not category_type or not purpose:
                    messages.error(
                        request, 'Requisition Number, Category Type, dan Purpose wajib diisi!')
                    return redirect('warehouse:indirect_requisition_create')

                # Check duplicate
                if IndirectRequisition.objects.filter(req_number=req_number).exists():
                    messages.error(
                        request, f'Requisition Number "{req_number}" sudah digunakan!')
                    return redirect('warehouse:indirect_requisition_create')

                # Create requisition
                req = IndirectRequisition.objects.create(
                    req_number=req_number,
                    category_type=category_type,
                    issue_date=issue_date,
                    period_month=period_month,
                    period_year=period_year,
                    department=department,
                    purpose=purpose,
                    notes=notes,
                    created_by=request.user,
                    created_by_role=request.user.role,
                    created_by_fullname=request.user.full_name,
                    status='draft'
                )

                # Get items from selected category only
                items = Item.objects.filter(
                    is_active=True,
                    category__is_active=True,
                    category__category_type=category_type
                ).select_related('category')

                # Process items from form
                has_items = False
                for item_obj in items:
                    qty_key = f'quantity_{item_obj.sku}'
                    notes_key = f'notes_{item_obj.sku}'

                    qty_str = request.POST.get(qty_key, '').strip()
                    item_notes = request.POST.get(notes_key, '').strip()

                    if not qty_str:
                        continue

                    try:
                        qty = Decimal(qty_str)
                    except (ValueError, InvalidOperation):
                        continue

                    if qty <= 0:
                        continue

                    has_items = True

                    IndirectRequisitionItem.objects.create(
                        requisition=req,
                        item=item_obj,
                        quantity_requested=qty,
                        notes=item_notes
                    )

                if not has_items:
                    messages.error(request, 'Minimal harus ada 1 item!')
                    req.delete()
                    return redirect('warehouse:indirect_requisition_create')

                messages.success(
                    request,
                    f'✓ Indirect Requisition {req_number} berhasil dibuat! Status: Draft'
                )
                return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            import traceback
            print(traceback.format_exc())
            return redirect('warehouse:indirect_requisition_create')

    # Suggest requisition number
    suggested_req_number = generate_irq_number()

    # Current period
    from datetime import datetime
    today = datetime.now()

    context = {
        'suggested_req_number': suggested_req_number,
        'current_month': today.month,
        'current_year': today.year,
        'category_choices': IndirectRequisition.CATEGORY_TYPE_CHOICES,
    }

    return render(request, 'warehouse/indirect_req_form.html', context)


@login_required
def indirect_requisition_list(request):
    """List all Indirect Requisitions"""
    if not check_can_create_indirect_req(request.user) and \
       not check_can_approve_indirect_req_supervisor(request.user) and \
       not check_can_approve_indirect_req_manager(request.user) and \
       not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    category_filter = request.GET.get('category', '')
    period_filter = request.GET.get('period', '')

    reqs = IndirectRequisition.objects.select_related(
        'created_by',
        'supervisor_approved_by',
        'supervisor_rejected_by',
        'manager_approved_by',
        'manager_rejected_by',
        'processed_by'
    ).prefetch_related('items').all().order_by('-created_at')

    if search_query:
        reqs = reqs.filter(
            Q(req_number__icontains=search_query) |
            Q(purpose__icontains=search_query) |
            Q(department__icontains=search_query)
        )

    if status_filter:
        reqs = reqs.filter(status=status_filter)

    if category_filter:
        reqs = reqs.filter(category_type=category_filter)

    if period_filter:
        try:
            year, month = period_filter.split('-')
            reqs = reqs.filter(period_year=int(year), period_month=int(month))
        except:
            pass

    # Calculate stats with new statuses
    stats = {
        'total': reqs.count(),
        'draft': reqs.filter(status='draft').count(),
        'pending_supervisor': reqs.filter(status='pending_supervisor').count(),
        'pending_manager': reqs.filter(status='pending_manager').count(),
        'approved': reqs.filter(status='approved').count(),
        'processing': reqs.filter(status='processing').count(),
        'completed': reqs.filter(status='completed').count(),
        'rejected': reqs.filter(status__in=['rejected_supervisor', 'rejected']).count(),
    }

    # Add details
    reqs_with_details = []
    for req in reqs:
        reqs_with_details.append({
            'requisition': req,
            'total_items': req.get_total_items(),
        })

    context = {
        'requisitions': reqs_with_details,
        'stats': stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'period_filter': period_filter,
        'STATUS_CHOICES': IndirectRequisition.STATUS_CHOICES,
        'CATEGORY_CHOICES': IndirectRequisition.CATEGORY_TYPE_CHOICES,
        'can_create': check_can_create_indirect_req(request.user),
        'can_approve_supervisor': check_can_approve_indirect_req_supervisor(request.user),
        'can_approve_manager': check_can_approve_indirect_req_manager(request.user),
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/indirect_req_list.html', context)


@login_required
def indirect_requisition_detail(request, req_number):
    """Detail Indirect Requisition"""
    if not check_can_create_indirect_req(request.user) and \
       not check_can_approve_indirect_req_supervisor(request.user) and \
       not check_can_approve_indirect_req_manager(request.user) and \
       not check_warehouse_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    req = get_object_or_404(
        IndirectRequisition.objects.select_related(
            'created_by',
            'supervisor_approved_by',
            'supervisor_rejected_by',
            'manager_approved_by',
            'manager_rejected_by',
            'processed_by'
        ),
        req_number=req_number
    )

    items = req.items.select_related('item', 'location', 'batch').all()

    # Build timeline with 2-level approval
    timeline = [
        {
            'status': 'draft',
            'label': 'Requisition Created',
            'timestamp': req.created_at,
            'user': req.created_by,
            'role': req.created_by_role,
            'completed': True,
            'icon': 'fa-file-alt',
            'color': 'gray',
        }
    ]

    # Submitted for approval
    if req.status in ['pending_supervisor', 'approved_supervisor', 'rejected_supervisor',
                      'pending_manager', 'approved', 'rejected', 'processing', 'completed']:
        timeline.append({
            'status': 'pending_supervisor',
            'label': 'Submitted for Supervisor Approval',
            'timestamp': req.created_at,
            'user': req.created_by,
            'role': req.created_by_role,
            'completed': True,
            'icon': 'fa-paper-plane',
            'color': 'yellow',
        })

    # Supervisor approval/rejection
    if req.supervisor_approved_by:
        timeline.append({
            'status': 'approved_supervisor',
            'label': 'Approved by Supervisor',
            'timestamp': req.supervisor_approved_at,
            'user': req.supervisor_approved_by,
            'role': 'Supervisor',
            'notes': req.supervisor_approval_notes,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
        })

    if req.supervisor_rejected_by:
        timeline.append({
            'status': 'rejected_supervisor',
            'label': 'Rejected by Supervisor',
            'timestamp': req.supervisor_rejected_at,
            'user': req.supervisor_rejected_by,
            'role': 'Supervisor',
            'reason': req.supervisor_rejection_reason,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
        })

    # Manager approval (only if supervisor approved)
    if req.status in ['pending_manager', 'approved', 'rejected', 'processing', 'completed']:
        timeline.append({
            'status': 'pending_manager',
            'label': 'Pending Manager Approval',
            'timestamp': req.supervisor_approved_at,
            'user': None,
            'completed': req.status not in ['pending_manager'],
            'icon': 'fa-hourglass-half',
            'color': 'amber',
        })

    if req.manager_approved_by:
        timeline.append({
            'status': 'approved',
            'label': 'Approved by Manager (Final)',
            'timestamp': req.manager_approved_at,
            'user': req.manager_approved_by,
            'role': 'Manager',
            'notes': req.manager_approval_notes,
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'emerald',
        })

    if req.manager_rejected_by:
        timeline.append({
            'status': 'rejected',
            'label': 'Rejected by Manager (Final)',
            'timestamp': req.manager_rejected_at,
            'user': req.manager_rejected_by,
            'role': 'Manager',
            'reason': req.manager_rejection_reason,
            'completed': True,
            'icon': 'fa-ban',
            'color': 'rose',
        })

    # Processing
    if req.status in ['processing', 'completed']:
        timeline.append({
            'status': 'processing',
            'label': 'Processing at Outgoing Goods',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'role': 'Warehouse',
            'completed': req.status == 'completed',
            'icon': 'fa-cogs',
            'color': 'blue' if req.status == 'processing' else 'indigo',
        })

    if req.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'role': 'Warehouse',
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'indigo',
        })

    # Check permissions
    can_submit = (req.status == 'draft' and
                  req.created_by == request.user and
                  check_can_create_indirect_req(request.user))

    can_approve_supervisor = (req.status == 'pending_supervisor' and
                              check_can_approve_indirect_req_supervisor(request.user))

    can_approve_manager = (req.status == 'pending_manager' and
                           check_can_approve_indirect_req_manager(request.user))

    context = {
        'req': req,
        'items': items,
        'timeline': timeline,
        'can_submit': can_submit,
        'can_approve_supervisor': can_approve_supervisor,
        'can_approve_manager': can_approve_manager,
        'is_warehouse': check_warehouse_staff(request.user),
    }

    return render(request, 'warehouse/indirect_req_detail.html', context)


@login_required
@require_POST
def indirect_requisition_submit(request, req_number):
    """Submit requisition for approval"""
    if not check_can_create_indirect_req(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk submit requisition.')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    req = get_object_or_404(IndirectRequisition, req_number=req_number)

    if req.submit_for_approval():
        messages.success(
            request, f'✓ Requisition {req_number} berhasil disubmit untuk approval!')
    else:
        messages.error(request, 'Requisition tidak dapat disubmit.')

    return redirect('warehouse:indirect_requisition_detail', req_number=req_number)


@login_required
@require_POST
def indirect_requisition_approve_supervisor(request, req_number):
    """Approve requisition by supervisor (Level 1)"""
    if not check_can_approve_indirect_req_supervisor(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk approve sebagai supervisor.')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    notes = request.POST.get('notes', '').strip()

    if req.approve_by_supervisor(request.user, notes):
        messages.success(
            request, f'✓ Requisition {req_number} telah di-APPROVE oleh Supervisor! Menunggu Manager approval.')
    else:
        messages.error(request, 'Requisition tidak dapat di-approve.')

    return redirect('warehouse:indirect_requisition_detail', req_number=req_number)


@login_required
@require_POST
def indirect_requisition_reject_supervisor(request, req_number):
    """Reject requisition by supervisor (Level 1)"""
    if not check_can_approve_indirect_req_supervisor(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk reject sebagai supervisor.')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, 'Alasan reject wajib diisi!')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    if req.reject_by_supervisor(request.user, reason):
        messages.warning(
            request, f'Requisition {req_number} telah di-REJECT oleh Supervisor.')
    else:
        messages.error(request, 'Requisition tidak dapat di-reject.')

    return redirect('warehouse:indirect_requisition_detail', req_number=req_number)


@login_required
@require_POST
def indirect_requisition_approve_manager(request, req_number):
    """Approve requisition by manager (Level 2 - Final)"""
    if not check_can_approve_indirect_req_manager(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk approve sebagai manager.')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    notes = request.POST.get('notes', '').strip()

    if req.approve_by_manager(request.user, notes):
        messages.success(
            request, f'✓ Requisition {req_number} telah APPROVED FINAL oleh Manager! Siap diproses di Outgoing Goods.')
    else:
        messages.error(request, 'Requisition tidak dapat di-approve.')

    return redirect('warehouse:indirect_requisition_detail', req_number=req_number)


@login_required
@require_POST
def indirect_requisition_reject_manager(request, req_number):
    """Reject requisition by manager (Level 2 - Final)"""
    if not check_can_approve_indirect_req_manager(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk reject sebagai manager.')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, 'Alasan reject wajib diisi!')
        return redirect('warehouse:indirect_requisition_detail', req_number=req_number)

    if req.reject_by_manager(request.user, reason):
        messages.warning(
            request, f'Requisition {req_number} telah di-REJECT FINAL oleh Manager.')
    else:
        messages.error(request, 'Requisition tidak dapat di-reject.')

    return redirect('warehouse:indirect_requisition_detail', req_number=req_number)


@login_required
def api_get_indirect_items_by_category(request, category_type):
    """
    API endpoint untuk fetch items berdasarkan category type
    dengan current stock information
    """
    if not check_can_create_indirect_req(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        # Get items berdasarkan category_type
        items = Item.objects.filter(
            is_active=True,
            category__is_active=True,
            category__category_type=category_type
        ).select_related('category').order_by('name')

        items_data = []
        for item in items:
            # Calculate current stock
            current_stock = item.stock_records.filter(
                is_active=True
            ).aggregate(
                total=Sum('quantity_on_hand')
            )['total'] or Decimal('0.00')

            items_data.append({
                'sku': item.sku,
                'name': item.name,
                'category_name': item.category.name,
                'uom_usage': item.uom_usage,
                'current_stock': float(current_stock),
                'is_low_stock': current_stock < item.minimum_stock,
                'minimum_stock': float(item.minimum_stock),
            })

        return JsonResponse({
            'success': True,
            'items': items_data,
            'count': len(items_data)
        })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================================
# INDIRECT MATERIAL COST REPORT (Updated untuk Requisition)
# ============================================================

@login_required
def indirect_material_cost_report(request):
    """
    Laporan biaya indirect material per periode (dari Indirect Requisition yang completed)
    Untuk digunakan oleh Finance dalam alokasi HPP
    """
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Get filter parameters
    period_filter = request.GET.get('period', '')
    category_filter = request.GET.get('category', '')

    from datetime import datetime
    today = datetime.now()

    if period_filter:
        try:
            year, month = period_filter.split('-')
            filter_year = int(year)
            filter_month = int(month)
        except:
            filter_year = today.year
            filter_month = today.month
    else:
        filter_year = today.year
        filter_month = today.month

    # Get completed indirect requisitions for the period
    reqs = IndirectRequisition.objects.filter(
        status='completed',
        period_year=filter_year,
        period_month=filter_month
    ).select_related('processed_by', 'created_by')

    if category_filter:
        reqs = reqs.filter(category_type=category_filter)

    # Calculate totals by category
    from collections import defaultdict
    category_totals = defaultdict(lambda: {
        'total_cost': Decimal('0.00'),
        'req_count': 0,
        'items': []
    })

    for req in reqs:
        cat_type = req.get_category_type_display()

        # Calculate total cost from items
        items = req.items.all()
        req_total_cost = sum(item.total_cost for item in items)

        category_totals[cat_type]['total_cost'] += req_total_cost
        category_totals[cat_type]['req_count'] += 1

        # Get items breakdown
        for item in items:
            category_totals[cat_type]['items'].append({
                'req_number': req.req_number,
                'item_name': item.item.name,
                'sku': item.item.sku,
                'quantity': item.quantity_issued,
                'unit_cost': item.unit_cost,
                'total_cost': item.total_cost,
                'issue_date': req.issue_date,
            })

    grand_total = sum(cat['total_cost'] for cat in category_totals.values())

    # Period info
    months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
              'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    period_display = f"{months[filter_month]} {filter_year}"

    # Get finished jobs in this period (for allocation info)
    from apps.admin_produksi.models import Job
    finished_jobs_count = Job.objects.filter(
        status='FINISH',
        completed_at__year=filter_year,
        completed_at__month=filter_month
    ).count()

    # Calculate suggested allocation per job
    allocation_per_job = Decimal('0.00')
    if finished_jobs_count > 0:
        allocation_per_job = grand_total / finished_jobs_count

    context = {
        'filter_year': filter_year,
        'filter_month': filter_month,
        'period_display': period_display,
        'period_filter': f"{filter_year}-{filter_month:02d}",
        'category_filter': category_filter,
        'category_totals': dict(category_totals),
        'grand_total': grand_total,
        'finished_jobs_count': finished_jobs_count,
        'allocation_per_job': allocation_per_job,
        'requisitions': reqs,
        'category_choices': IndirectRequisition.CATEGORY_TYPE_CHOICES,
    }

    return render(request, 'warehouse/indirect_material_cost_report.html', context)
