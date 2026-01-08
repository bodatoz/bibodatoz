import calendar
from datetime import timedelta, datetime, date
import os
import tempfile
from django.urls import reverse
from apps.warehouse.helpers import check_can_approve_production_return, check_can_create_production_return, generate_production_return_number
from apps.warehouse.helpers_stock_adjustment import generate_adjustment_number, get_current_stock_info, validate_adjustment_approval
from apps.warehouse.models_requisition import GeneralRequisition, IndirectRequisitionItem, JobRequisition, JobRequisitionItem, PurchaseOrderItem
from .utils.sunplus_reports import SunplusReportGenerator
from django.http import HttpResponse, FileResponse
from .models import GRNItem, GoodsReceiptNote, StockAdjustment, StockAdjustmentItem, StockTransaction
from .models import IndirectMaterialIssue, IndirectMaterialIssueItem
from django.views.decorators.http import require_POST
from apps.admin_produksi.models import Job
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
import json
from itertools import chain
from operator import attrgetter
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum, F, Case, When, Value, DecimalField, CharField
from django.core.paginator import Paginator
from decimal import Decimal
from .models import (
    Item, ProductionReturn, ProductionReturnItem, Stock, ItemCategory, Supplier, WarehouseLocation, StockBatch
)


def check_warehouse_admin(user):
    """Helper function to check if user is warehouse admin or superadmin"""
    return user.role == 'warehouse_admin' or user.is_superuser or user.role == 'superadmin' or user.role == 'keuangan' or user.role == 'manager'


def check_acces_warehouse(user):
    """Helper function to check if user is warehouse admin or superadmin"""
    return user.role == 'warehouse_admin' or user.is_superuser or user.role == 'superadmin' or user.role == 'staff_produksi' or user.role == 'admin' or user.role == 'supervisor' or user.role == 'keuangan' or user.role == 'head_maintenance' or user.role == 'manager'


def check_superadmin(user):
    """Helper function to check if user is superadmin"""
    return user.is_superuser or user.role == 'superadmin'


def general_requisition_verify(request, gr_number):
    """
    ✅ GR Verification Page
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
        'chief_editorial',
        'keuangan',
        'staff_keuangan',
    ]

    if request.user.role not in ALLOWED_VERIFY_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            f'❌ Access Denied. Only authorized personnel can verify GR documents.<br>'
            f'Your role: <strong>{request.user.get_role_display()}</strong><br>'
            f'Allowed roles: Manager, Supervisor, Keuangan, Warehouse Admin, etc.'
        )

        # Redirect to appropriate dashboard based on role
        if request.user.role in ['operator', 'non-operator']:
            return redirect('operator:dashboard')
        elif request.user.role in ['supervisor', 'manager']:
            return redirect('supervisor:dashboard')
        elif request.user.role in ['keuangan', 'staff_keuangan']:
            return redirect('keuangan:dashboard')
        elif request.user.role == 'warehouse_admin':
            return redirect('warehouse:dashboard')
        elif request.user.role in ['maintenance', 'head_maintenance']:
            return redirect('maintenance:dashboard')
        else:
            return redirect('landing:login_portal')

    gr = get_object_or_404(
        GeneralRequisition.objects.select_related(
            'created_by', 'approved_by', 'declined_by'
        ),
        gr_number=gr_number
    )

    # ✅ Check if GR is approved
    if gr.status not in ['approved', 'completed']:
        messages.warning(
            request,
            f'⚠️ This GR ({gr_number}) has not been approved yet.<br>'
            f'Current status: <strong>{gr.get_status_display()}</strong>'
        )

    # ✅ Signature verification data
    signature_data = {
        'submitter': {
            'exists': bool(gr.submitter_signature),
            'user': gr.created_by,
            'timestamp': gr.created_at,
        },
        'supervisor': {
            'exists': bool(gr.supervisor_signature) if gr.status == 'approved' else False,
            'profile_exists': bool(gr.approved_by and gr.approved_by.signature) if gr.status == 'approved' else False,
            'user': gr.approved_by if gr.status == 'approved' else None,
            'timestamp': gr.approved_at if gr.status == 'approved' else None,
        }
    }

    # Can compare supervisor signatures?
    if gr.status == 'approved':
        if gr.supervisor_signature and gr.approved_by and gr.approved_by.signature:
            signature_data['supervisor']['can_compare'] = True
        elif gr.supervisor_signature:
            signature_data['supervisor']['can_compare'] = False
            signature_data['supervisor']['note'] = 'Profile signature not uploaded by approver'
        elif gr.approved_by and gr.approved_by.signature:
            signature_data['supervisor']['can_compare'] = False
            signature_data['supervisor']['note'] = 'Document approved before digital signature feature was implemented'
        else:
            signature_data['supervisor']['can_compare'] = False
            signature_data['supervisor']['note'] = 'No signatures available'

    context = {
        'gr': gr,
        'page_title': f'Verification - {gr_number}',
        'signature_data': signature_data,
        'verifier': request.user,
        'verification_time': timezone.now(),
    }

    return render(request, 'warehouse/gr_verify.html', context)


@login_required
def dashboard(request):
    """Dashboard utama Warehouse Admin dengan inventory overview"""

    if not check_acces_warehouse(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    # Get filter parameters
    category_filter = request.GET.get('category', '')
    location_filter = request.GET.get('location', '')
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', 'all')

    # Get total items
    total_items = Item.objects.filter(is_active=True).count()

    # Get total stock value
    total_stock_value = Stock.objects.filter(is_active=True).aggregate(
        total=Sum('total_value')
    )['total'] or Decimal('0.00')

    # Get low stock items count
    low_stock_items = []
    for item in Item.objects.filter(is_active=True):
        current_stock = item.get_current_stock()
        if current_stock < item.minimum_stock:
            low_stock_items.append(item)

    low_stock_count = len(low_stock_items)

    # Get total categories
    total_categories = ItemCategory.objects.filter(is_active=True).count()

    # Get total suppliers
    total_suppliers = Supplier.objects.filter(is_active=True).count()

    # Get total locations
    total_locations = WarehouseLocation.objects.filter(is_active=True).count()

    # Get stock by category for pie chart
    stock_by_category = []
    categories = ItemCategory.objects.filter(is_active=True)
    for category in categories:
        category_value = Stock.objects.filter(
            item__category=category,
            is_active=True
        ).aggregate(total=Sum('total_value'))['total'] or Decimal('0.00')

        if category_value > 0:
            stock_by_category.append({
                'name': category.name,
                'value': float(category_value),
                'type': category.get_category_type_display(),
                'code': category.code
            })

    # Get monthly stock movement for line chart (last 6 months)
    from datetime import datetime, timedelta
    today = datetime.now().date()
    six_months_ago = today - timedelta(days=180)

    monthly_movements = []
    for i in range(6):
        month_date = today - timedelta(days=30 * i)
        month_start = month_date.replace(day=1)

        if month_date.month == 12:
            month_end = month_date.replace(day=31)
        else:
            next_month = month_date.replace(day=28) + timedelta(days=4)
            month_end = next_month - timedelta(days=next_month.day)

        # Incoming (positive quantities)
        incoming = StockTransaction.objects.filter(
            transaction_date__gte=month_start,
            transaction_date__lte=month_end,
            transaction_type__in=['incoming',
                                  'return_from_production', 'adjustment_in']
        ).aggregate(total=Sum('total_value'))['total'] or Decimal('0.00')

        # Outgoing (negative quantities - get absolute value)
        outgoing = StockTransaction.objects.filter(
            transaction_date__gte=month_start,
            transaction_date__lte=month_end,
            transaction_type__in=['outgoing_job',
                                  'outgoing_indirect', 'adjustment_out']
        ).aggregate(total=Sum('total_value'))['total'] or Decimal('0.00')

        monthly_movements.insert(0, {
            'month': month_start.strftime('%b %Y'),
            'incoming': float(incoming),
            'outgoing': float(abs(outgoing))
        })

    # Build query for inventory table with filters
    inventory_query = Stock.objects.filter(
        is_active=True,
        quantity_on_hand__gt=0
    ).select_related('item', 'item__category', 'location')

    # Apply filters
    if category_filter:
        inventory_query = inventory_query.filter(
            item__category__code=category_filter)

    if location_filter:
        inventory_query = inventory_query.filter(
            location__code=location_filter)

    if search_query:
        inventory_query = inventory_query.filter(
            Q(item__sku__icontains=search_query) |
            Q(item__name__icontains=search_query)
        )

    # Get all inventory with aggregation
    inventory_items = []
    items_dict = {}

    for stock in inventory_query:
        item_key = stock.item.sku

        if item_key not in items_dict:
            items_dict[item_key] = {
                'item': stock.item,
                'total_qty': Decimal('0.00'),
                'total_value': Decimal('0.00'),
                'locations': [],
                'avg_unit_cost': Decimal('0.00')
            }

        items_dict[item_key]['total_qty'] += stock.quantity_on_hand
        items_dict[item_key]['total_value'] += stock.total_value
        items_dict[item_key]['locations'].append({
            'code': stock.location.code,
            'name': stock.location.name,
            'qty': stock.quantity_on_hand
        })

    # Calculate average unit cost and check low stock status
    for item_key, data in items_dict.items():
        if data['total_qty'] > 0:
            data['avg_unit_cost'] = data['total_value'] / data['total_qty']

        is_low = data['total_qty'] < data['item'].minimum_stock

        # Apply status filter
        if status_filter == 'low' and not is_low:
            continue
        elif status_filter == 'normal' and is_low:
            continue

        data['is_low'] = is_low
        inventory_items.append(data)

    # Sort by total value (descending)
    inventory_items = sorted(
        inventory_items, key=lambda x: x['total_value'], reverse=True)

    # Pagination
    paginator = Paginator(inventory_items, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Get all categories and locations for filter dropdowns
    all_categories = ItemCategory.objects.filter(
        is_active=True).order_by('name')
    all_locations = WarehouseLocation.objects.filter(
        is_active=True).order_by('code')

    context = {
        'total_items': total_items,
        'total_stock_value': total_stock_value,
        'low_stock_count': low_stock_count,
        'total_categories': total_categories,
        'total_suppliers': total_suppliers,
        'total_locations': total_locations,
        'stock_by_category': stock_by_category,
        'monthly_movements': monthly_movements,
        'page_obj': page_obj,
        'all_categories': all_categories,
        'all_locations': all_locations,
        'category_filter': category_filter,
        'location_filter': location_filter,
        'search_query': search_query,
        'status_filter': status_filter,
        'low_stock_items': low_stock_items[:5],
    }

    return render(request, 'warehouse/dashboard.html', context)


# ============================================================
# CATEGORIES MANAGEMENT
# ============================================================

@login_required
def categories_list(request):
    """List semua kategori"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search functionality
    search_query = request.GET.get('search', '')
    category_type_filter = request.GET.get('type', '')

    categories = ItemCategory.objects.all().order_by('-created_at')

    if search_query:
        categories = categories.filter(
            Q(code__icontains=search_query) |
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    if category_type_filter:
        categories = categories.filter(category_type=category_type_filter)

    # Get item count per category
    categories_with_count = []
    for category in categories:
        item_count = category.items.filter(is_active=True).count()
        categories_with_count.append({
            'category': category,
            'item_count': item_count
        })

    context = {
        'categories': categories_with_count,
        'search_query': search_query,
        'category_type_filter': category_type_filter,
        'category_types': ItemCategory.CATEGORY_TYPE_CHOICES,
    }

    return render(request, 'warehouse/categories_list.html', context)


@login_required
def category_create(request):
    """Create kategori baru"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dasboard')

    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        name = request.POST.get('name', '').strip()
        category_type = request.POST.get('category_type')
        description = request.POST.get('description', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        # Validation
        if not code or not name or not category_type:
            messages.error(
                request, 'Kode, Nama, dan Tipe kategori wajib diisi!')
            return redirect('warehouse:categories_list')

        # Check duplicate code
        if ItemCategory.objects.filter(code=code).exists():
            messages.error(request, f'Kode kategori "{code}" sudah digunakan!')
            return redirect('warehouse:categories_list')

        # Create category
        ItemCategory.objects.create(
            code=code,
            name=name,
            category_type=category_type,
            description=description,
            is_active=is_active
        )

        messages.success(request, f'Kategori "{name}" berhasil ditambahkan!')
        return redirect('warehouse:categories_list')

    return redirect('warehouse:categories_list')


@login_required
def category_edit(request, code):
    """Edit kategori"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    category = get_object_or_404(ItemCategory, code=code)

    if request.method == 'POST':
        category.name = request.POST.get('name', '').strip()
        category.category_type = request.POST.get('category_type')
        category.description = request.POST.get('description', '').strip()
        category.is_active = request.POST.get('is_active') == 'on'

        category.save()

        messages.success(
            request, f'Kategori "{category.name}" berhasil diupdate!')
        return redirect('warehouse:categories_list')

    return redirect('warehouse:categories_list')


@login_required
def category_delete(request, code):
    """Delete kategori"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    category = get_object_or_404(ItemCategory, code=code)

    # Check if category has items
    if category.items.exists():
        messages.error(
            request, f'Kategori "{category.name}" tidak dapat dihapus karena masih memiliki item!')
        return redirect('warehouse:categories_list')

    category_name = category.name
    category.delete()

    messages.success(request, f'Kategori "{category_name}" berhasil dihapus!')
    return redirect('warehouse:categories_list')


# ============================================================
# SUPPLIERS MANAGEMENT
# ============================================================

@login_required
def suppliers_list(request):
    """List semua supplier"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search functionality
    search_query = request.GET.get('search', '')

    suppliers = Supplier.objects.all().order_by('-created_at')

    if search_query:
        suppliers = suppliers.filter(
            Q(code__icontains=search_query) |
            Q(name__icontains=search_query) |
            Q(contact_person__icontains=search_query) |
            Q(phone__icontains=search_query)
        )

    context = {
        'suppliers': suppliers,
        'search_query': search_query,
    }

    return render(request, 'warehouse/suppliers_list.html', context)


@login_required
def supplier_create(request):
    """Create supplier baru"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        name = request.POST.get('name', '').strip()
        contact_person = request.POST.get('contact_person', '').strip()
        phone = request.POST.get('phone', '').strip()
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        notes = request.POST.get('notes', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        # Validation
        if not code or not name:
            messages.error(request, 'Kode dan Nama supplier wajib diisi!')
            return redirect('warehouse:suppliers_list')

        # Check duplicate code
        if Supplier.objects.filter(code=code).exists():
            messages.error(request, f'Kode supplier "{code}" sudah digunakan!')
            return redirect('warehouse:suppliers_list')

        # Create supplier
        Supplier.objects.create(
            code=code,
            name=name,
            contact_person=contact_person,
            phone=phone,
            email=email,
            address=address,
            notes=notes,
            is_active=is_active
        )

        messages.success(request, f'Supplier "{name}" berhasil ditambahkan!')
        return redirect('warehouse:suppliers_list')

    return redirect('warehouse:suppliers_list')


@login_required
def supplier_edit(request, code):
    """Edit supplier"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    supplier = get_object_or_404(Supplier, code=code)

    if request.method == 'POST':
        supplier.name = request.POST.get('name', '').strip()
        supplier.contact_person = request.POST.get(
            'contact_person', '').strip()
        supplier.phone = request.POST.get('phone', '').strip()
        supplier.email = request.POST.get('email', '').strip()
        supplier.address = request.POST.get('address', '').strip()
        supplier.notes = request.POST.get('notes', '').strip()
        supplier.is_active = request.POST.get('is_active') == 'on'

        supplier.save()

        messages.success(
            request, f'Supplier "{supplier.name}" berhasil diupdate!')
        return redirect('warehouse:suppliers_list')

    return redirect('warehouse:suppliers_list')


@login_required
def supplier_delete(request, code):
    """Delete supplier"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    supplier = get_object_or_404(Supplier, code=code)

    supplier_name = supplier.name
    supplier.delete()

    messages.success(request, f'Supplier "{supplier_name}" berhasil dihapus!')
    return redirect('warehouse:suppliers_list')


# ============================================================
# LOCATIONS MANAGEMENT
# ============================================================

@login_required
def locations_list(request):
    """List semua lokasi gudang"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search functionality
    search_query = request.GET.get('search', '')
    location_type_filter = request.GET.get('type', '')

    locations = WarehouseLocation.objects.all().order_by('code')

    if search_query:
        locations = locations.filter(
            Q(code__icontains=search_query) |
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    if location_type_filter:
        locations = locations.filter(location_type=location_type_filter)

    context = {
        'locations': locations,
        'search_query': search_query,
        'location_type_filter': location_type_filter,
        'location_types': WarehouseLocation.LOCATION_TYPE_CHOICES,
    }

    return render(request, 'warehouse/locations_list.html', context)


@login_required
def location_create(request):
    """Create lokasi baru"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        name = request.POST.get('name', '').strip()
        location_type = request.POST.get('location_type')
        parent_location_code = request.POST.get('parent_location', '').strip()
        capacity = request.POST.get('capacity', '').strip()
        description = request.POST.get('description', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        # Validation
        if not code or not name or not location_type:
            messages.error(request, 'Kode, Nama, dan Tipe lokasi wajib diisi!')
            return redirect('warehouse:locations_list')

        # Check duplicate code
        if WarehouseLocation.objects.filter(code=code).exists():
            messages.error(request, f'Kode lokasi "{code}" sudah digunakan!')
            return redirect('warehouse:locations_list')

        # Get parent location
        parent_location = None
        if parent_location_code:
            try:
                parent_location = WarehouseLocation.objects.get(
                    code=parent_location_code)
            except WarehouseLocation.DoesNotExist:
                pass

        # Parse capacity
        capacity_value = None
        if capacity:
            try:
                capacity_value = Decimal(capacity)
            except:
                pass

        # Create location
        WarehouseLocation.objects.create(
            code=code,
            name=name,
            location_type=location_type,
            parent_location=parent_location,
            capacity=capacity_value,
            description=description,
            is_active=is_active
        )

        messages.success(request, f'Lokasi "{name}" berhasil ditambahkan!')
        return redirect('warehouse:locations_list')

    return redirect('warehouse:locations_list')


@login_required
def location_edit(request, code):
    """Edit lokasi"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    location = get_object_or_404(WarehouseLocation, code=code)

    if request.method == 'POST':
        location.name = request.POST.get('name', '').strip()
        location.location_type = request.POST.get('location_type')

        # Parent location
        parent_location_code = request.POST.get('parent_location', '').strip()
        if parent_location_code:
            try:
                location.parent_location = WarehouseLocation.objects.get(
                    code=parent_location_code)
            except WarehouseLocation.DoesNotExist:
                location.parent_location = None
        else:
            location.parent_location = None

        # Capacity
        capacity = request.POST.get('capacity', '').strip()
        if capacity:
            try:
                location.capacity = Decimal(capacity)
            except:
                location.capacity = None
        else:
            location.capacity = None

        location.description = request.POST.get('description', '').strip()
        location.is_active = request.POST.get('is_active') == 'on'

        location.save()

        messages.success(
            request, f'Lokasi "{location.name}" berhasil diupdate!')
        return redirect('warehouse:locations_list')

    return redirect('warehouse:locations_list')


@login_required
def location_delete(request, code):
    """Delete lokasi"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    location = get_object_or_404(WarehouseLocation, code=code)

    # Check if location has stocks
    if location.stocks.exists():
        messages.error(
            request, f'Lokasi "{location.name}" tidak dapat dihapus karena masih memiliki stock!')
        return redirect('warehouse:locations_list')

    # Check if location has sub-locations
    if location.sub_locations.exists():
        messages.error(
            request, f'Lokasi "{location.name}" tidak dapat dihapus karena masih memiliki sub-lokasi!')
        return redirect('warehouse:locations_list')

    location_name = location.name
    location.delete()

    messages.success(request, f'Lokasi "{location_name}" berhasil dihapus!')
    return redirect('warehouse:locations_list')

# ============================================================
# ITEMS MANAGEMENT
# ============================================================


@login_required
def items_list(request):
    """List semua item"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search functionality
    search_query = request.GET.get('search', '')
    category_filter = request.GET.get('category', '')

    items = Item.objects.select_related('category', 'default_location').filter(
        is_active=True).order_by('-created_at')

    if search_query:
        items = items.filter(
            Q(sku__icontains=search_query) |
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    if category_filter:
        items = items.filter(category__code=category_filter)

    # Get items with stock info
    items_with_stock = []
    for item in items:
        current_stock = item.get_current_stock()
        items_with_stock.append({
            'item': item,
            'current_stock': current_stock,
            'is_low': item.is_low_stock()
        })

    # Get categories for filter
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')

    context = {
        'items': items_with_stock,
        'search_query': search_query,
        'category_filter': category_filter,
        'categories': categories,
        'is_superadmin': check_superadmin(request.user),
    }

    return render(request, 'warehouse/items_list.html', context)


@login_required
def item_movement_detail(request, sku):
    item = get_object_or_404(Item, sku=sku)

    # Filter Parameters
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    location_id = request.GET.get('location')

    # Base Query: Gunakan StockTransaction (Ledger)
    # Ini jauh lebih cepat dan akurat daripada menggabungkan PO/Req manual
    movements = StockTransaction.objects.filter(item=item).select_related(
        'location',
        'batch',
        'created_by',
        'job_number'
    ).order_by('-transaction_date', '-created_at')

    # Apply Filters
    if start_date:
        movements = movements.filter(transaction_date__gte=start_date)
    if end_date:
        movements = movements.filter(transaction_date__lte=end_date)
    if location_id:
        movements = movements.filter(location_id=location_id)

    # Calculate Summaries (Untuk Header Card)
    total_in = movements.filter(quantity__gt=0).aggregate(
        Sum('quantity'))['quantity__sum'] or 0
    total_out = movements.filter(quantity__lt=0).aggregate(
        Sum('quantity'))['quantity__sum'] or 0

    # Pagination (Sunplus biasanya 50-100 baris per halaman)
    paginator = Paginator(movements, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Ambil lokasi untuk dropdown filter
    locations = WarehouseLocation.objects.filter(is_active=True)

    context = {
        'item': item,
        'movements': page_obj,
        'locations': locations,
        'current_stock': item.get_current_stock(),
        'total_in': total_in,
        'total_out': abs(total_out),
        'filter_start_date': start_date,
        'filter_end_date': end_date,
        'filter_location': int(location_id) if location_id else '',
    }

    return render(request, 'warehouse/item_movement_detail.html', context)


@login_required
def item_create(request):
    """Create item baru"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    locations = WarehouseLocation.objects.filter(
        is_active=True).order_by('code')

    if request.method == 'POST':
        sku = request.POST.get('sku', '').strip().upper()
        name = request.POST.get('name', '').strip()
        category_code = request.POST.get('category')
        description = request.POST.get('description', '').strip()

        uom_purchase = request.POST.get('uom_purchase', '').strip()
        uom_stock = request.POST.get('uom_stock', '').strip()
        uom_usage = request.POST.get('uom_usage', '').strip()

        purchase_to_stock_factor = request.POST.get(
            'purchase_to_stock_factor', '1')
        stock_to_usage_factor = request.POST.get('stock_to_usage_factor', '1')

        minimum_stock = request.POST.get('minimum_stock', '0')
        reorder_point = request.POST.get('reorder_point', '0')

        default_location_code = request.POST.get(
            'default_location', '').strip()
        is_batch_tracked = request.POST.get('is_batch_tracked') == 'on'

        # Validation
        if not sku or not name or not category_code:
            messages.error(request, 'SKU, Nama, dan Kategori wajib diisi!')
            return render(request, 'warehouse/item_form.html', {
                'categories': categories,
                'locations': locations,
            })

        if not uom_purchase or not uom_stock or not uom_usage:
            messages.error(request, 'Unit of Measure wajib diisi!')
            return render(request, 'warehouse/item_form.html', {
                'categories': categories,
                'locations': locations,
            })

        # Check duplicate SKU
        if Item.objects.filter(sku=sku).exists():
            messages.error(request, f'SKU "{sku}" sudah digunakan!')
            return render(request, 'warehouse/item_form.html', {
                'categories': categories,
                'locations': locations,
            })

        # Get category
        try:
            category = ItemCategory.objects.get(code=category_code)
        except ItemCategory.DoesNotExist:
            messages.error(request, 'Kategori tidak valid!')
            return render(request, 'warehouse/item_form.html', {
                'categories': categories,
                'locations': locations,
            })

        # Get default location
        default_location = None
        if default_location_code:
            try:
                default_location = WarehouseLocation.objects.get(
                    code=default_location_code)
            except WarehouseLocation.DoesNotExist:
                pass

        # Parse decimal values
        try:
            purchase_to_stock_factor = Decimal(purchase_to_stock_factor)
            stock_to_usage_factor = Decimal(stock_to_usage_factor)
            minimum_stock = Decimal(minimum_stock)
            reorder_point = Decimal(reorder_point)
        except:
            messages.error(request, 'Format angka tidak valid!')
            return render(request, 'warehouse/item_form.html', {
                'categories': categories,
                'locations': locations,
            })

        # Create item
        Item.objects.create(
            sku=sku,
            name=name,
            category=category,
            description=description,
            uom_purchase=uom_purchase,
            uom_stock=uom_stock,
            uom_usage=uom_usage,
            purchase_to_stock_factor=purchase_to_stock_factor,
            stock_to_usage_factor=stock_to_usage_factor,
            minimum_stock=minimum_stock,
            reorder_point=reorder_point,
            default_location=default_location,
            is_batch_tracked=is_batch_tracked,
        )

        messages.success(request, f'Item "{name}" berhasil ditambahkan!')
        return redirect('warehouse:items_list')

    context = {
        'categories': categories,
        'locations': locations,
    }

    return render(request, 'warehouse/item_form.html', context)


@login_required
def item_edit(request, sku):
    """Edit item"""
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('landing:home')

    item = get_object_or_404(Item, sku=sku)
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')
    locations = WarehouseLocation.objects.filter(
        is_active=True).order_by('code')

    if request.method == 'POST':
        item.name = request.POST.get('name', '').strip()

        category_code = request.POST.get('category')
        try:
            item.category = ItemCategory.objects.get(code=category_code)
        except ItemCategory.DoesNotExist:
            messages.error(request, 'Kategori tidak valid!')
            return render(request, 'warehouse/item_form.html', {
                'item': item,
                'categories': categories,
                'locations': locations,
                'is_edit': True,
            })

        item.description = request.POST.get('description', '').strip()

        item.uom_purchase = request.POST.get('uom_purchase', '').strip()
        item.uom_stock = request.POST.get('uom_stock', '').strip()
        item.uom_usage = request.POST.get('uom_usage', '').strip()

        try:
            item.purchase_to_stock_factor = Decimal(
                request.POST.get('purchase_to_stock_factor', '1'))
            item.stock_to_usage_factor = Decimal(
                request.POST.get('stock_to_usage_factor', '1'))
            item.minimum_stock = Decimal(
                request.POST.get('minimum_stock', '0'))
            item.reorder_point = Decimal(
                request.POST.get('reorder_point', '0'))
        except:
            messages.error(request, 'Format angka tidak valid!')
            return render(request, 'warehouse/item_form.html', {
                'item': item,
                'categories': categories,
                'locations': locations,
                'is_edit': True,
            })

        # Default location
        default_location_code = request.POST.get(
            'default_location', '').strip()
        if default_location_code:
            try:
                item.default_location = WarehouseLocation.objects.get(
                    code=default_location_code)
            except WarehouseLocation.DoesNotExist:
                item.default_location = None
        else:
            item.default_location = None

        item.is_batch_tracked = request.POST.get('is_batch_tracked') == 'on'

        item.save()

        messages.success(request, f'Item "{item.name}" berhasil diupdate!')
        return redirect('warehouse:items_list')

    context = {
        'item': item,
        'categories': categories,
        'locations': locations,
        'is_edit': True,
    }

    return render(request, 'warehouse/item_form.html', context)


@login_required
def item_delete(request, sku):
    """Delete item - Only Superadmin"""
    # Check if user is superadmin
    if not check_superadmin(request.user):
        messages.error(
            request,
            'Anda tidak memiliki izin untuk menghapus item. Hanya Superadmin yang dapat melakukan tindakan ini.'
        )
        return redirect('warehouse:items_list')

    item = get_object_or_404(Item, sku=sku)

    # Check if item has stock
    if item.stock_records.exists():
        messages.error(
            request,
            f'Item "{item.name}" tidak dapat dihapus karena masih memiliki stock records!'
        )
        return redirect('warehouse:items_list')

    item_name = item.name
    item.delete()

    messages.success(request, f'Item "{item_name}" berhasil dihapus!')
    return redirect('warehouse:items_list')


# API endpoint untuk get stock availability by location
@login_required
def api_get_stock_by_location(request, sku, location_code):
    """Get available stock for item at specific location"""
    if not check_warehouse_admin(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        item = Item.objects.get(sku=sku)
        location = WarehouseLocation.objects.get(code=location_code)

        # Get all stock records at this location
        stocks = Stock.objects.filter(
            item=item,
            location=location,
            is_active=True
        ).select_related('batch')

        stock_list = []
        for stock in stocks:
            stock_list.append({
                'batch_id': stock.batch.id if stock.batch else None,
                'batch_number': stock.batch.batch_number if stock.batch else 'No Batch',
                'quantity_available': float(stock.get_available_quantity()),
                'unit_cost': float(stock.unit_cost),
            })

        return JsonResponse({
            'stocks': stock_list,
            'total_available': float(sum(s.get_available_quantity() for s in stocks)),
        })
    except Item.DoesNotExist:
        return JsonResponse({'error': 'Item not found'}, status=404)
    except WarehouseLocation.DoesNotExist:
        return JsonResponse({'error': 'Location not found'}, status=404)


# API endpoint untuk get item details (AJAX)
@login_required
def api_get_item_details(request, sku):
    """Get item details for GRN form"""
    if not check_warehouse_admin(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        item = Item.objects.select_related(
            'category', 'default_location').get(sku=sku)

        data = {
            'sku': item.sku,
            'name': item.name,
            'category': item.category.name,
            'uom_purchase': item.uom_purchase,
            'uom_stock': item.uom_stock,
            'is_batch_tracked': item.is_batch_tracked,
            'default_location': item.default_location.code if item.default_location else '',
            'current_stock': float(item.get_current_stock()),
        }

        return JsonResponse(data)
    except Item.DoesNotExist:
        return JsonResponse({'error': 'Item not found'}, status=404)


# ============================================================
# GOODS RECEIPT NOTE (GRN) MANAGEMENT
# ============================================================


@login_required
def grn_list(request):
    """
    List semua GRN (Goods Receipt Notes).

    IMPORTANT: GRN adalah DOKUMEN saja, bukan business logic.
    Stock sudah di-update di incoming_goods_receive() sebelum GRN dibuat.
    """
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search and filter
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    supplier_filter = request.GET.get('supplier', '')

    grns = GoodsReceiptNote.objects.select_related(
        'supplier', 'received_by', 'purchase_order'
    ).all().order_by('-created_at')

    if search_query:
        grns = grns.filter(
            Q(grn_number__icontains=search_query) |
            Q(supplier_invoice_number__icontains=search_query) |
            Q(supplier_delivery_note__icontains=search_query) |
            Q(purchase_order__po_number__icontains=search_query)
        )

    if status_filter:
        grns = grns.filter(status=status_filter)

    if supplier_filter:
        grns = grns.filter(supplier__code=supplier_filter)

    # Get GRNs with calculated values
    grns_with_details = []
    for grn in grns:
        grns_with_details.append({
            'grn': grn,
            'total_items': grn.get_total_items(),
            'total_value': grn.get_total_value(),
        })

    # Get suppliers for filter
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    context = {
        'grns': grns_with_details,
        'search_query': search_query,
        'status_filter': status_filter,
        'supplier_filter': supplier_filter,
        'suppliers': suppliers,
        'status_choices': GoodsReceiptNote.STATUS_CHOICES,
    }

    return render(request, 'warehouse/grn_list.html', context)


@login_required
def grn_detail(request, grn_number):
    """
    Detail GRN (Goods Receipt Note).

    IMPORTANT: GRN adalah DOKUMEN saja untuk print/archive.
    Data di sini adalah COPY dari PO yang sudah completed.
    Stock sudah di-update di incoming_goods_receive(), BUKAN di sini.
    """
    if not check_warehouse_admin(request.user):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    grn = get_object_or_404(
        GoodsReceiptNote.objects.select_related(
            'supplier',
            'received_by',
            'purchase_order'
        ),
        grn_number=grn_number
    )

    # Get items with calculated stock quantities
    items = grn.items.select_related(
        'item',
        'item__category',
        'location',
        'batch'
    ).all()

    context = {
        'grn': grn,
        'items': items,
        'total_value': grn.get_total_value(),
    }

    return render(request, 'warehouse/grn_detail.html', context)


# API endpoint untuk get item details (AJAX)
@login_required
def api_get_item_details(request, sku):
    """Get item details for GRN form"""
    if not check_warehouse_admin(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        item = Item.objects.select_related(
            'category', 'default_location').get(sku=sku)

        data = {
            'sku': item.sku,
            'name': item.name,
            'category': item.category.name,
            'uom_purchase': item.uom_purchase,
            'uom_stock': item.uom_stock,
            'is_batch_tracked': item.is_batch_tracked,
            'default_location': item.default_location.code if item.default_location else '',
            'current_stock': float(item.get_current_stock()),
        }

        return JsonResponse(data)
    except Item.DoesNotExist:
        return JsonResponse({'error': 'Item not found'}, status=404)


# ============================================================
# PRODUCTION RETURN MANAGEMENT
# ============================================================

@login_required
def production_return_list(request):
    """
    List semua Production Return.
    Access: warehouse_admin, admin_produksi, staff_produksi, superadmin
    """
    # Permission check
    user_role = getattr(request.user, 'role', None)
    if not (check_can_create_production_return(request.user) or
            check_can_approve_production_return(request.user)):
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('warehouse:dashboard')

    # Search and filter
    search_query = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    job_filter = request.GET.get('job', '').strip()

    returns = ProductionReturn.objects.select_related(
        'job_number', 'created_by', 'approved_by', 'completed_by'
    ).all()

    if search_query:
        returns = returns.filter(
            Q(return_number__icontains=search_query) |
            Q(job_number__job_number__icontains=search_query) |
            Q(return_reason__icontains=search_query)
        )

    if status_filter:
        returns = returns.filter(status=status_filter)

    if job_filter:
        returns = returns.filter(job_number__job_number__icontains=job_filter)

    # Add calculated fields
    returns_with_details = []
    for ret in returns:
        returns_with_details.append({
            'return': ret,
            'total_items': ret.get_total_items(),
            'total_cost_reduction': ret.get_total_cost_reduction(),
        })

    # Get active jobs for filter
    jobs = Job.objects.filter(
        status__in=['IDLE', 'ONGOING']
    ).order_by('-created_at')[:50]

    # Permission flags
    can_create = check_can_create_production_return(request.user)
    can_approve = check_can_approve_production_return(request.user)

    context = {
        'returns': returns_with_details,
        'search_query': search_query,
        'status_filter': status_filter,
        'job_filter': job_filter,
        'jobs': jobs,
        'status_choices': ProductionReturn.STATUS_CHOICES,
        'can_create': can_create,
        'can_approve': can_approve,
    }

    return render(request, 'warehouse/production_return_list.html', context)


@login_required
def production_return_create(request):
    """
    Create Production Return baru.
    Access: admin_produksi, staff_produksi, superadmin
    """
    if not check_can_create_production_return(request.user):
        messages.error(
            request, 'Anda tidak memiliki akses untuk membuat Production Return.')
        return redirect('warehouse:production_return_list')

    # Get jobs yang ada JobRequisition completed (material sudah dikeluarkan)
    # Ambil jobs yang punya requisition dengan status 'completed'
    from .models_requisition import JobRequisition

    completed_requisitions = JobRequisition.objects.filter(
        status__in=['completed', 'processing']
    ).values_list('job_number', flat=True).distinct()

    jobs = Job.objects.filter(
        job_number__in=completed_requisitions
    ).order_by('-created_at')

    items = Item.objects.filter(
        is_active=True
    ).select_related('category').order_by('name')

    locations = WarehouseLocation.objects.filter(
        is_active=True
    ).order_by('code')

    if request.method == 'POST':
        try:
            with transaction.atomic():
                # Parse form data
                return_number = request.POST.get(
                    'return_number', '').strip().upper()
                job_number = request.POST.get('job_number', '').strip()
                return_date = request.POST.get('return_date')
                return_reason = request.POST.get('return_reason', '').strip()
                notes = request.POST.get('notes', '').strip()

                # Validation
                if not return_number or not job_number:
                    messages.error(
                        request, 'Return Number dan Job Number wajib diisi!')
                    return redirect('warehouse:production_return_create')

                # Check duplicate return number
                if ProductionReturn.objects.filter(return_number=return_number).exists():
                    messages.error(
                        request, f'Return Number "{return_number}" sudah digunakan!')
                    return redirect('warehouse:production_return_create')

                # Get job
                job = get_object_or_404(Job, job_number=job_number)

                # Verify job has completed/processing requisitions
                has_requisition = JobRequisition.objects.filter(
                    job_number=job,
                    status__in=['completed', 'processing']
                ).exists()

                if not has_requisition:
                    messages.error(
                        request,
                        f'Job {job_number} belum memiliki requisition yang diproses! '
                        f'Material harus dikeluarkan melalui requisition terlebih dahulu.'
                    )
                    prod_return.delete()
                    return redirect('warehouse:production_return_create')

                # Create Production Return
                prod_return = ProductionReturn.objects.create(
                    return_number=return_number,
                    job_number=job,
                    return_date=return_date,
                    return_reason=return_reason,
                    notes=notes,
                    created_by=request.user,
                    status='draft'
                )

                # Parse items from JSON
                items_data = request.POST.get('items_data', '[]')
                items_list = json.loads(items_data)

                if not items_list:
                    messages.error(
                        request, 'Minimal harus ada 1 item yang di-return!')
                    prod_return.delete()
                    return redirect('warehouse:production_return_create')

                # Create return items
                for item_data in items_list:
                    item = get_object_or_404(Item, sku=item_data['sku'])
                    location = get_object_or_404(
                        WarehouseLocation, code=item_data['location'])

                    # Get batch if specified
                    batch = None
                    if item_data.get('batch_id'):
                        try:
                            batch = StockBatch.objects.get(
                                id=item_data['batch_id'])
                        except StockBatch.DoesNotExist:
                            pass

                    # Get unit cost from JobRequisitionItem (FIFO - oldest first)
                    # Material ini sebelumnya dikeluarkan via JobRequisition
                    req_item = JobRequisitionItem.objects.filter(
                        requisition__job_number=job,
                        requisition__status__in=['completed', 'processing'],
                        item=item,
                        quantity_issued__gt=0  # Yang sudah dikeluarkan
                    ).order_by('requisition__processed_at', 'created_at').first()

                    if not req_item:
                        messages.error(
                            request,
                            f'Item {item.sku} tidak ditemukan dalam requisition untuk job ini! '
                            f'Material harus dikeluarkan via Job Requisition terlebih dahulu.'
                        )
                        prod_return.delete()
                        return redirect('warehouse:production_return_create')

                    # Use cost from requisition item (FIFO)
                    unit_cost = req_item.unit_cost

                    ProductionReturnItem.objects.create(
                        production_return=prod_return,
                        item=item,
                        original_gi_item=None,  # Deprecated, gunakan requisition tracking
                        batch=batch or req_item.batch,
                        location=location,
                        quantity_returned=Decimal(item_data['quantity']),
                        unit_cost=unit_cost,
                        condition=item_data.get('condition', 'good'),
                        notes=item_data.get('notes', '')
                    )

                messages.success(
                    request,
                    f'Production Return {return_number} berhasil dibuat! '
                    f'Status: Draft. Submit untuk approval.'
                )
                return redirect('warehouse:production_return_detail', return_number=return_number)

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('warehouse:production_return_create')

    # Generate suggested return number
    suggested_return_number = generate_production_return_number()

    context = {
        'jobs': jobs,
        'items': items,
        'locations': locations,
        'suggested_return_number': suggested_return_number,
    }

    return render(request, 'warehouse/production_return_form.html', context)


@login_required
def production_return_detail(request, return_number):
    """
    Detail Production Return dengan timeline workflow.
    Access: All authorized users
    """
    prod_return = get_object_or_404(
        ProductionReturn.objects.select_related(
            'job_number', 'created_by', 'approved_by', 'rejected_by', 'completed_by'
        ),
        return_number=return_number
    )

    # Get items
    items = prod_return.items.select_related(
        'item', 'location', 'batch', 'original_gi_item'
    ).all()

    # Permission checks
    can_submit = (
        check_can_create_production_return(request.user) and
        prod_return.can_be_submitted()
    )

    can_approve = (
        check_can_approve_production_return(request.user) and
        prod_return.can_be_approved()
    )

    can_complete = (
        check_can_approve_production_return(request.user) and
        prod_return.can_be_completed()
    )

    # Build timeline
    timeline = []

    # 1. Draft
    timeline.append({
        'status': 'draft',
        'label': 'Draft Created',
        'icon': 'fa-file-alt',
        'color': 'slate',
        'completed': True,
        'timestamp': prod_return.created_at,
        'user': prod_return.created_by,
    })

    # 2. Submitted / Pending Approval
    if prod_return.status in ['pending_approval', 'approved', 'completed', 'rejected']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submitted for Approval',
            'icon': 'fa-clock',
            'color': 'amber',
            'completed': True,
            'timestamp': prod_return.updated_at,
            'user': prod_return.created_by,
        })
    else:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submit for Approval',
            'icon': 'fa-clock',
            'color': 'slate',
            'completed': False,
        })

    # 3. Approved / Rejected
    if prod_return.status == 'approved' or prod_return.status == 'completed':
        timeline.append({
            'status': 'approved',
            'label': 'Approved',
            'icon': 'fa-check-circle',
            'color': 'emerald',
            'completed': True,
            'timestamp': prod_return.approved_at,
            'user': prod_return.approved_by,
        })
    elif prod_return.status == 'rejected':
        timeline.append({
            'status': 'rejected',
            'label': 'Rejected',
            'icon': 'fa-times-circle',
            'color': 'rose',
            'completed': True,
            'timestamp': prod_return.rejected_at,
            'user': prod_return.rejected_by,
        })
    else:
        timeline.append({
            'status': 'approved',
            'label': 'Waiting for Approval',
            'icon': 'fa-check-circle',
            'color': 'slate',
            'completed': False,
        })

    # 4. Completed
    if prod_return.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed & Stock Updated',
            'icon': 'fa-check-double',
            'color': 'indigo',
            'completed': True,
            'timestamp': prod_return.completed_at,
            'user': prod_return.completed_by,
        })
    elif prod_return.status not in ['rejected', 'cancelled']:
        timeline.append({
            'status': 'completed',
            'label': 'Complete Return',
            'icon': 'fa-check-double',
            'color': 'slate',
            'completed': False,
        })

    context = {
        'prod_return': prod_return,
        'items': items,
        'total_cost_reduction': prod_return.get_total_cost_reduction(),
        'timeline': timeline,
        'can_submit': can_submit,
        'can_approve': can_approve,
        'can_complete': can_complete,
    }

    return render(request, 'warehouse/production_return_detail.html', context)


@login_required
def production_return_submit(request, return_number):
    """
    Submit Production Return untuk approval.
    Access: Creator (admin/staff produksi)
    """
    if not check_can_create_production_return(request.user):
        messages.error(
            request, 'Anda tidak memiliki akses untuk submit return.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    prod_return = get_object_or_404(
        ProductionReturn, return_number=return_number)

    if not prod_return.can_be_submitted():
        messages.error(
            request, 'Return tidak dapat disubmit dalam status saat ini.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    try:
        prod_return.submit_for_approval()
        messages.success(
            request,
            f'Production Return {return_number} berhasil disubmit untuk approval!'
        )
    except Exception as e:
        messages.error(request, f'Error: {str(e)}')

    return redirect('warehouse:production_return_detail', return_number=return_number)


@login_required
def production_return_approve(request, return_number):
    """
    Approve Production Return.
    Access: warehouse_admin, superadmin
    """
    if not check_can_approve_production_return(request.user):
        messages.error(
            request, 'Anda tidak memiliki akses untuk approve return.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    prod_return = get_object_or_404(
        ProductionReturn, return_number=return_number)

    if request.method == 'POST':
        approval_notes = request.POST.get('notes', '').strip()

        try:
            prod_return.approve(request.user, approval_notes)
            messages.success(
                request,
                f'Production Return {return_number} berhasil di-approve! '
                f'Silakan complete untuk update stock.'
            )
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    return redirect('warehouse:production_return_detail', return_number=return_number)


@login_required
def production_return_reject(request, return_number):
    """
    Reject Production Return.
    Access: warehouse_admin, superadmin
    """
    if not check_can_approve_production_return(request.user):
        messages.error(
            request, 'Anda tidak memiliki akses untuk reject return.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    prod_return = get_object_or_404(
        ProductionReturn, return_number=return_number)

    if request.method == 'POST':
        rejection_reason = request.POST.get('reason', '').strip()

        if not rejection_reason:
            messages.error(request, 'Rejection reason wajib diisi!')
            return redirect('warehouse:production_return_detail', return_number=return_number)

        try:
            prod_return.reject(request.user, rejection_reason)
            messages.success(
                request,
                f'Production Return {return_number} berhasil di-reject.'
            )
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    return redirect('warehouse:production_return_detail', return_number=return_number)


@login_required
def production_return_complete(request, return_number):
    """
    Complete Production Return dan update stock (menambah stock, log transaction).
    Access: warehouse_admin, superadmin
    """
    if not check_can_approve_production_return(request.user):
        messages.error(
            request, 'Anda tidak memiliki akses untuk complete return.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    prod_return = get_object_or_404(
        ProductionReturn, return_number=return_number)

    if prod_return.status == 'completed':
        messages.warning(request, 'Production Return ini sudah di-complete!')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    try:
        with transaction.atomic():
            prod_return.complete_return(request.user)

            messages.success(
                request,
                f'Production Return {return_number} berhasil di-complete! '
                f'Stock telah ditambahkan dan job cost dikurangi sebesar Rp {prod_return.get_total_cost_reduction():,.0f}. '
                f'Transaksi tercatat di Stock Transaction Ledger.'
            )
    except Exception as e:
        messages.error(request, f'Error saat complete return: {str(e)}')

    return redirect('warehouse:production_return_detail', return_number=return_number)


@login_required
def production_return_cancel(request, return_number):
    """
    Cancel Production Return (hanya untuk draft/rejected).
    Access: Creator atau warehouse_admin
    """
    prod_return = get_object_or_404(
        ProductionReturn, return_number=return_number)

    # Check permission
    is_creator = prod_return.created_by == request.user
    is_admin = check_can_approve_production_return(request.user)

    if not (is_creator or is_admin):
        messages.error(
            request, 'Anda tidak memiliki akses untuk cancel return ini.')
        return redirect('warehouse:production_return_detail', return_number=return_number)

    if prod_return.status in ['approved', 'completed']:
        messages.error(
            request,
            'Production Return yang sudah approved/completed tidak dapat dibatalkan!'
        )
        return redirect('warehouse:production_return_detail', return_number=return_number)

    prod_return.status = 'cancelled'
    prod_return.save()

    messages.success(
        request, f'Production Return {return_number} berhasil dibatalkan!')
    return redirect('warehouse:production_return_list')


# ============================================================
# AJAX / API ENDPOINTS
# ============================================================

@login_required
def get_job_issued_materials(request, job_number):
    """
    AJAX endpoint untuk get materials yang sudah issued dari JobRequisition.
    Returns JSON dengan list materials dan cost info.
    """
    from django.http import JsonResponse
    from .models_requisition import JobRequisitionItem

    try:
        job = get_object_or_404(Job, job_number=job_number)

        # Get JobRequisition items untuk job ini yang sudah di-issue
        req_items = JobRequisitionItem.objects.filter(
            requisition__job_number=job,
            requisition__status__in=['completed', 'processing'],
            quantity_issued__gt=0  # Yang sudah dikeluarkan
        ).select_related('item', 'batch', 'location').values(
            'item__sku',
            'item__name',
            'item__uom_usage',
            'batch__batch_number',
            'batch_id',
            'location__code',
            'location_id'
        ).annotate(
            total_issued=Sum('quantity_issued'),
            avg_unit_cost=Sum(F('quantity_issued') *
                              F('unit_cost')) / Sum('quantity_issued')
        ).order_by('item__name')

        materials = []
        for req_item in req_items:
            materials.append({
                'sku': req_item['item__sku'],
                'name': req_item['item__name'],
                'uom': req_item['item__uom_usage'],
                'batch_id': req_item['batch_id'],
                'batch_number': req_item['batch__batch_number'] or 'No Batch',
                'location_id': req_item['location_id'],
                'location_code': req_item['location__code'],
                'total_issued': float(req_item['total_issued']),
                'unit_cost': float(req_item['avg_unit_cost']),
            })

        return JsonResponse({
            'success': True,
            'materials': materials
        })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=400)


# ============================================================
# JOB MATERIAL MOVEMENT REPORT
# ============================================================

@login_required
def job_material_movement_list(request):
    """
    List semua jobs untuk pilih job yang mau dilihat material movement-nya.
    Access: Semua user yang login
    """
    # Filters
    search_query = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    period_filter = request.GET.get('period', '')

    # Get all jobs
    jobs = Job.objects.all()

    if search_query:
        jobs = jobs.filter(
            Q(job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |
            Q(product_name_snapshot__icontains=search_query)
        )

    if status_filter:
        jobs = jobs.filter(status=status_filter)

    if period_filter:
        jobs = jobs.filter(period_type=period_filter)

    # Annotate dengan material summary
    jobs_with_summary = []
    for job in jobs:
        # Count requisitions
        req_count = JobRequisition.objects.filter(
            job_number=job,
            status='completed'
        ).count()

        # Count returns
        return_count = ProductionReturn.objects.filter(
            job_number=job,
            status='completed'
        ).count()

        # Total material cost issued
        total_issued = JobRequisitionItem.objects.filter(
            requisition__job_number=job,
            requisition__status='completed'
        ).aggregate(
            total=Sum(F('quantity_issued') * F('unit_cost'))
        )['total'] or Decimal('0.00')

        # Total material cost returned
        total_returned = ProductionReturnItem.objects.filter(
            production_return__job_number=job,
            production_return__status='completed'
        ).aggregate(
            total=Sum(F('quantity_returned') * F('unit_cost'))
        )['total'] or Decimal('0.00')

        net_material_cost = total_issued - total_returned

        jobs_with_summary.append({
            'job': job,
            'req_count': req_count,
            'return_count': return_count,
            'total_issued': total_issued,
            'total_returned': total_returned,
            'net_material_cost': net_material_cost,
        })

    context = {
        'jobs': jobs_with_summary,
        'search_query': search_query,
        'status_filter': status_filter,
        'period_filter': period_filter,
        'status_choices': Job.STATUS_CHOICES,
        'period_choices': Job.PERIOD_TYPE_CHOICES,
    }

    return render(request, 'warehouse/job_material_movement_list.html', context)


@login_required
def job_material_movement_detail(request, job_number):
    """
    Detail material movement untuk job tertentu (SUNPLUS style).
    Menampilkan semua OUT (requisition) dan RETURN (production return).
    Access: Semua user yang login
    """
    # Get job
    job = get_object_or_404(Job, job_number=job_number)

    # Get all requisitions (OUT)
    requisitions = JobRequisition.objects.filter(
        job_number=job,
        status='completed'
    ).prefetch_related('items__item', 'items__location').order_by('processed_at')

    # Get all returns (IN)
    returns = ProductionReturn.objects.filter(
        job_number=job,
        status='completed'
    ).prefetch_related('items__item', 'items__location').order_by('completed_at')

    # Build transaction timeline (OUT and RETURN)
    transactions = []

    # Add requisitions (OUT)
    for req in requisitions:
        for item_detail in req.items.all():
            transactions.append({
                'date': req.processed_at.date() if req.processed_at else None,
                'type': 'OUT',
                'reference_number': req.req_number,
                'item_sku': item_detail.item.sku,
                'item_name': item_detail.item.name,
                'uom': item_detail.item.uom_stock,
                'location': item_detail.location.code if item_detail.location else '-',
                'quantity': item_detail.quantity_issued,
                'unit_cost': item_detail.unit_cost,
                'total_cost': item_detail.total_cost,
                'notes': item_detail.notes,
            })

    # Add returns (RETURN/IN)
    for ret in returns:
        for item_detail in ret.items.all():
            transactions.append({
                'date': ret.completed_at.date() if ret.completed_at else None,
                'type': 'RETURN',
                'reference_number': ret.return_number,
                'item_sku': item_detail.item.sku,
                'item_name': item_detail.item.name,
                'uom': item_detail.item.uom_stock,
                'location': item_detail.location.code if item_detail.location else '-',
                'quantity': item_detail.quantity_returned,
                'unit_cost': item_detail.unit_cost,
                'total_cost': item_detail.total_cost,
                'notes': item_detail.notes,
                'condition': item_detail.get_condition_display() if hasattr(item_detail, 'condition') else '-',
            })

    # Sort by date
    transactions.sort(key=lambda x: x['date']
                      if x['date'] else timezone.now().date())

    # Calculate running balance per item
    item_balances = {}
    for trans in transactions:
        item_key = trans['item_sku']

        if item_key not in item_balances:
            item_balances[item_key] = {
                'quantity': Decimal('0.00'),
                'value': Decimal('0.00'),
            }

        if trans['type'] == 'OUT':
            # Material keluar (positif untuk job usage)
            item_balances[item_key]['quantity'] += trans['quantity']
            item_balances[item_key]['value'] += trans['total_cost']
        else:  # RETURN
            # Material return (mengurangi usage)
            item_balances[item_key]['quantity'] -= trans['quantity']
            item_balances[item_key]['value'] -= trans['total_cost']

        # Add running balance to transaction
        trans['running_qty'] = item_balances[item_key]['quantity']
        trans['running_value'] = item_balances[item_key]['value']

    # Calculate summary
    total_out = sum(t['total_cost']
                    for t in transactions if t['type'] == 'OUT')
    total_return = sum(t['total_cost']
                       for t in transactions if t['type'] == 'RETURN')
    net_material_cost = total_out - total_return

    # Calculate per-item summary
    item_summary = {}
    for trans in transactions:
        item_key = trans['item_sku']

        if item_key not in item_summary:
            item_summary[item_key] = {
                'item_sku': trans['item_sku'],
                'item_name': trans['item_name'],
                'uom': trans['uom'],
                'qty_out': Decimal('0.00'),
                'qty_return': Decimal('0.00'),
                'qty_net': Decimal('0.00'),
                'cost_out': Decimal('0.00'),
                'cost_return': Decimal('0.00'),
                'cost_net': Decimal('0.00'),
            }

        if trans['type'] == 'OUT':
            item_summary[item_key]['qty_out'] += trans['quantity']
            item_summary[item_key]['cost_out'] += trans['total_cost']
        else:  # RETURN
            item_summary[item_key]['qty_return'] += trans['quantity']
            item_summary[item_key]['cost_return'] += trans['total_cost']

    # Calculate net
    for item_key, summary in item_summary.items():
        summary['qty_net'] = summary['qty_out'] - summary['qty_return']
        summary['cost_net'] = summary['cost_out'] - summary['cost_return']

    context = {
        'job': job,
        'transactions': transactions,
        'item_summary': item_summary.values(),
        'total_out': total_out,
        'total_return': total_return,
        'net_material_cost': net_material_cost,
        'total_transactions': len(transactions),
    }

    return render(request, 'warehouse/job_material_movement_detail.html', context)


@login_required
def job_material_movement_print(request, job_number):
    """
    Print version of material movement report (PDF-ready).
    Access: Semua user yang login
    """
    # Get job
    job = get_object_or_404(Job, job_number=job_number)

    # Get all requisitions (OUT)
    requisitions = JobRequisition.objects.filter(
        job_number=job,
        status='completed'
    ).prefetch_related('items__item', 'items__location').order_by('processed_at')

    # Get all returns (IN)
    returns = ProductionReturn.objects.filter(
        job_number=job,
        status='completed'
    ).prefetch_related('items__item', 'items__location').order_by('completed_at')

    # Build transaction timeline
    transactions = []

    # Add requisitions (OUT)
    for req in requisitions:
        for item_detail in req.items.all():
            transactions.append({
                'date': req.processed_at.date() if req.processed_at else None,
                'type': 'OUT',
                'reference_number': req.req_number,
                'item_sku': item_detail.item.sku,
                'item_name': item_detail.item.name,
                'uom': item_detail.item.uom_stock,
                'location': item_detail.location.code if item_detail.location else '-',
                'quantity': item_detail.quantity_issued,
                'unit_cost': item_detail.unit_cost,
                'total_cost': item_detail.total_cost,
                'notes': item_detail.notes,
            })

    # Add returns (RETURN/IN)
    for ret in returns:
        for item_detail in ret.items.all():
            transactions.append({
                'date': ret.completed_at.date() if ret.completed_at else None,
                'type': 'RETURN',
                'reference_number': ret.return_number,
                'item_sku': item_detail.item.sku,
                'item_name': item_detail.item.name,
                'uom': item_detail.item.uom_stock,
                'location': item_detail.location.code if item_detail.location else '-',
                'quantity': item_detail.quantity_returned,
                'unit_cost': item_detail.unit_cost,
                'total_cost': item_detail.total_cost,
                'notes': item_detail.notes,
            })

    # Sort by date
    transactions.sort(key=lambda x: x['date']
                      if x['date'] else timezone.now().date())

    # Calculate running balance per item
    item_balances = {}
    for trans in transactions:
        item_key = trans['item_sku']

        if item_key not in item_balances:
            item_balances[item_key] = {
                'quantity': Decimal('0.00'),
                'value': Decimal('0.00'),
            }

        if trans['type'] == 'OUT':
            item_balances[item_key]['quantity'] += trans['quantity']
            item_balances[item_key]['value'] += trans['total_cost']
        else:  # RETURN
            item_balances[item_key]['quantity'] -= trans['quantity']
            item_balances[item_key]['value'] -= trans['total_cost']

        trans['running_qty'] = item_balances[item_key]['quantity']
        trans['running_value'] = item_balances[item_key]['value']

    # Calculate summary
    total_out = sum(t['total_cost']
                    for t in transactions if t['type'] == 'OUT')
    total_return = sum(t['total_cost']
                       for t in transactions if t['type'] == 'RETURN')
    net_material_cost = total_out - total_return

    # Per-item summary
    item_summary = {}
    for trans in transactions:
        item_key = trans['item_sku']

        if item_key not in item_summary:
            item_summary[item_key] = {
                'item_sku': trans['item_sku'],
                'item_name': trans['item_name'],
                'uom': trans['uom'],
                'qty_out': Decimal('0.00'),
                'qty_return': Decimal('0.00'),
                'qty_net': Decimal('0.00'),
                'cost_out': Decimal('0.00'),
                'cost_return': Decimal('0.00'),
                'cost_net': Decimal('0.00'),
            }

        if trans['type'] == 'OUT':
            item_summary[item_key]['qty_out'] += trans['quantity']
            item_summary[item_key]['cost_out'] += trans['total_cost']
        else:
            item_summary[item_key]['qty_return'] += trans['quantity']
            item_summary[item_key]['cost_return'] += trans['total_cost']

    for item_key, summary in item_summary.items():
        summary['qty_net'] = summary['qty_out'] - summary['qty_return']
        summary['cost_net'] = summary['cost_out'] - summary['cost_return']

    context = {
        'job': job,
        'transactions': transactions,
        'item_summary': item_summary.values(),
        'total_out': total_out,
        'total_return': total_return,
        'net_material_cost': net_material_cost,
        'printed_at': timezone.now(),
        'printed_by': request.user,
    }

    return render(request, 'warehouse/job_material_movement_print.html', context)


@login_required
def api_get_indirect_items(request):
    """Get indirect material items for autocomplete"""
    if not check_warehouse_admin(request.user):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    category_type = request.GET.get('category_type', '')

    items = Item.objects.filter(
        is_active=True,
        category__is_active=True
    )

    if category_type:
        items = items.filter(category__category_type=category_type)
    else:
        # Exclude direct materials
        items = items.exclude(category__category_type='direct_material')

    items = items.select_related('category').order_by('name')[:50]

    items_data = [{
        'sku': item.sku,
        'name': item.name,
        'category': item.category.name,
        'category_type': item.category.category_type,
        'uom_usage': item.uom_usage,
        'current_stock': float(item.get_current_stock()),
    } for item in items]

    return JsonResponse({'items': items_data})


# ============================================================
# STOCK ADJUSTMENT MANAGEMENT
# ============================================================

@login_required
def stock_adjustment_list(request):
    """
    List semua Stock Adjustments.
    Access: SUPERADMIN ONLY
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat mengakses Stock Adjustment!')
        return redirect('warehouse:dashboard')

    # Filters
    search_query = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    type_filter = request.GET.get('type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    adjustments = StockAdjustment.objects.select_related(
        'created_by', 'approved_by', 'rejected_by'
    ).all()

    if search_query:
        adjustments = adjustments.filter(
            Q(adjustment_number__icontains=search_query) |
            Q(reference_number__icontains=search_query) |
            Q(reason__icontains=search_query)
        )

    if status_filter:
        adjustments = adjustments.filter(status=status_filter)

    if type_filter:
        adjustments = adjustments.filter(adjustment_type=type_filter)

    if date_from:
        adjustments = adjustments.filter(adjustment_date__gte=date_from)

    if date_to:
        adjustments = adjustments.filter(adjustment_date__lte=date_to)

    # Add calculated fields
    adjustments_with_details = []
    for adj in adjustments:
        adjustments_with_details.append({
            'adjustment': adj,
            'total_items': adj.get_total_items(),
            'value_impact': adj.get_total_value_impact(),
            'items_increase': adj.get_items_increase_count(),
            'items_decrease': adj.get_items_decrease_count(),
        })

    context = {
        'adjustments': adjustments_with_details,
        'search_query': search_query,
        'status_filter': status_filter,
        'type_filter': type_filter,
        'date_from': date_from,
        'date_to': date_to,
        'status_choices': StockAdjustment.STATUS_CHOICES,
        'type_choices': StockAdjustment.ADJUSTMENT_TYPE_CHOICES,
    }

    return render(request, 'warehouse/stock_adjustment_list.html', context)


@login_required
def stock_adjustment_create(request):
    """
    Create Stock Adjustment baru.
    Access: SUPERADMIN ONLY
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat membuat Stock Adjustment!')
        return redirect('warehouse:stock_adjustment_list')

    items = Item.objects.filter(is_active=True).select_related(
        'category').order_by('name')
    locations = WarehouseLocation.objects.filter(
        is_active=True).order_by('code')
    batches = StockBatch.objects.filter(is_active=True).select_related(
        'item').order_by('-received_date')[:100]

    if request.method == 'POST':
        try:
            with transaction.atomic():
                # Parse form data
                adjustment_number = request.POST.get(
                    'adjustment_number', '').strip().upper()
                adjustment_date = request.POST.get('adjustment_date')
                adjustment_type = request.POST.get('adjustment_type')
                reference_number = request.POST.get(
                    'reference_number', '').strip()
                reason = request.POST.get('reason', '').strip()
                investigation_notes = request.POST.get(
                    'investigation_notes', '').strip()

                # Validation
                if not adjustment_number or not adjustment_date or not adjustment_type or not reason:
                    messages.error(
                        request, 'Adjustment Number, Date, Type, dan Reason wajib diisi!')
                    return redirect('warehouse:stock_adjustment_create')

                if len(reason) < 5:
                    messages.error(
                        request, 'Reason harus minimal 5 karakter (berikan detail lengkap)!')
                    return redirect('warehouse:stock_adjustment_create')

                # Check duplicate
                if StockAdjustment.objects.filter(adjustment_number=adjustment_number).exists():
                    messages.error(
                        request, f'Adjustment Number "{adjustment_number}" sudah digunakan!')
                    return redirect('warehouse:stock_adjustment_create')

                # Create adjustment
                adjustment = StockAdjustment.objects.create(
                    adjustment_number=adjustment_number,
                    adjustment_date=adjustment_date,
                    adjustment_type=adjustment_type,
                    reference_number=reference_number,
                    reason=reason,
                    investigation_notes=investigation_notes,
                    created_by=request.user,
                    status='draft'
                )

                # Parse items from JSON
                items_data = request.POST.get('items_data', '[]')
                items_list = json.loads(items_data)

                if not items_list:
                    messages.error(
                        request, 'Minimal harus ada 1 item dalam adjustment!')
                    adjustment.delete()
                    return redirect('warehouse:stock_adjustment_create')

                # Create adjustment items
                for item_data in items_list:
                    item = get_object_or_404(Item, sku=item_data['sku'])
                    location = get_object_or_404(
                        WarehouseLocation, code=item_data['location'])

                    # Get batch if specified (optional)
                    batch = None
                    if item_data.get('batch_id') and item_data['batch_id']:
                        try:
                            batch = StockBatch.objects.get(
                                id=int(item_data['batch_id']))
                        except (StockBatch.DoesNotExist, ValueError):
                            pass  # Batch is optional, continue without it

                    # Validate unit cost (must be > 0)
                    unit_cost = Decimal(item_data['unit_cost'])
                    if unit_cost <= 0:
                        messages.error(
                            request, f'Unit cost untuk {item.sku} harus lebih dari 0!')
                        adjustment.delete()
                        return redirect('warehouse:stock_adjustment_create')

                    StockAdjustmentItem.objects.create(
                        adjustment=adjustment,
                        item=item,
                        location=location,
                        batch=batch,  # Can be None
                        quantity_system=Decimal(item_data['quantity_system']),
                        quantity_physical=Decimal(
                            item_data['quantity_physical']),
                        unit_cost=unit_cost,
                        notes=item_data.get('notes', '')
                    )

                messages.success(
                    request,
                    f'Stock Adjustment {adjustment_number} berhasil dibuat! '
                    f'Status: Draft. Submit untuk approval.'
                )
                return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            import traceback
            print(traceback.format_exc())  # Debug
            return redirect('warehouse:stock_adjustment_create')

    # Generate suggested adjustment number
    suggested_number = generate_adjustment_number()

    # Prepare data for JavaScript (no batches for now - optional field)
    context = {
        'items': items,
        'locations': locations,
        'suggested_number': suggested_number,
        'type_choices': StockAdjustment.ADJUSTMENT_TYPE_CHOICES,
    }

    return render(request, 'warehouse/stock_adjustment_form.html', context)


@login_required
def stock_adjustment_detail(request, adjustment_number):
    """
    Detail Stock Adjustment dengan timeline workflow.
    Access: SUPERADMIN ONLY
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat mengakses Stock Adjustment!')
        return redirect('warehouse:dashboard')

    adjustment = get_object_or_404(
        StockAdjustment.objects.select_related(
            'created_by', 'approved_by', 'rejected_by'
        ),
        adjustment_number=adjustment_number
    )

    # Get items
    items = adjustment.items.select_related(
        'item', 'location', 'batch'
    ).all()

    # Permission checks
    can_submit = adjustment.can_be_submitted()
    can_approve = adjustment.can_be_approved()
    can_edit = adjustment.status in ['draft', 'rejected']

    # Build timeline
    timeline = []

    # 1. Draft
    timeline.append({
        'status': 'draft',
        'label': 'Draft Created',
        'icon': 'fa-file-alt',
        'color': 'slate',
        'completed': True,
        'timestamp': adjustment.created_at,
        'user': adjustment.created_by,
    })

    # 2. Submitted / Pending
    if adjustment.status in ['pending_approval', 'approved', 'rejected']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submitted for Approval',
            'icon': 'fa-clock',
            'color': 'amber',
            'completed': True,
            'timestamp': adjustment.updated_at,
            'user': adjustment.created_by,
        })
    else:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Submit for Approval',
            'icon': 'fa-clock',
            'color': 'slate',
            'completed': False,
        })

    # 3. Approved / Rejected
    if adjustment.status == 'approved':
        timeline.append({
            'status': 'approved',
            'label': 'Approved & Stock Updated',
            'icon': 'fa-check-circle',
            'color': 'emerald',
            'completed': True,
            'timestamp': adjustment.approved_at,
            'user': adjustment.approved_by,
        })
    elif adjustment.status == 'rejected':
        timeline.append({
            'status': 'rejected',
            'label': 'Rejected',
            'icon': 'fa-times-circle',
            'color': 'rose',
            'completed': True,
            'timestamp': adjustment.rejected_at,
            'user': adjustment.rejected_by,
        })
    else:
        timeline.append({
            'status': 'approved',
            'label': 'Waiting for Approval',
            'icon': 'fa-check-circle',
            'color': 'slate',
            'completed': False,
        })

    context = {
        'adjustment': adjustment,
        'items': items,
        'value_impact': adjustment.get_total_value_impact(),
        'items_increase': adjustment.get_items_increase_count(),
        'items_decrease': adjustment.get_items_decrease_count(),
        'timeline': timeline,
        'can_submit': can_submit,
        'can_approve': can_approve,
        'can_edit': can_edit,
    }

    return render(request, 'warehouse/stock_adjustment_detail.html', context)


@login_required
def stock_adjustment_submit(request, adjustment_number):
    """
    Submit Stock Adjustment untuk approval.
    Access: SUPERADMIN (creator)
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat submit adjustment!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    adjustment = get_object_or_404(
        StockAdjustment, adjustment_number=adjustment_number)

    if not adjustment.can_be_submitted():
        messages.error(
            request, 'Adjustment tidak dapat disubmit dalam status saat ini!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    try:
        adjustment.submit_for_approval()
        messages.success(
            request,
            f'Stock Adjustment {adjustment_number} berhasil disubmit untuk approval! '
            f'Diperlukan approval dari SUPERADMIN lain (4-eyes principle).'
        )
    except Exception as e:
        messages.error(request, f'Error: {str(e)}')

    return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)


@login_required
def stock_adjustment_approve(request, adjustment_number):
    """
    Approve Stock Adjustment.
    Access: SUPERADMIN (berbeda dari creator - 4-eyes principle)
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat approve adjustment!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    adjustment = get_object_or_404(
        StockAdjustment, adjustment_number=adjustment_number)

    # Validate approval
    is_valid, error_msg = validate_adjustment_approval(
        adjustment, request.user)
    if not is_valid:
        messages.error(request, error_msg)
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    try:
        adjustment.approve(request.user)

        messages.success(
            request,
            f'Stock Adjustment {adjustment_number} berhasil di-approve! '
            f'Stock telah di-update dan transaksi telah di-log ke ledger. '
            f'Total value impact: Rp {adjustment.get_total_value_impact():,.0f}'
        )
    except Exception as e:
        messages.error(request, f'Error saat approve adjustment: {str(e)}')

    return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)


@login_required
def stock_adjustment_reject(request, adjustment_number):
    """
    Reject Stock Adjustment.
    Access: SUPERADMIN
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat reject adjustment!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    adjustment = get_object_or_404(
        StockAdjustment, adjustment_number=adjustment_number)

    if request.method == 'POST':
        rejection_reason = request.POST.get('reason', '').strip()

        if not rejection_reason:
            messages.error(request, 'Rejection reason wajib diisi!')
            return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

        try:
            adjustment.reject(request.user, rejection_reason)
            messages.success(
                request,
                f'Stock Adjustment {adjustment_number} berhasil di-reject.'
            )
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)


@login_required
def stock_adjustment_cancel(request, adjustment_number):
    """
    Cancel Stock Adjustment (hanya untuk draft/rejected).
    Access: SUPERADMIN (creator)
    """
    if not check_superadmin(request.user):
        messages.error(
            request, 'Hanya SUPERADMIN yang dapat cancel adjustment!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    adjustment = get_object_or_404(
        StockAdjustment, adjustment_number=adjustment_number)

    if adjustment.status not in ['draft', 'rejected']:
        messages.error(
            request, 'Hanya adjustment dengan status Draft atau Rejected yang dapat di-cancel!')
        return redirect('warehouse:stock_adjustment_detail', adjustment_number=adjustment_number)

    adjustment.status = 'cancelled'
    adjustment.save()

    messages.success(
        request, f'Stock Adjustment {adjustment_number} berhasil di-cancel!')
    return redirect('warehouse:stock_adjustment_list')


@login_required
def get_current_stock_ajax(request):
    """
    AJAX endpoint untuk get current stock info.
    Returns JSON dengan quantity & cost info.
    """
    if not check_superadmin(request.user):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    try:
        item_sku = request.GET.get('item_sku', '').strip()
        location_code = request.GET.get('location', '').strip()
        batch_id = request.GET.get('batch_id', '').strip()

        # Debug log
        print(
            f"DEBUG - Received: item_sku={item_sku}, location={location_code}, batch_id={batch_id}")

        if not item_sku or not location_code:
            return JsonResponse({
                'success': False,
                'error': 'Item SKU and Location are required'
            }, status=400)

        # Get Item
        try:
            item = Item.objects.get(sku=item_sku)
            print(f"DEBUG - Found item: {item.sku} - {item.name}")  # Debug log
        except Item.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': f'Item with SKU "{item_sku}" not found'
            }, status=404)

        # Get Location
        try:
            location = WarehouseLocation.objects.get(code=location_code)
            # Debug log
            print(f"DEBUG - Found location: {location.code} - {location.name}")
        except WarehouseLocation.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': f'Location "{location_code}" not found'
            }, status=404)

        # Get Batch (optional)
        batch = None
        if batch_id and batch_id not in ['null', 'undefined', '']:
            try:
                batch = StockBatch.objects.get(id=int(batch_id))
                # Debug log
                print(f"DEBUG - Found batch: {batch.batch_number}")
            except (StockBatch.DoesNotExist, ValueError) as e:
                print(f"DEBUG - Batch error: {e}")  # Debug log
                pass  # Batch is optional

        # Get stock record
        # Debug log
        print(
            f"DEBUG - Querying stock: item={item.sku}, location={location.code}, batch={batch}")

        stock = Stock.objects.filter(
            item=item,
            location=location,
            batch=batch,
            is_active=True  # Tambahkan filter is_active
        ).first()

        print(f"DEBUG - Stock found: {stock}")  # Debug log

        if stock:
            response_data = {
                'success': True,
                'stock': {
                    'exists': True,
                    'quantity_on_hand': float(stock.quantity_on_hand),
                    'unit_cost': float(stock.unit_cost),
                    'total_value': float(stock.total_value),
                    'quantity_allocated': float(stock.quantity_allocated),
                    'item_name': item.name,
                    'item_uom': item.uom_stock,
                }
            }
            print(f"DEBUG - Response: {response_data}")  # Debug log
            return JsonResponse(response_data)
        else:
            # No stock record found - return zero values
            response_data = {
                'success': True,
                'stock': {
                    'exists': False,
                    'quantity_on_hand': 0.00,
                    'unit_cost': 0.00,
                    'total_value': 0.00,
                    'quantity_allocated': 0.00,
                    'item_name': item.name,
                    'item_uom': item.uom_stock,
                }
            }
            # Debug log
            print(f"DEBUG - No stock found, returning: {response_data}")
            return JsonResponse(response_data)

    except Exception as e:
        import traceback
        error_detail = traceback.format_exc()
        print(f"DEBUG - Exception: {error_detail}")  # Debug log
        return JsonResponse({
            'success': False,
            'error': str(e),
            'detail': error_detail  # Untuk debugging
        }, status=500)


# ============================================================
# WAREHOUSE REPORTS DASHBOARD
# ============================================================

@login_required
def warehouse_reports_dashboard(request):
    """
    Central dashboard untuk semua warehouse reports.
    Access: Semua user yang login
    """
    from django.utils import timezone

    # Get some statistics for dashboard cards
    today = timezone.now().date()
    first_day_month = today.replace(day=1)

    # Stock statistics
    total_items = Item.objects.filter(is_active=True).count()

    low_stock_items = Item.objects.filter(
        is_active=True
    ).annotate(
        current_stock=Sum('stock_records__quantity_on_hand')
    ).filter(
        current_stock__lt=F('minimum_stock')
    ).count()

    # Transaction statistics this month
    transactions_this_month = StockTransaction.objects.filter(
        transaction_date__gte=first_day_month
    ).count()

    # Job material movements this month
    job_reqs_this_month = JobRequisition.objects.filter(
        processed_at__gte=first_day_month,
        status='completed'
    ).count()

    context = {
        'total_items': total_items,
        'low_stock_items': low_stock_items,
        'transactions_this_month': transactions_this_month,
        'job_reqs_this_month': job_reqs_this_month,
    }

    return render(request, 'warehouse/reports_dashboard.html', context)


# ============================================================
# STOCK CARD REPORT (FIFO TRACKING)
# ============================================================

@login_required
def stock_card_report(request):
    """
    Stock Card Report dengan FIFO Tracking (Format SUNPLUS).
    Filter hierarchy: Specific Item > Category > Category Type > All Items
    Filter date range: custom, weekly, monthly, yearly.

    Access: Semua user yang login
    """

    # Get filter parameters
    item_filter = request.GET.get('item', '')  # Single item SKU
    category_filter = request.GET.get('category', '')  # Single category code
    category_type_filter = request.GET.get(
        'category_type', '')  # Category type
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    date_preset = request.GET.get('date_preset', '')  # 'week', 'month', 'year'

    # Initialize variables
    transactions = []
    selected_items = []
    date_range_display = ''
    active_filters = []

    # ============================================================
    # HANDLE DATE PRESET
    # ============================================================
    today = timezone.now().date()
    if date_preset == 'week':
        date_from = (today - timedelta(days=7)).strftime('%Y-%m-%d')
        date_to = today.strftime('%Y-%m-%d')
        date_range_display = 'Last 7 Days'
    elif date_preset == 'month':
        first_day = today.replace(day=1)
        date_from = first_day.strftime('%Y-%m-%d')
        date_to = today.strftime('%Y-%m-%d')
        date_range_display = f'{calendar.month_name[today.month]} {today.year}'
    elif date_preset == 'year':
        first_day = today.replace(month=1, day=1)
        date_from = first_day.strftime('%Y-%m-%d')
        date_to = today.strftime('%Y-%m-%d')
        date_range_display = f'Year {today.year}'
    elif date_from and date_to:
        try:
            date_from_obj = timezone.datetime.strptime(
                date_from, '%Y-%m-%d').date()
            date_to_obj = timezone.datetime.strptime(
                date_to, '%Y-%m-%d').date()
            date_range_display = f'{date_from_obj.strftime("%d %b %Y")} to {date_to_obj.strftime("%d %b %Y")}'
        except ValueError:
            pass

    # ============================================================
    # FILTER HIERARCHY (Priority Order)
    # 1. Specific Item (highest priority)
    # 2. Category (medium priority)
    # 3. Category Type (lowest priority)
    # ============================================================
    items_query = Item.objects.filter(is_active=True)

    if item_filter:
        # PRIORITY 1: Single specific item
        items_query = items_query.filter(sku=item_filter)
        selected_item = Item.objects.filter(sku=item_filter).first()
        if selected_item:
            active_filters.append(
                f'Item: {selected_item.sku} - {selected_item.name}')

    elif category_filter:
        # PRIORITY 2: Filter by specific category
        items_query = items_query.filter(category__code=category_filter)
        selected_category = ItemCategory.objects.filter(
            code=category_filter).first()
        if selected_category:
            active_filters.append(f'Category: {selected_category.name}')

    elif category_type_filter:
        # PRIORITY 3: Filter by category type (broadest)
        items_query = items_query.filter(
            category__category_type=category_type_filter)
        category_type_display = dict(ItemCategory.CATEGORY_TYPE_CHOICES).get(
            category_type_filter, ''
        )
        if category_type_display:
            active_filters.append(f'Type: {category_type_display}')

    # Get selected items
    selected_items = list(items_query.order_by('sku'))

    # ============================================================
    # BUILD TRANSACTIONS LIST
    # ============================================================
    if selected_items and date_from and date_to:
        transactions_data = []

        for item in selected_items:
            # Get all transactions for this item in date range
            item_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__gte=date_from,
                transaction_date__lte=date_to
            ).select_related('location', 'item', 'item__category').order_by(
                'transaction_date', 'created_at'
            )

            # ============================================================
            # GET OPENING BALANCE (stock before date_from)
            # ============================================================
            opening_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__lt=date_from
            ).aggregate(
                total_in=Sum(
                    Case(
                        When(quantity__gt=0, then='quantity'),
                        default=Value(0),
                        output_field=DecimalField()
                    )
                ),
                total_out=Sum(
                    Case(
                        When(quantity__lt=0, then='quantity'),
                        default=Value(0),
                        output_field=DecimalField()
                    )
                ),
                total_value=Sum('total_value')
            )

            opening_qty = (opening_transactions['total_in'] or Decimal('0.00')) + \
                (opening_transactions['total_out'] or Decimal('0.00'))
            opening_value = opening_transactions['total_value'] or Decimal(
                '0.00')

            # Add opening balance row (if not zero)
            if opening_qty != 0 or opening_value != 0:
                transactions_data.append({
                    'date': date_from,
                    'type': 'OPENING',
                    'reference': 'OPENING BALANCE',
                    'item': item,
                    'description': f'{item.sku} - {item.name}',
                    'qty_in': opening_qty if opening_qty > 0 else Decimal('0.00'),
                    'qty_out': abs(opening_qty) if opening_qty < 0 else Decimal('0.00'),
                    'uom': item.uom_stock,
                    'debit': opening_value if opening_value > 0 else Decimal('0.00'),
                    'kredit': abs(opening_value) if opening_value < 0 else Decimal('0.00'),
                    'running_balance': opening_value,
                    'location': '-',
                    'notes': 'Opening Balance',
                })

            # Running balance tracker
            running_balance = opening_value

            # ============================================================
            # PROCESS EACH TRANSACTION
            # ============================================================
            for trans in item_transactions:
                # Determine transaction direction
                is_incoming = trans.quantity > 0

                # Calculate debit/kredit
                if is_incoming:
                    debit = trans.total_value
                    kredit = Decimal('0.00')
                    running_balance += trans.total_value
                else:
                    debit = Decimal('0.00')
                    kredit = abs(trans.total_value)
                    running_balance -= abs(trans.total_value)

                transactions_data.append({
                    'date': trans.transaction_date,
                    'type': trans.get_transaction_type_display(),
                    'reference': trans.reference_number,
                    'item': item,
                    'description': f'{item.sku} - {item.name}',
                    'qty_in': trans.quantity if is_incoming else Decimal('0.00'),
                    'qty_out': abs(trans.quantity) if not is_incoming else Decimal('0.00'),
                    'uom': trans.uom,
                    'debit': debit,
                    'kredit': kredit,
                    'running_balance': running_balance,
                    'location': trans.location.code if trans.location else '-',
                    'notes': trans.notes or '-',
                })

        transactions = transactions_data

    # ============================================================
    # CALCULATE SUMMARY
    # ============================================================
    total_debit = sum(t['debit'] for t in transactions)
    total_kredit = sum(t['kredit'] for t in transactions)
    final_balance = total_debit - total_kredit

    # ============================================================
    # PREPARE CONTEXT FOR TEMPLATE
    # ============================================================

    # Get all categories for filter dropdown
    categories = ItemCategory.objects.filter(
        is_active=True
    ).prefetch_related('items').order_by('name')

    # Get all items for dropdown (limit for performance)
    all_items = Item.objects.filter(
        is_active=True
    ).select_related('category').order_by('sku')[:500]

    # Get category types for dropdown
    category_types = ItemCategory.CATEGORY_TYPE_CHOICES

    context = {
        'transactions': transactions,
        'selected_items': selected_items,
        'categories': categories,
        'all_items': all_items,
        'category_types': category_types,
        'item_filter': item_filter,
        'category_filter': category_filter,
        'category_type_filter': category_type_filter,
        'date_from': date_from,
        'date_to': date_to,
        'date_preset': date_preset,
        'date_range_display': date_range_display,
        'active_filters': active_filters,
        'total_debit': total_debit,
        'total_kredit': total_kredit,
        'final_balance': final_balance,
        'total_transactions': len(transactions),
    }

    return render(request, 'warehouse/stock_card_report.html', context)


@login_required
def stock_card_export_pdf(request):
    """
    Export Stock Card Report to PDF (SUNPLUS Format).
    Uses same filter logic as main view.
    """
    from django.http import HttpResponse
    from .utils.sunplus_reports import SunplusReportGenerator
    import tempfile
    import os

    # Get same parameters as main report
    item_filter = request.GET.get('item', '')
    category_filter = request.GET.get('category', '')
    category_type_filter = request.GET.get('category_type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    # Build transactions (same logic as main view)
    transactions_data = []
    items_query = Item.objects.filter(is_active=True)

    # Apply filter hierarchy
    if item_filter:
        items_query = items_query.filter(sku=item_filter)
    elif category_filter:
        items_query = items_query.filter(category__code=category_filter)
    elif category_type_filter:
        items_query = items_query.filter(
            category__category_type=category_type_filter)

    selected_items = list(items_query.order_by('sku'))

    if selected_items and date_from and date_to:
        for item in selected_items:
            item_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__gte=date_from,
                transaction_date__lte=date_to
            ).select_related('location', 'item', 'item__category').order_by(
                'transaction_date', 'created_at'
            )

            # Get opening balance
            opening_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__lt=date_from
            ).aggregate(
                total_value=Sum('total_value')
            )

            opening_value = opening_transactions['total_value'] or Decimal(
                '0.00')
            running_balance = opening_value

            # Add opening balance
            if opening_value != 0:
                transactions_data.append({
                    'date': date_from,
                    'reference': 'OPENING BALANCE',
                    'description': f'{item.sku} - {item.name}',
                    'qty_in': '',
                    'qty_out': '',
                    'uom': item.uom_stock,
                    'debit': float(opening_value) if opening_value > 0 else 0,
                    'kredit': float(abs(opening_value)) if opening_value < 0 else 0,
                    'running_balance': float(opening_value),
                })

            # Process transactions
            for trans in item_transactions:
                is_incoming = trans.quantity > 0

                if is_incoming:
                    debit = float(trans.total_value)
                    kredit = 0
                    running_balance += trans.total_value
                else:
                    debit = 0
                    kredit = float(abs(trans.total_value))
                    running_balance -= abs(trans.total_value)

                transactions_data.append({
                    'date': trans.transaction_date.strftime('%d/%m/%Y'),
                    'reference': trans.reference_number,
                    'description': f'{item.sku} - {item.name}',
                    'qty_in': float(trans.quantity) if is_incoming else 0,
                    'qty_out': float(abs(trans.quantity)) if not is_incoming else 0,
                    'uom': trans.uom,
                    'debit': debit,
                    'kredit': kredit,
                    'running_balance': float(running_balance),
                })

    # Calculate totals
    total_debit = sum(t['debit'] for t in transactions_data)
    total_kredit = sum(t['kredit'] for t in transactions_data)

    # Determine filter description
    filter_desc = 'All Items'
    if item_filter:
        item_obj = Item.objects.filter(sku=item_filter).first()
        if item_obj:
            filter_desc = f'{item_obj.sku} - {item_obj.name}'
    elif category_filter:
        cat_obj = ItemCategory.objects.filter(code=category_filter).first()
        if cat_obj:
            filter_desc = f'Category: {cat_obj.name}'
    elif category_type_filter:
        type_display = dict(ItemCategory.CATEGORY_TYPE_CHOICES).get(
            category_type_filter, '')
        filter_desc = f'Type: {type_display}'

    # Prepare data for PDF
    pdf_data = {
        'date_from': date_from,
        'date_to': date_to,
        'item_filter': filter_desc,
        'category_filter': '',
        'transactions': transactions_data,
        'total_debit': total_debit,
        'total_kredit': total_kredit,
        'final_balance': total_debit - total_kredit,
    }

    # Generate PDF
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')

    try:
        generator = SunplusReportGenerator(
            title='STOCK CARD REPORT - FIFO TRACKING',
            organization_name='ManuTrack Manufacturing System'
        )

        generator.generate_stock_card_pdf(temp_file.name, pdf_data)

        # Read and return PDF
        with open(temp_file.name, 'rb') as f:
            pdf_content = f.read()

        response = HttpResponse(pdf_content, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="stock_card_report_{date_from}_{date_to}.pdf"'

        return response

    except Exception as e:
        messages.error(request, f'Error generating PDF: {str(e)}')
        import traceback
        print(traceback.format_exc())
        return redirect('warehouse:stock_card_report')

    finally:
        # Clean up temp file
        try:
            os.unlink(temp_file.name)
        except:
            pass


@login_required
def stock_card_export_excel(request):
    """
    Export Stock Card Report to Excel.
    Uses same filter logic as main view.
    """
    from django.http import HttpResponse
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    # Get parameters
    item_filter = request.GET.get('item', '')
    category_filter = request.GET.get('category', '')
    category_type_filter = request.GET.get('category_type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    # Build transactions (same logic)
    transactions_data = []
    items_query = Item.objects.filter(is_active=True)

    # Apply filter hierarchy
    if item_filter:
        items_query = items_query.filter(sku=item_filter)
    elif category_filter:
        items_query = items_query.filter(category__code=category_filter)
    elif category_type_filter:
        items_query = items_query.filter(
            category__category_type=category_type_filter)

    selected_items = list(items_query.order_by('sku'))

    if selected_items and date_from and date_to:
        for item in selected_items:
            item_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__gte=date_from,
                transaction_date__lte=date_to
            ).select_related('location', 'item', 'item__category').order_by(
                'transaction_date', 'created_at'
            )

            opening_transactions = StockTransaction.objects.filter(
                item=item,
                transaction_date__lt=date_from
            ).aggregate(total_value=Sum('total_value'))

            opening_value = opening_transactions['total_value'] or Decimal(
                '0.00')
            running_balance = opening_value

            if opening_value != 0:
                transactions_data.append([
                    date_from,
                    'OPENING BALANCE',
                    f'{item.sku} - {item.name}',
                    '',
                    '',
                    item.uom_stock,
                    float(opening_value) if opening_value > 0 else 0,
                    float(abs(opening_value)) if opening_value < 0 else 0,
                    float(opening_value),
                ])

            for trans in item_transactions:
                is_incoming = trans.quantity > 0

                if is_incoming:
                    debit = float(trans.total_value)
                    kredit = 0
                    running_balance += trans.total_value
                else:
                    debit = 0
                    kredit = float(abs(trans.total_value))
                    running_balance -= abs(trans.total_value)

                transactions_data.append([
                    trans.transaction_date.strftime('%d/%m/%Y'),
                    trans.reference_number,
                    f'{item.sku} - {item.name}',
                    float(trans.quantity) if is_incoming else 0,
                    float(abs(trans.quantity)) if not is_incoming else 0,
                    trans.uom,
                    debit,
                    kredit,
                    float(running_balance),
                ])

    # Determine filter description
    filter_desc = 'All Items'
    if item_filter:
        item_obj = Item.objects.filter(sku=item_filter).first()
        if item_obj:
            filter_desc = f'{item_obj.sku} - {item_obj.name}'
    elif category_filter:
        cat_obj = ItemCategory.objects.filter(code=category_filter).first()
        if cat_obj:
            filter_desc = f'Category: {cat_obj.name}'
    elif category_type_filter:
        type_display = dict(ItemCategory.CATEGORY_TYPE_CHOICES).get(
            category_type_filter, '')
        filter_desc = f'Type: {type_display}'

    # Create Excel file
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Stock Card Report'

    # Header
    ws['A1'] = 'STOCK CARD REPORT - FIFO TRACKING'
    ws['A1'].font = Font(bold=True, size=14)
    ws.merge_cells('A1:I1')

    ws['A2'] = f'Period: {date_from} to {date_to}'
    ws['A2'].font = Font(bold=True)

    ws['A3'] = f'Filter: {filter_desc}'
    ws['A3'].font = Font(bold=True)

    # Column headers
    headers = ['Date', 'Reference', 'Description', 'Qty In',
               'Qty Out', 'UOM', 'Debit (IDR)', 'Kredit (IDR)', 'Balance (IDR)']
    ws.append([])
    ws.append(headers)

    header_fill = PatternFill(start_color="E8E8E8",
                              end_color="E8E8E8", fill_type="solid")
    header_font = Font(bold=True)
    header_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=5, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = header_border

    # Data rows
    for row_data in transactions_data:
        ws.append(row_data)

    # Total row
    total_debit = sum(row[6] for row in transactions_data if len(row) > 6)
    total_kredit = sum(row[7] for row in transactions_data if len(row) > 7)
    final_balance = total_debit - total_kredit

    ws.append(['', '', 'TOTAL:', '', '', '',
              total_debit, total_kredit, final_balance])

    # Format total row
    last_row = ws.max_row
    for col in range(1, 10):
        cell = ws.cell(row=last_row, column=col)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="E0E0E0",
                                end_color="E0E0E0", fill_type="solid")
        cell.border = header_border

    # Auto-adjust column widths
    for column in ws.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)
        for cell in column:
            try:
                if cell.value and len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width

    # Save to response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="stock_card_report_{date_from}_{date_to}.xlsx"'

    wb.save(response)
    return response


# ============================================================
# LOW STOCK ALERT REPORT
# ============================================================

@login_required
def low_stock_alert_report(request):
    """
    Low Stock Alert Report - Items di bawah minimum stock.
    Access: Semua user yang login
    """
    from django.db.models import Sum

    # Get filter parameters
    category_filter = request.GET.get('category', '')

    # Get items with low stock
    items_query = Item.objects.filter(is_active=True).annotate(
        current_stock=Sum('stock_records__quantity_on_hand',
                          filter=Q(stock_records__is_active=True))
    )

    if category_filter:
        items_query = items_query.filter(category__code=category_filter)

    # Filter low stock items
    low_stock_items = []
    for item in items_query:
        current_stock = item.current_stock or Decimal('0.00')

        if current_stock < item.minimum_stock or current_stock < item.reorder_point:
            # Get stock details by location
            stock_locations = Stock.objects.filter(
                item=item,
                is_active=True
            ).select_related('location')

            stock_by_location = []
            for stock in stock_locations:
                stock_by_location.append({
                    'location': stock.location.code,
                    'quantity': stock.quantity_on_hand,
                    'allocated': stock.quantity_allocated,
                    'available': stock.get_available_quantity(),
                })

            # Determine status
            if current_stock == 0:
                status = 'OUT_OF_STOCK'
                status_label = 'Out of Stock'
                status_class = 'rose'
            elif current_stock < item.minimum_stock:
                status = 'CRITICAL'
                status_label = 'Critical'
                status_class = 'red'
            elif current_stock < item.reorder_point:
                status = 'LOW'
                status_label = 'Low Stock'
                status_class = 'amber'
            else:
                status = 'NORMAL'
                status_label = 'Normal'
                status_class = 'green'

            shortage = item.reorder_point - \
                current_stock if current_stock < item.reorder_point else Decimal(
                    '0.00')

            low_stock_items.append({
                'item': item,
                'current_stock': current_stock,
                'minimum_stock': item.minimum_stock,
                'reorder_point': item.reorder_point,
                'shortage': shortage,
                'status': status,
                'status_label': status_label,
                'status_class': status_class,
                'stock_by_location': stock_by_location,
            })

    # Sort by severity (OUT_OF_STOCK > CRITICAL > LOW)
    low_stock_items.sort(key=lambda x: (
        0 if x['status'] == 'OUT_OF_STOCK' else 1 if x['status'] == 'CRITICAL' else 2
    ))

    # Get categories for filter
    categories = ItemCategory.objects.filter(is_active=True).order_by('name')

    context = {
        'low_stock_items': low_stock_items,
        'categories': categories,
        'category_filter': category_filter,
        'total_items': len(low_stock_items),
        'out_of_stock_count': sum(1 for item in low_stock_items if item['status'] == 'OUT_OF_STOCK'),
        'critical_count': sum(1 for item in low_stock_items if item['status'] == 'CRITICAL'),
        'low_count': sum(1 for item in low_stock_items if item['status'] == 'LOW'),
    }

    return render(request, 'warehouse/low_stock_alert_report.html', context)


@login_required
def low_stock_alert_export_pdf(request):
    """
    Export Low Stock Alert Report to PDF.
    """

    category_filter = request.GET.get('category', '')

    # Build low stock items data
    items_query = Item.objects.filter(is_active=True).annotate(
        current_stock=Sum('stock_records__quantity_on_hand',
                          filter=Q(stock_records__is_active=True))
    )

    if category_filter:
        items_query = items_query.filter(category__code=category_filter)

    low_stock_data = []
    for item in items_query:
        current_stock = item.current_stock or Decimal('0.00')

        if current_stock < item.minimum_stock or current_stock < item.reorder_point:
            if current_stock == 0:
                status = 'OUT OF STOCK'
            elif current_stock < item.minimum_stock:
                status = 'CRITICAL'
            else:
                status = 'LOW STOCK'

            shortage = item.reorder_point - \
                current_stock if current_stock < item.reorder_point else Decimal(
                    '0.00')

            low_stock_data.append({
                'sku': item.sku,
                'name': item.name,
                'category': item.category.name,
                'current_stock': float(current_stock),
                'minimum_stock': float(item.minimum_stock),
                'reorder_point': float(item.reorder_point),
                'shortage': float(shortage),
                'status': status,
                'uom': item.uom_stock,
            })

    # Sort by severity
    low_stock_data.sort(key=lambda x: (
        0 if x['status'] == 'OUT OF STOCK' else 1 if x['status'] == 'CRITICAL' else 2
    ))

    pdf_data = {
        'items': low_stock_data,
        'total_items': len(low_stock_data),
        'category_filter': category_filter or 'All Categories',
    }

    # Generate PDF
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')

    generator = SunplusReportGenerator(
        title='LOW STOCK ALERT REPORT',
        organization_name='ManuTrack Manufacturing System'
    )

    generator.generate_low_stock_alert_pdf(temp_file.name, pdf_data)

    with open(temp_file.name, 'rb') as f:
        pdf_content = f.read()

    os.unlink(temp_file.name)

    response = HttpResponse(pdf_content, content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="low_stock_alert_report.pdf"'

    return response
