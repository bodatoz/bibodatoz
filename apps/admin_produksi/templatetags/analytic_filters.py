# apps/admin_produksi/templatetags/analytic_filters.py
# CREATE THIS FILE IF IT DOESN'T EXIST

from django import template

register = template.Library()


@register.filter
def sum_attribute(queryset, attribute):
    """Sum a specific attribute from a list of dicts or objects"""
    try:
        if isinstance(queryset, list):
            return sum(item.get(attribute, 0) if isinstance(item, dict) else getattr(item, attribute, 0) for item in queryset)
        return 0
    except:
        return 0
