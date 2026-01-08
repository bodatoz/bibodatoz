# apps/admin_produksi/decorators.py

from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def admin_production_required(view_func):
    """
    Decorator untuk memastikan user adalah admin_produksi, superadmin, sirkulasi, atau admin
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Check if user is authenticated
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan login terlebih dahulu.')
            return redirect('accounts:login')

        # Check if user has proper role
        if request.user.role not in ['admin_produksi', 'superadmin', 'sirkulasi', 'admin']:
            messages.error(
                request,
                'Anda tidak memiliki akses ke halaman ini. Hanya Admin Produksi, Superadmin, dan Sirkulasi yang dapat mengakses.'
            )
            # Redirect based on user role
            if request.user.role == 'operator':
                return redirect('operators:dashboard')
            elif request.user.role == 'supervisor':
                return redirect('supervisor:dashboard')
            elif request.user.role == 'maintenance':
                return redirect('maintenance:dashboard')
            else:
                return redirect('accounts:login')

        return view_func(request, *args, **kwargs)

    return wrapper


def superadmin_required(view_func):
    """
    Decorator untuk memastikan user adalah superadmin
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Check if user is authenticated
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan login terlebih dahulu.')
            return redirect('accounts:login')

        if request.user.role != 'superadmin':
            messages.error(
                request,
                'Anda tidak memiliki akses ke halaman ini. Hanya Superadmin yang dapat mengakses.'
            )
            return redirect('admin_produksi:main_dashboard')

        return view_func(request, *args, **kwargs)

    return wrapper


def sirkulasi_only(view_func):
    """
    Decorator untuk memastikan user adalah sirkulasi atau superadmin
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Check if user is authenticated
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan login terlebih dahulu.')
            return redirect('accounts:login')

        if request.user.role not in ['sirkulasi', 'superadmin', 'admin']:
            messages.error(
                request,
                'Anda tidak memiliki akses ke halaman ini. Hanya Sirkulasi dan Superadmin yang dapat mengakses.'
            )
            return redirect('admin_produksi:main_dashboard')

        return view_func(request, *args, **kwargs)

    return wrapper
