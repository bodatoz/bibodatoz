"""
Helper functions untuk Warehouse Requisition System
"""

from datetime import datetime


def check_warehouse_staff(user):
    """Check if user is warehouse staff (admin_gudang or staff_gudang) or superadmin"""
    return user.role in ['warehouse_admin', 'admin_gudang', 'staff_gudang'] or user.is_superuser or user.role == 'superadmin'


def check_superadmin(user):
    """Check if user is superadmin"""
    return user.is_superuser or user.role == 'superadmin'


# ============================================================
# GENERAL REQUISITION PERMISSIONS
# ============================================================

def check_can_create_gr(user):
    """
    Check if user can create General Requisition
    Roles: admin_produksi, admin_gudang, head_maintenance, keuangan, staff_gudang
    """
    allowed_roles = ['admin', 'warehouse_admin',
                     'head_maintenance', 'keuangan', 'staff_gudang', 'staff_produksi', 'sirkulasi']
    return user.role in allowed_roles or user.is_superuser or user.role == 'superadmin'


def check_can_approve_gr(user):
    """
    Check if user can approve General Requisition
    Roles: supervisor, superadmin
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


# ============================================================
# PURCHASE ORDER PERMISSIONS
# ============================================================

def check_can_create_po(user):
    """
    Check if user can create Purchase Order
    Roles: staff_keuangan, keuangan, superadmin
    """
    allowed_roles = ['staff_keuangan', 'keuangan']
    return user.role in allowed_roles or user.is_superuser or user.role == 'superadmin'


def check_can_approve_po(user):
    """
    Check if user can approve Purchase Order
    Roles: keuangan, supervisor, superadmin
    """
    allowed_roles = ['manager']
    return user.role in allowed_roles or user.is_superuser or user.role == 'superadmin'


# ============================================================
# JOB REQUISITION PERMISSIONS
# ============================================================

def check_can_create_job_req(user):
    """
    Check if user can create Job Requisition
    Roles: admin_produksi, head_maintenance, staff_sirkulasi, staff_produksi
    """
    allowed_roles = ['admin', 'head_maintenance',
                     'staff_sirkulasi', 'staff_produksi', 'sirkulasi']
    return user.role in allowed_roles or user.is_superuser or user.role == 'superadmin'


def check_can_approve_job_req(user):
    """
    Check if user can approve Job Requisition
    Roles: supervisor, superadmin
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_job_req_supervisor(user):
    """
    Check if user can approve Job Requisition as SUPERVISOR (Level 1)
    Roles: supervisor, head_maintenance, admin_produksi
    """
    if not hasattr(user, 'role'):
        return False

    allowed_roles = [
        'superadmin',
        'supervisor',
        'head_maintenance',
        'admin_produksi',  # Admin produksi bisa approve level 1
    ]

    return user.role in allowed_roles


def check_can_approve_job_req_manager(user):
    """
    Check if user can approve Job Requisition as MANAGER (Level 2 - Final)
    Roles: manager, head_maintenance (as manager level)
    """
    if not hasattr(user, 'role'):
        return False

    allowed_roles = [
        'superadmin',
        'manager',
        'head_maintenance',  # Head maintenance bisa approve final
    ]

    return user.role in allowed_roles


# ============================================================
# INDIRECT REQUISITION PERMISSIONS (NEW)
# ============================================================

def check_can_create_indirect_req(user):
    """
    Check if user can create Indirect Requisition
    Roles: admin_produksi, admin_gudang, head_maintenance, staff_gudang
    """
    allowed_roles = ['admin', 'admin_gudang',
                     'head_maintenance', 'staff_gudang', 'staff_produksi', 'sirkulasi', 'staff_sirkulasi']
    return user.role in allowed_roles or user.is_superuser or user.role == 'superadmin'


def check_can_approve_indirect_req(user):
    """
    Check if user can approve Indirect Requisition
    Roles: supervisor, superadmin
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_indirect_req_supervisor(user):
    """
    Check if user can approve Indirect Requisition as SUPERVISOR (Level 1)
    Roles: supervisor, head_maintenance, admin_gudang
    """
    if not hasattr(user, 'role'):
        return False

    allowed_roles = [
        'superadmin',
        'supervisor',
        'head_maintenance',
        'admin_gudang',  # Admin gudang bisa approve level 1
    ]

    return user.role in allowed_roles


def check_can_approve_indirect_req_manager(user):
    """
    Check if user can approve Indirect Requisition as MANAGER (Level 2 - Final)
    Roles: manager, head_maintenance (as manager level)
    """
    if not hasattr(user, 'role'):
        return False

    allowed_roles = [
        'superadmin',
        'manager',
        'head_maintenance',  # Head maintenance bisa approve final
    ]

    return user.role in allowed_roles
# ============================================================
# NUMBER GENERATORS
# ============================================================


def generate_gr_number():
    """Generate General Requisition number: GR-25-0001"""
    from .models_requisition import GeneralRequisition

    today = datetime.now()
    year_short = today.strftime('%y')
    prefix = f"GR-{year_short}-"

    last_gr = GeneralRequisition.objects.filter(
        gr_number__startswith=prefix
    ).order_by('-gr_number').first()

    if last_gr:
        try:
            last_seq = int(last_gr.gr_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


def generate_po_number():
    """Generate Purchase Order number: PO-25-0001"""
    from .models_requisition import PurchaseOrder

    today = datetime.now()
    year_short = today.strftime('%y')
    prefix = f"PO-{year_short}-"

    last_po = PurchaseOrder.objects.filter(
        po_number__startswith=prefix
    ).order_by('-po_number').first()

    if last_po:
        try:
            last_seq = int(last_po.po_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


def generate_req_number():
    """Generate Job Requisition number: REQ-25-0001"""
    from .models_requisition import JobRequisition

    today = datetime.now()
    year_short = today.strftime('%y')
    prefix = f"REQ-{year_short}-"

    last_req = JobRequisition.objects.filter(
        req_number__startswith=prefix
    ).order_by('-req_number').first()

    if last_req:
        try:
            last_seq = int(last_req.req_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


def generate_irq_number():
    """Generate Indirect Requisition number: IRQ-25-0001"""
    from .models_requisition import IndirectRequisition

    today = datetime.now()
    year_short = today.strftime('%y')
    prefix = f"IRQ-{year_short}-"

    last_irq = IndirectRequisition.objects.filter(
        req_number__startswith=prefix
    ).order_by('-req_number').first()

    if last_irq:
        try:
            last_seq = int(last_irq.req_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


def generate_grn_number():
    """Generate GRN number: GRN-20241127-0001"""
    from .models import GoodsReceiptNote

    today = datetime.now()
    prefix = f"GRN-{today.strftime('%Y%m%d')}"

    last_grn = GoodsReceiptNote.objects.filter(
        grn_number__startswith=prefix
    ).order_by('-grn_number').first()

    if last_grn:
        try:
            last_seq = int(last_grn.grn_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}-{next_seq:04d}"


# Add to apps/warehouse_admin/helpers.py atau create new helper file

def check_can_create_production_return(user):
    """
    Check if user can create production return.
    Allowed: admin (produksi), staff_produksi, superadmin

    Roles that can create:
    - superadmin: Full access
    - admin: Admin Produksi (sesuai CustomUser.ROLE_CHOICES)
    - staff_produksi: Staff Produksi
    """
    if not user.is_authenticated:
        return False

    # Superadmin always allowed
    if user.is_superuser or getattr(user, 'role', None) == 'superadmin':
        return True

    # Production team roles (match dengan CustomUser model)
    allowed_roles = ['admin', 'staff_produksi']
    return getattr(user, 'role', None) in allowed_roles


def check_can_approve_production_return(user):
    """
    Check if user can approve production return.
    Allowed: warehouse_admin, superadmin

    Roles that can approve:
    - superadmin: Full access
    - warehouse_admin: Warehouse Admin
    """
    if not user.is_authenticated:
        return False

    # Superadmin always allowed
    if user.is_superuser or getattr(user, 'role', None) == 'superadmin':
        return True

    # Warehouse admin only
    return getattr(user, 'role', None) == 'warehouse_admin'


def check_warehouse_admin(user):
    """
    Check if user is warehouse admin/staff.
    Allowed: warehouse_admin, staff_gudang, superadmin

    Roles with warehouse access:
    - superadmin: Full access
    - warehouse_admin: Warehouse Admin
    - staff_gudang: Warehouse Staff
    """
    if not user.is_authenticated:
        return False

    # Superadmin always allowed
    if user.is_superuser or getattr(user, 'role', None) == 'superadmin':
        return True

    # Warehouse team roles
    allowed_roles = ['warehouse_admin', 'staff_gudang']
    return getattr(user, 'role', None) in allowed_roles


def generate_production_return_number():
    """
    Generate unique production return number.
    Format: PR-YYYYMMDD-XXXX
    Example: PR-20250127-0001
    """
    from datetime import datetime
    from apps.warehouse.models import ProductionReturn

    today = datetime.now()
    prefix = f"PR-{today.strftime('%Y%m%d')}"

    last_return = ProductionReturn.objects.filter(
        return_number__startswith=prefix
    ).order_by('-return_number').first()

    if last_return:
        try:
            last_seq = int(last_return.return_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}-{next_seq:04d}"


def get_available_materials_for_job(job):
    """
    Get list of materials yang sudah di-issue untuk job tertentu
    dan bisa di-return.
    Returns: queryset of GIItem
    """
    from apps.warehouse.models import GIItem
    from django.db.models import Sum, F

    # Get all GI items for this job yang sudah issued
    gi_items = GIItem.objects.filter(
        gi__job_number=job,
        gi__status='issued'
    ).select_related('item', 'location', 'batch').values(
        'item',
        'item__sku',
        'item__name',
        'item__uom_usage',
        'batch',
        'batch__batch_number',
        'location',
        'location__code'
    ).annotate(
        total_issued=Sum('quantity_issued'),
        avg_unit_cost=Sum(F('quantity_issued') *
                          F('unit_cost')) / Sum('quantity_issued')
    )

    # TODO: Subtract already returned quantities in future version
    # For now, return all issued items

    return gi_items


def get_gi_items_for_return(job, item_sku):
    """
    Get GI items untuk specific item yang bisa di-return.
    Returns list dengan FIFO order (oldest first).
    """
    from apps.warehouse.models import GIItem

    gi_items = GIItem.objects.filter(
        gi__job_number=job,
        gi__status='issued',
        item__sku=item_sku
    ).select_related('item', 'batch', 'location').order_by('gi__issue_date', 'created_at')

    return gi_items


def calculate_return_cost(gi_item, quantity_to_return):
    """
    Calculate cost untuk returned quantity berdasarkan GI item (FIFO).

    Args:
        gi_item: GIItem object
        quantity_to_return: Decimal quantity to return

    Returns:
        dict with unit_cost, total_cost, batch, location
    """
    unit_cost = gi_item.unit_cost
    total_cost = quantity_to_return * unit_cost

    return {
        'unit_cost': unit_cost,
        'total_cost': total_cost,
        'batch': gi_item.batch,
        'location': gi_item.location,
    }
