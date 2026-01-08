# manutrack/apps/supervisor/templatetags/supervisor_extras.py
from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Get item from dict by key"""
    return dictionary.get(key)


@register.filter
def filter_non_operator(sessions):
    """Filter non-operator sessions"""
    return [s for s in sessions if s.non_operator_job_type]
