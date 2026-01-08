#apps/supervisor/helpers.py
from datetime import datetime


"""
Helper functions for warehouse permission checks
Updated for 2-level approval workflow
"""

def check_can_approve_gr(user):
    """
    Check if user can approve General Requisition
    Roles: supervisor, superadmin
    
    GR = 1 level approval (Supervisor only)
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_po(user):
    """
    Check if user can approve Purchase Order
    Roles: manager, superadmin
    
    PO = 1 level approval (Manager only) - CHANGED FROM SUPERVISOR
    """
    return user.role == 'manager' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_job_req_supervisor(user):
    """
    Check if user can approve Job Requisition at SUPERVISOR level (Level 1)
    Roles: supervisor, superadmin
    
    Job Req = 2 level approval (Supervisor → Manager)
    This is LEVEL 1
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_job_req_manager(user):
    """
    Check if user can approve Job Requisition at MANAGER level (Level 2)
    Roles: manager, superadmin
    
    Job Req = 2 level approval (Supervisor → Manager)
    This is LEVEL 2 (FINAL)
    """
    return user.role == 'manager' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_indirect_req_supervisor(user):
    """
    Check if user can approve Indirect Requisition at SUPERVISOR level (Level 1)
    Roles: supervisor, superadmin
    
    Indirect Req = 2 level approval (Supervisor → Manager)
    This is LEVEL 1
    """
    return user.role == 'supervisor' or user.is_superuser or user.role == 'superadmin'


def check_can_approve_indirect_req_manager(user):
    """
    Check if user can approve Indirect Requisition at MANAGER level (Level 2)
    Roles: manager, superadmin
    
    Indirect Req = 2 level approval (Supervisor → Manager)
    This is LEVEL 2 (FINAL)
    """
    return user.role == 'manager' or user.is_superuser or user.role == 'superadmin'


# Backward compatibility (deprecated)
def check_can_approve_job_req(user):
    """
    DEPRECATED: Use check_can_approve_job_req_supervisor or check_can_approve_job_req_manager
    Kept for backward compatibility
    """
    return check_can_approve_job_req_supervisor(user) or check_can_approve_job_req_manager(user)


def check_can_approve_indirect_req(user):
    """
    DEPRECATED: Use check_can_approve_indirect_req_supervisor or check_can_approve_indirect_req_manager
    Kept for backward compatibility
    """
    return check_can_approve_indirect_req_supervisor(user) or check_can_approve_indirect_req_manager(user)


# ============================================
# NOTIFICATION COUNT HELPERS
# ============================================

def get_pending_approvals_for_supervisor(user):
    """
    Get pending approval counts for SUPERVISOR role
    Returns dict with counts for each type
    """
    if not check_can_approve_gr(user):
        return {
            'gr': 0,
            'job_req': 0,
            'indirect_req': 0,
            'total': 0
        }
    
    from apps.warehouse.models_requisition import (
        GeneralRequisition, 
        JobRequisition, 
        IndirectRequisition
    )
    
    gr_count = GeneralRequisition.objects.filter(
        status='pending_approval'
    ).count()
    
    job_req_count = JobRequisition.objects.filter(
        status='pending_supervisor'  # Level 1
    ).count()
    
    indirect_req_count = IndirectRequisition.objects.filter(
        status='pending_supervisor'  # Level 1
    ).count()
    
    return {
        'gr': gr_count,
        'job_req': job_req_count,
        'indirect_req': indirect_req_count,
        'total': gr_count + job_req_count + indirect_req_count
    }


def get_pending_approvals_for_manager(user):
    """
    Get pending approval counts for MANAGER role
    Returns dict with counts for each type
    """
    if not check_can_approve_po(user):
        return {
            'po': 0,
            'job_req': 0,
            'indirect_req': 0,
            'total': 0
        }
    
    from apps.warehouse.models_requisition import (
        PurchaseOrder,
        JobRequisition, 
        IndirectRequisition
    )
    
    po_count = PurchaseOrder.objects.filter(
        status='pending_approval'
    ).count()
    
    job_req_count = JobRequisition.objects.filter(
        status='pending_manager'  # Level 2
    ).count()
    
    indirect_req_count = IndirectRequisition.objects.filter(
        status='pending_manager'  # Level 2
    ).count()
    
    return {
        'po': po_count,
        'job_req': job_req_count,
        'indirect_req': indirect_req_count,
        'total': po_count + job_req_count + indirect_req_count
    }


def get_pending_approvals_for_superadmin(user):
    """
    Get ALL pending approval counts for SUPERADMIN
    Returns dict with counts for each type
    """
    if not user.is_superuser and user.role != 'superadmin':
        return {
            'gr': 0,
            'po': 0,
            'job_req_supervisor': 0,
            'job_req_manager': 0,
            'indirect_req_supervisor': 0,
            'indirect_req_manager': 0,
            'total': 0
        }
    
    from apps.warehouse.models_requisition import (
        GeneralRequisition,
        PurchaseOrder,
        JobRequisition, 
        IndirectRequisition
    )
    
    gr_count = GeneralRequisition.objects.filter(
        status='pending_approval'
    ).count()
    
    po_count = PurchaseOrder.objects.filter(
        status='pending_approval'
    ).count()
    
    job_req_supervisor_count = JobRequisition.objects.filter(
        status='pending_supervisor'
    ).count()
    
    job_req_manager_count = JobRequisition.objects.filter(
        status='pending_manager'
    ).count()
    
    indirect_req_supervisor_count = IndirectRequisition.objects.filter(
        status='pending_supervisor'
    ).count()
    
    indirect_req_manager_count = IndirectRequisition.objects.filter(
        status='pending_manager'
    ).count()
    
    total = (gr_count + po_count + job_req_supervisor_count + 
             job_req_manager_count + indirect_req_supervisor_count + 
             indirect_req_manager_count)
    
    return {
        'gr': gr_count,
        'po': po_count,
        'job_req_supervisor': job_req_supervisor_count,
        'job_req_manager': job_req_manager_count,
        'indirect_req_supervisor': indirect_req_supervisor_count,
        'indirect_req_manager': indirect_req_manager_count,
        'total': total
    }
