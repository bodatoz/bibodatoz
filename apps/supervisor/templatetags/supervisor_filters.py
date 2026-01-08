# apps/supervisor/templatetags/supervisor_filters.py
from django import template
from decimal import Decimal
import locale

register = template.Library()


@register.filter
def currency_format(value):
    try:
        # Mengubah angka ke format ribuan dengan titik
        return "{:,.0f}".format(value).replace(",", ".")
    except (ValueError, TypeError):
        return value


@register.filter
def calc_plano_capacity(brochure_size):
    """
    Calculate how many brochures can fit in one plano sheet

    Args:
        brochure_size: BookSize object with brochure dimensions

    Returns:
        int: Number of brochures per plano
    """
    try:
        if not brochure_size.calculation_model:
            return 0

        plano_width = brochure_size.calculation_model.plano_width
        plano_height = brochure_size.calculation_model.plano_height

        if not plano_width or not plano_height:
            return 0

        # Calculate capacity
        brochures_per_row = int(plano_width // brochure_size.width)
        brochures_per_col = int(plano_height // brochure_size.height)
        capacity = brochures_per_row * brochures_per_col

        return capacity if capacity > 0 else 1

    except Exception:
        return 0


@register.filter
def product_category_icon(category):
    """
    Get icon class for product category

    Args:
        category: Product category code (book, brochure, banner, etc)

    Returns:
        str: FontAwesome icon class
    """
    icons = {
        'book': 'fa-book',
        'brochure': 'fa-file-alt',
        'banner': 'fa-flag',
        'sticker': 'fa-sticky-note',
    }
    return icons.get(category, 'fa-box')


@register.filter
def product_category_color(category):
    """
    Get color class for product category

    Args:
        category: Product category code

    Returns:
        str: CSS color variable or hex code
    """
    colors = {
        'book': '#3b82f6',  # Blue
        'brochure': '#10b981',  # Green
        'banner': '#8b5cf6',  # Purple
        'sticker': '#f97316',  # Orange
    }
    return colors.get(category, '#6b7280')


@register.filter
def product_badge_style(category):
    """
    Get complete badge styling for product category

    Args:
        category: Product category code

    Returns:
        dict: Style properties
    """
    styles = {
        'book': {
            'bg': '#eff6ff',
            'text': '#3b82f6',
            'border': '#bfdbfe'
        },
        'brochure': {
            'bg': '#ecfdf5',
            'text': '#10b981',
            'border': '#a7f3d0'
        },
        'banner': {
            'bg': '#f5f3ff',
            'text': '#8b5cf6',
            'border': '#ddd6fe'
        },
        'sticker': {
            'bg': '#fff7ed',
            'text': '#f97316',
            'border': '#fed7aa'
        }
    }
    return styles.get(category, {
        'bg': '#f3f4f6',
        'text': '#6b7280',
        'border': '#d1d5db'
    })


@register.filter
def material_icon(material_code):
    """
    Get icon for material category

    Args:
        material_code: Material category code

    Returns:
        str: FontAwesome icon class
    """
    icons = {
        'content_paper': 'fa-scroll',
        'cover': 'fa-book',
        'plat': 'fa-compact-disc',
        'tinta_black': 'fa-fill-drip',
        'tinta_yellow': 'fa-fill-drip',
        'tinta_magenta': 'fa-fill-drip',
        'tinta_cyan': 'fa-fill-drip',
        'kawat': 'fa-paperclip',
        'lem_panas': 'fa-fire',
        'lem_dingin': 'fa-snowflake',
        'end_sheet': 'fa-file',
        'karton': 'fa-box',
        'laminating': 'fa-layer-group',
        'kelambu': 'fa-th',
        'pita': 'fa-ribbon',
        'benang': 'fa-link',
        'brochure_paper': 'fa-file-alt',
        'cutting': 'fa-cut',
        'folding': 'fa-compress',
    }
    return icons.get(material_code, 'fa-box')


@register.filter
def format_percentage(value):
    """
    Format decimal as percentage with 2 decimal places

    Args:
        value: Decimal value

    Returns:
        str: Formatted percentage
    """
    try:
        return f"{float(value):.2f}%"
    except (ValueError, TypeError):
        return "0.00%"


@register.filter
def subtract(value, arg):
    """
    Subtract arg from value

    Args:
        value: First number
        arg: Number to subtract

    Returns:
        Result of subtraction
    """
    try:
        return int(value) - int(arg)
    except (ValueError, TypeError):
        return 0


@register.filter
def multiply(value, arg):
    """
    Multiply value by arg

    Args:
        value: First number
        arg: Multiplier

    Returns:
        Result of multiplication
    """
    try:
        return Decimal(str(value)) * Decimal(str(arg))
    except (ValueError, TypeError):
        return Decimal('0')


@register.filter
def divide(value, arg):
    """
    Divide value by arg

    Args:
        value: Dividend
        arg: Divisor

    Returns:
        Result of division
    """
    try:
        divisor = Decimal(str(arg))
        if divisor == 0:
            return Decimal('0')
        return Decimal(str(value)) / divisor
    except (ValueError, TypeError):
        return Decimal('0')


@register.simple_tag
def get_production_status_badge(job):
    """
    Get complete HTML badge for production status

    Args:
        job: BookBudget instance

    Returns:
        str: HTML string for status badge
    """
    if job.in_production:
        return '''
        <span class="px-3 py-1.5 bg-blue-100 text-blue-800 text-xs font-semibold rounded-full inline-flex items-center gap-1.5">
            <span class="w-1.5 h-1.5 bg-blue-500 rounded-full animate-pulse"></span>
            In Production
        </span>
        '''
    elif job.sent_to_production:
        return '''
        <span class="px-3 py-1.5 bg-yellow-100 text-yellow-800 text-xs font-semibold rounded-full inline-flex items-center gap-1.5">
            <span class="w-1.5 h-1.5 bg-yellow-500 rounded-full"></span>
            Sent to Production
        </span>
        '''
    else:
        return '''
        <span class="px-3 py-1.5 bg-green-100 text-green-800 text-xs font-semibold rounded-full inline-flex items-center gap-1.5">
            <span class="w-1.5 h-1.5 bg-green-500 rounded-full"></span>
            Approved
        </span>
        '''


@register.simple_tag
def get_product_specs_summary(job):
    """
    Get product specifications summary based on product type

    Args:
        job: BookBudget instance

    Returns:
        str: Formatted specifications string
    """
    if job.is_book():
        return f"{job.total_pages} pages, {job.signature_count} signatures"
    elif job.is_brochure():
        if job.plano_capacity and job.total_planos:
            return f"{job.plano_capacity}/plano, {job.total_planos:.1f} planos total"
        else:
            return f"{job.oplagh:,} quantity"
    else:
        return f"{job.oplagh:,} quantity"


@register.filter
def abs_value(value):
    """Return absolute value"""
    try:
        return abs(value)
    except (ValueError, TypeError):
        return value


@register.filter
def multiply(value, arg):
    """Multiply value by arg"""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0


@register.filter
def sum_attr(queryset, attr_name):
    """
    Sum an attribute from a list of dictionaries
    Usage: {{ pos|sum_attr:"total_amount" }}
    """
    try:
        total = sum(item.get(attr_name, 0) for item in queryset)
        return total
    except (TypeError, AttributeError):
        return 0
