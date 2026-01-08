"""
Context processors untuk modul Keuangan
Menyediakan data global untuk semua template di keuangan
"""

from .helpers import (
    get_pending_gr_count,
    get_pending_po_count,
    get_approved_gr_without_po_count
)


def finance_notifications(request):
    """
    Context processor untuk notifikasi keuangan
    Menambahkan counter untuk GR & PO yang butuh action
    """
    if not request.user.is_authenticated:
        return {}

    # Hitung notifikasi
    pending_gr = get_pending_gr_count(request.user)
    pending_po = get_pending_po_count(request.user)
    approved_gr_no_po = get_approved_gr_without_po_count(request.user)

    # Total notifikasi untuk requisition
    total_requisition_notif = pending_gr + approved_gr_no_po + pending_po

    return {
        'pending_gr_count': pending_gr,
        'pending_po_count': pending_po,
        'approved_gr_no_po_count': approved_gr_no_po,
        'total_requisition_notif': total_requisition_notif,
    }
