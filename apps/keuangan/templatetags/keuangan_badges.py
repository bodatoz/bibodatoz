"""
Template tags untuk badge counts di sidebar keuangan
File: apps/keuangan/templatetags/keuangan_badges.py
"""

from django import template
from apps.keuangan.helpers import (
    get_pending_gr_count,
    get_pending_po_count,
    get_approved_gr_without_po_count,
)

register = template.Library()


@register.simple_tag(takes_context=True)
def get_badge_gr_count(context):
    """
    Get badge count for General Requisition sidebar
    - keuangan/superadmin: pending approval count
    - staff_keuangan: 0 (no badge for GR)
    """
    user = context['request'].user
    return get_pending_gr_count(user)


@register.simple_tag(takes_context=True)
def get_badge_po_count(context):
    """
    Get badge count for Purchase Order sidebar
    - keuangan/superadmin: approved GRs (no PO yet) + pending PO approval
    - staff_keuangan: approved GRs (no PO yet) only
    """
    user = context['request'].user
    
    # Approved GRs that can be converted to PO
    approved_gr_count = get_approved_gr_without_po_count(user)
    
    # POs pending approval (only for superadmin)
    pending_po_count = get_pending_po_count(user)
    
    return approved_gr_count + pending_po_count