"""
MAINTENANCE PERMISSION DECORATORS
Role-based access control for maintenance features
"""

from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def maintenance_access_required(view_func):
    """
    Allow access to:
    - maintenance, ground (basic access - dashboard + daily reports)
    - head_maintenance (full access)
    - supervisor (full access)
    - superadmin (full access)
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Please login to access this page.')
            return redirect('accounts:login')

        allowed_roles = [
            'maintenance',
            'ground',
            'head_maintenance',
            'supervisor',
            'superadmin'
        ]

        if request.user.role not in allowed_roles:
            messages.error(
                request,
                'Anda tidak memiliki akses ke modul Maintenance.'
            )
            return redirect('landing:home')

        return view_func(request, *args, **kwargs)

    return wrapper


def head_maintenance_required(view_func):
    """
    Restrict access to head_maintenance, supervisor, and superadmin only
    Used for: Analytics, Schedules, Full Maintenance History
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Please login to access this page.')
            return redirect('accounts:login')

        allowed_roles = ['head_maintenance', 'supervisor', 'superadmin']

        if request.user.role not in allowed_roles:
            messages.error(
                request,
                'Akses terbatas untuk Head Maintenance atau Supervisor.'
            )
            return redirect('maintenance:dashboard')

        return view_func(request, *args, **kwargs)

    return wrapper


def can_edit_maintenance(view_func):
    """
    Check if user can edit/delete maintenance records
    Only head_maintenance, supervisor, superadmin can edit
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login')

        allowed_roles = ['head_maintenance', 'supervisor', 'superadmin']

        if request.user.role not in allowed_roles:
            messages.error(
                request,
                'Anda tidak memiliki hak untuk mengedit data maintenance.'
            )
            return redirect('maintenance:dashboard')

        return view_func(request, *args, **kwargs)

    return wrapper


def check_maintenance_role(user):
    """
    Helper function to check if user has maintenance access
    Returns True if user has any maintenance role
    """
    return user.is_authenticated and user.role in [
        'maintenance',
        'ground',
        'head_maintenance',
        'supervisor',
        'superadmin'
    ]


def is_head_maintenance(user):
    """
    Helper function to check if user is head_maintenance or above
    """
    return user.is_authenticated and user.role in [
        'head_maintenance',
        'supervisor',
        'superadmin'
    ]
