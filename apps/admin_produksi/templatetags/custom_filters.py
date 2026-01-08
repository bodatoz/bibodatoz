from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Get item from dictionary by key"""
    if dictionary:
        return dictionary.get(key)
    return None


@register.filter
def replace(value, arg):
    """Replace characters in string"""
    if arg:
        old, new = arg.split(',')
        return value.replace(old, new)
    return value
