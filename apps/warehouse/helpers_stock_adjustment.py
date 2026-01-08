def check_superadmin(user):
    """
    Check if user is superadmin.
    Only superadmin can create, approve, and manage stock adjustments.
    """
    if not user.is_authenticated:
        return False

    return user.is_superuser or getattr(user, 'role', None) == 'superadmin'


def generate_adjustment_number():
    """
    Generate unique adjustment number.
    Format: ADJ-YYYYMMDD-XXXX
    Example: ADJ-20250128-0001
    """
    from datetime import datetime
    from apps.warehouse.models import StockAdjustment

    today = datetime.now()
    prefix = f"ADJ-{today.strftime('%Y%m%d')}"

    last_adj = StockAdjustment.objects.filter(
        adjustment_number__startswith=prefix
    ).order_by('-adjustment_number').first()

    if last_adj:
        try:
            last_seq = int(last_adj.adjustment_number.split('-')[-1])
            next_seq = last_seq + 1
        except:
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}-{next_seq:04d}"


def get_current_stock_info(item, location, batch=None):
    """
    Get current stock information untuk item di location tertentu.
    Returns dict dengan quantity_on_hand, unit_cost, total_value.

    Args:
        item: Item object
        location: WarehouseLocation object
        batch: StockBatch object (optional)

    Returns:
        dict: {
            'exists': bool,
            'quantity_on_hand': Decimal,
            'unit_cost': Decimal,
            'total_value': Decimal,
            'quantity_allocated': Decimal,
        }
    """
    from apps.warehouse.models import Stock
    from decimal import Decimal

    stock = Stock.objects.filter(
        item=item,
        location=location,
        batch=batch
    ).first()

    if stock:
        return {
            'exists': True,
            'quantity_on_hand': stock.quantity_on_hand,
            'unit_cost': stock.unit_cost,
            'total_value': stock.total_value,
            'quantity_allocated': stock.quantity_allocated,
        }
    else:
        return {
            'exists': False,
            'quantity_on_hand': Decimal('0.00'),
            'unit_cost': Decimal('0.00'),
            'total_value': Decimal('0.00'),
            'quantity_allocated': Decimal('0.00'),
        }


def validate_adjustment_approval(adjustment, approver):
    """
    Validate if adjustment can be approved by this user.
    Implements 4-eyes principle: approver must be different from creator.

    Args:
        adjustment: StockAdjustment object
        approver: User object

    Returns:
        tuple: (is_valid: bool, error_message: str or None)
    """
    # Check if approver is superadmin
    if not check_superadmin(approver):
        return False, "Only superadmin can approve stock adjustments"

    # Check adjustment status
    if not adjustment.can_be_approved():
        return False, f"Adjustment cannot be approved in status: {adjustment.get_status_display()}"

    # 4-eyes principle: approver must be different from creator
    if approver == adjustment.created_by:
        return False, "Approver must be different from creator (4-eyes principle)"

    # Check if adjustment has items
    if not adjustment.items.exists():
        return False, "Adjustment has no items"

    return True, None


def calculate_value_impact(quantity_difference, unit_cost):
    """
    Calculate value impact dari adjustment.

    Args:
        quantity_difference: Decimal (positive or negative)
        unit_cost: Decimal

    Returns:
        Decimal: total value impact
    """
    from decimal import Decimal

    return quantity_difference * unit_cost


def get_adjustment_summary_by_period(year, month):
    """
    Get summary of adjustments untuk period tertentu.
    Useful untuk monthly reporting.

    Args:
        year: int
        month: int (1-12)

    Returns:
        dict: Summary statistics
    """
    from apps.warehouse.models import StockAdjustment
    from django.db.models import Sum, Count
    from datetime import date

    # Get first and last day of month
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    first_day = date(year, month, 1)

    adjustments = StockAdjustment.objects.filter(
        adjustment_date__gte=first_day,
        adjustment_date__lt=next_month,
        status='approved'
    )

    summary = adjustments.aggregate(
        total_count=Count('adjustment_number'),
        total_value_impact=Sum('items__total_value_impact')
    )

    # Count by type
    by_type = {}
    for adj_type, adj_label in StockAdjustment.ADJUSTMENT_TYPE_CHOICES:
        count = adjustments.filter(adjustment_type=adj_type).count()
        if count > 0:
            by_type[adj_type] = {
                'label': adj_label,
                'count': count
            }

    return {
        'period': f"{first_day.strftime('%B %Y')}",
        'total_count': summary['total_count'] or 0,
        'total_value_impact': summary['total_value_impact'] or 0,
        'by_type': by_type,
    }


def export_adjustment_to_excel(adjustment):
    """
    Export adjustment details to Excel format.
    Useful untuk dokumentasi dan audit.

    Args:
        adjustment: StockAdjustment object

    Returns:
        Excel file content (binary)
    """
    # TODO: Implement Excel export using openpyxl
    # This is placeholder for future implementation
    pass


def get_items_with_frequent_adjustments(days=90, min_adjustments=3):
    """
    Get items yang sering di-adjust (potential problem items).
    Useful untuk identify systematic issues.

    Args:
        days: int, look back period in days
        min_adjustments: int, minimum number of adjustments to flag

    Returns:
        QuerySet of items with adjustment count
    """
    from apps.warehouse.models import StockAdjustmentItem, Item
    from django.db.models import Count
    from django.utils import timezone
    from datetime import timedelta

    cutoff_date = timezone.now().date() - timedelta(days=days)

    items_with_adjustments = StockAdjustmentItem.objects.filter(
        adjustment__adjustment_date__gte=cutoff_date,
        adjustment__status='approved'
    ).values('item').annotate(
        adjustment_count=Count('adjustment')
    ).filter(
        adjustment_count__gte=min_adjustments
    ).order_by('-adjustment_count')

    # Get full item objects
    item_ids = [item['item'] for item in items_with_adjustments]
    items = Item.objects.filter(id__in=item_ids)

    # Attach count to items
    count_map = {item['item']: item['adjustment_count']
                 for item in items_with_adjustments}
    for item in items:
        item.adjustment_count = count_map.get(item.id, 0)

    return items
