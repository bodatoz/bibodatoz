"""
Helper functions untuk modul Keuangan
"""


def check_finance_staff(user):
    """Check if user is finance staff (keuangan or staff_keuangan)"""
    if not user.is_authenticated:
        return False
    return user.role in ['keuangan', 'staff_keuangan'] or user.is_superuser or user.role == 'superadmin'


def check_can_approve_gr_finance(user):
    """
    Check if user can approve General Requisition in finance module
    Roles: superadmin, keuangan
    """
    if not user.is_authenticated:
        return False
    return user.role in ['keuangan'] or user.is_superuser or user.role == 'superadmin'


def check_can_create_po_finance(user):
    """
    Check if user can create Purchase Order in finance module
    Roles: keuangan, staff_keuangan, superadmin
    """
    if not user.is_authenticated:
        return False
    return user.role in ['keuangan', 'staff_keuangan'] or user.is_superuser or user.role == 'superadmin'


def check_can_approve_po_finance(user):
    """
    Check if user can approve Purchase Order in finance module
    Roles: manager, superadmin
    """
    if not user.is_authenticated:
        return False
    return user.role in ['superadmin'] or user.is_superuser or user.role == 'superadmin'


def get_pending_gr_count(user):
    """
    Get count of GRs pending approval for finance user
    Only GRs with status 'pending_approval'
    """
    if not check_can_approve_gr_finance(user):
        return 0

    from apps.warehouse.models_requisition import GeneralRequisition
    return GeneralRequisition.objects.filter(status='pending_approval').count()


def get_pending_po_count(user):
    """
    Get count of POs pending approval for finance user
    Only POs with status 'pending_approval'
    """
    if not check_can_approve_po_finance(user):
        return 0

    from apps.warehouse.models_requisition import PurchaseOrder
    return PurchaseOrder.objects.filter(status='pending_approval').count()


def get_approved_gr_without_po_count(user):
    """
    Get count of approved GRs that haven't been converted to PO yet
    """
    if not check_can_create_po_finance(user):
        return 0

    from apps.warehouse.models_requisition import GeneralRequisition
    # GR yang approved tapi belum ada PO nya (completed = sudah jadi PO)
    return GeneralRequisition.objects.filter(status='approved').count()
