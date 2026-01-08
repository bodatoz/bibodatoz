"""
Views untuk General Requisition & Purchase Order di Modul Keuangan
Finance staff bisa approve GR dan create/approve PO tanpa login ke warehouse
"""

from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.views.decorators.http import require_POST
from django.utils import timezone
from decimal import Decimal
import json

# Import models dari warehouse
from apps.keuangan.pdf_generators import generate_po_pdf
from apps.warehouse.models_requisition import (
    GeneralRequisition,
    GeneralRequisitionItem,
    PurchaseOrder,
    PurchaseOrderItem,
)
from apps.warehouse.models import Item, Supplier
from apps.warehouse.helpers import generate_po_number

from .helpers import (
    check_finance_staff,
    check_can_approve_gr_finance,
    check_can_create_po_finance,
    check_can_approve_po_finance,
)


# ============================================================
# GENERAL REQUISITION VIEWS
# ============================================================

@login_required
def general_requisition_list(request):
    """List all General Requisitions for Finance"""
    if not check_finance_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('keuangan:dashboard')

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
        'completed': grs.filter(status='completed').count(),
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
        'can_approve': check_can_approve_gr_finance(request.user),
    }

    return render(request, 'keuangan/requisition/gr_list.html', context)


@login_required
def general_requisition_detail(request, gr_number):
    """Detail General Requisition"""
    if not check_finance_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('keuangan:dashboard')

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
            'color': 'slate',
        }
    ]

    if gr.status in ['pending_approval', 'approved', 'declined', 'completed']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submitted for Approval',
            'timestamp': gr.created_at,
            'user': gr.created_by,
            'completed': True,
            'icon': 'fa-hourglass-half',
            'color': 'amber',
        })

    if gr.status in ['approved', 'completed']:
        timeline.append({
            'status': 'approved',
            'label': 'Approved',
            'timestamp': gr.approved_at,
            'user': gr.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
        })

    if gr.status == 'declined':
        timeline.append({
            'status': 'declined',
            'label': 'Declined',
            'timestamp': gr.declined_at,
            'user': gr.declined_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
        })

    if gr.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'PO Created',
            'timestamp': None,
            'user': None,
            'completed': True,
            'icon': 'fa-shopping-cart',
            'color': 'blue',
        })

    context = {
        'gr': gr,
        'items': items,
        'timeline': timeline,
        'can_approve': check_can_approve_gr_finance(request.user),
    }

    return render(request, 'keuangan/requisition/gr_detail.html', context)


@login_required
@require_POST
def general_requisition_approve(request, gr_number):
    """Approve GR"""
    if not check_can_approve_gr_finance(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk approve GR.')
        return redirect('keuangan:gr_detail', gr_number=gr_number)

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)
    notes = request.POST.get('notes', '').strip()

    if gr.approve(request.user, notes):
        messages.success(
            request, f'✓ GR {gr_number} telah APPROVED! Sekarang bisa dibuat Purchase Order.')
    else:
        messages.error(request, 'GR tidak dapat di-approve.')

    return redirect('keuangan:gr_detail', gr_number=gr_number)


@login_required
@require_POST
def general_requisition_decline(request, gr_number):
    """Decline GR"""
    if not check_can_approve_gr_finance(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk decline GR.')
        return redirect('keuangan:gr_detail', gr_number=gr_number)

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, 'Alasan decline wajib diisi!')
        return redirect('keuangan:gr_detail', gr_number=gr_number)

    if gr.decline(request.user, reason):
        messages.warning(request, f'GR {gr_number} telah di-decline.')
    else:
        messages.error(request, 'GR tidak dapat di-decline.')

    return redirect('keuangan:gr_detail', gr_number=gr_number)


# ============================================================
# PURCHASE ORDER VIEWS
# ============================================================

@login_required
def purchase_order_list(request):
    """List all Purchase Orders for Finance"""
    if not check_finance_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('keuangan:dashboard')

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
        'can_create': check_can_create_po_finance(request.user),
        'can_approve': check_can_approve_po_finance(request.user),
    }

    return render(request, 'keuangan/requisition/po_list.html', context)


@login_required
def purchase_order_create_from_gr(request, gr_number):
    """Create PO from approved GR"""
    if not check_can_create_po_finance(request.user):
        messages.error(
            request, 'Anda tidak memiliki izin untuk membuat Purchase Order.')
        return redirect('keuangan:po_list')

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)

    # Validate GR status
    if gr.status != 'approved':
        messages.error(
            request, 'Hanya GR yang sudah approved yang bisa dibuat PO!')
        return redirect('keuangan:gr_detail', gr_number=gr_number)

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
                    return redirect('keuangan:po_create_from_gr', gr_number=gr_number)

                # Check duplicate
                if PurchaseOrder.objects.filter(po_number=po_number).exists():
                    messages.error(
                        request, f'PO Number "{po_number}" sudah digunakan!')
                    return redirect('keuangan:po_create_from_gr', gr_number=gr_number)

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
                return redirect('keuangan:po_detail', po_number=po_number)

        except ValueError as e:
            messages.error(request, str(e))
            return redirect('keuangan:po_create_from_gr', gr_number=gr_number)
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('keuangan:po_create_from_gr', gr_number=gr_number)

    # Suggest PO number
    suggested_po_number = generate_po_number()

    context = {
        'gr': gr,
        'gr_items': gr_items,
        'suppliers': suppliers,
        'suggested_po_number': suggested_po_number,
    }

    return render(request, 'keuangan/requisition/po_form.html', context)


@login_required
def purchase_order_detail(request, po_number):
    """Detail Purchase Order"""
    if not check_finance_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('keuangan:dashboard')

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
            'color': 'slate',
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
            'color': 'amber',
        })

    if po.status in ['approved', 'partial', 'completed']:
        timeline.append({
            'status': 'approved',
            'label': 'Approved',
            'timestamp': po.approved_at,
            'user': po.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
        })

    if po.status in ['partial', 'completed']:
        timeline.append({
            'status': 'receiving',
            'label': 'Receiving Goods',
            'timestamp': None,
            'user': None,
            'completed': po.status == 'completed',
            'icon': 'fa-truck',
            'color': 'blue' if po.status == 'partial' else 'emerald',
        })

    context = {
        'po': po,
        'items': items,
        'timeline': timeline,
        'total_amount': po.get_total_amount(),
        'received_percentage': po.get_received_percentage(),
        'can_approve': check_can_approve_po_finance(request.user),
    }

    return render(request, 'keuangan/requisition/po_detail.html', context)


@login_required
@require_POST
def purchase_order_submit(request, po_number):
    """Submit PO for approval"""
    if not check_can_create_po_finance(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk submit PO.')
        return redirect('keuangan:po_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    if po.submit_for_approval():
        messages.success(
            request, f'✓ PO {po_number} berhasil disubmit untuk approval!')
    else:
        messages.error(request, 'PO tidak dapat disubmit.')

    return redirect('keuangan:po_detail', po_number=po_number)


@login_required
@require_POST
def purchase_order_approve(request, po_number):
    """Approve PO"""
    if not check_can_approve_po_finance(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk approve PO.')
        return redirect('keuangan:po_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)
    notes = request.POST.get('notes', '').strip()

    if po.approve(request.user, notes):
        messages.success(
            request, f'✓ PO {po_number} telah APPROVED! Menunggu barang datang.')
    else:
        messages.error(request, 'PO tidak dapat di-approve.')

    return redirect('keuangan:po_detail', po_number=po_number)


@login_required
@require_POST
def purchase_order_decline(request, po_number):
    """Decline PO"""
    if not check_can_approve_po_finance(request.user):
        messages.error(request, 'Anda tidak memiliki izin untuk decline PO.')
        return redirect('keuangan:po_detail', po_number=po_number)

    po = get_object_or_404(PurchaseOrder, po_number=po_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, 'Alasan decline wajib diisi!')
        return redirect('keuangan:po_detail', po_number=po_number)

    if po.decline(request.user, reason):
        messages.warning(request, f'PO {po_number} telah di-decline.')
    else:
        messages.error(request, 'PO tidak dapat di-decline.')

    return redirect('keuangan:po_detail', po_number=po_number)


@login_required
def purchase_order_pdf(request, po_number):
    """Generate PDF for Purchase Order"""
    if not check_finance_staff(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('keuangan:dashboard')

    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            'gr', 'supplier', 'created_by', 'approved_by'),
        po_number=po_number
    )

    try:
        # Generate PDF
        pdf_content = generate_po_pdf(po)

        # Create HTTP response
        response = HttpResponse(pdf_content, content_type='application/pdf')

        # Set filename
        filename = f"PO_{po_number}_{po.po_date.strftime('%Y%m%d')}.pdf"
        response['Content-Disposition'] = f'inline; filename="{filename}"'

        return response

    except Exception as e:
        messages.error(request, f'Error generating PDF: {str(e)}')
        return redirect('keuangan:po_detail', po_number=po_number)
