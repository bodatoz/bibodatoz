from django import template
from decimal import Decimal

register = template.Library()


@register.filter(name='sum_attr')
def sum_attr(queryset, attr):
    """Sum specific attribute from queryset"""
    try:
        return sum(getattr(obj, attr) for obj in queryset)
    except (AttributeError, TypeError):
        return 0


@register.filter(name='avg_attr')
def avg_attr(queryset, attr):
    """Average specific attribute from queryset"""
    try:
        total = sum(getattr(obj, attr) for obj in queryset)
        count = queryset.count()
        return total / count if count > 0 else 0
    except (AttributeError, TypeError, ZeroDivisionError):
        return 0


@register.filter(name='rupiah')
def rupiah(value):
    """Format number as Rupiah with thousand separator"""
    try:
        if value is None:
            return "Rp 0"
        value = float(value)
        # Format with dot as thousand separator
        formatted = f"{value:,.0f}".replace(',', '.')
        return f"Rp {formatted}"
    except (ValueError, TypeError):
        return "Rp 0"


@register.filter(name='rupiah_color')
def rupiah_color(value):
    """Format rupiah with color based on positive/negative"""
    try:
        if value is None:
            return "Rp 0"
        value = float(value)
        formatted = f"{abs(value):,.0f}".replace(',', '.')

        if value < 0:
            return f'<span class="text-rose-600">-Rp {formatted}</span>'
        elif value > 0:
            return f'<span class="text-emerald-600">Rp {formatted}</span>'
        else:
            return f'<span class="text-slate-500">Rp {formatted}</span>'
    except (ValueError, TypeError):
        return "Rp 0"


@register.filter(name='hours_format')
def hours_format(minutes):
    """Convert minutes to hours format (X.XX hours)"""
    try:
        minutes = float(minutes)
        hours = minutes / 60
        return f"{hours:.2f}"
    except (ValueError, TypeError):
        return "0.00"


@register.filter(name='percentage')
def percentage(value, decimal_places=1):
    """Format as percentage"""
    try:
        value = float(value)
        return f"{value:.{decimal_places}f}%"
    except (ValueError, TypeError):
        return "0%"
