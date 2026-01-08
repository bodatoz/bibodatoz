# manutrack/apps/accounts/views.py
from urllib.parse import urlencode
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.utils.http import url_has_allowed_host_and_scheme


# ✅ Helper function untuk validate redirect URL
def get_safe_redirect_url(request, default_url='landing:login_portal'):
    """
    Get safe redirect URL from next parameter

    Args:
        request: HttpRequest object
        default_url: Default URL name to redirect if next is not safe

    Returns:
        str: Safe redirect URL or None
    """
    next_url = request.GET.get('next') or request.POST.get('next')

    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure()
    ):
        return next_url

    return None


@never_cache
@require_http_methods(["GET", "POST"])
def login_admin_produksi(request):
    """Login untuk Admin Produksi & Sirkulasi"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)

        if request.user.role == 'sirkulasi':
            return redirect('admin_produksi:inventory_dashboard')
        else:
            return redirect('admin_produksi:main_dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None and user.role in ['admin', 'superadmin', 'sirkulasi']:
            login(request, user)

            if next_url and url_has_allowed_host_and_scheme(
                url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)

            if user.role == 'sirkulasi':
                return redirect('admin_produksi:inventory_dashboard')
            else:
                return redirect('admin_produksi:main_dashboard')
        else:
            messages.error(
                request, 'Username atau password salah, atau Anda tidak memiliki akses.')

        # ✅ FIXED
        if next_url:
            login_url = reverse('accounts:login_admin_produksi')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_admin_produksi')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_admin_produksi.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_operators(request):
    """Login untuk Operator Mesin"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('operators:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None and user.role == 'operator':
            login(request, user)

            if next_url and url_has_allowed_host_and_scheme(
                url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)

            return redirect('operators:dashboard')
        else:
            messages.error(
                request, 'Username atau password salah, atau Anda bukan operator mesin.')

        # ✅ FIXED
        if next_url:
            login_url = reverse('accounts:login_operators')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_operators')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_operators.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_warehouse_admin(request):
    """Login untuk Warehouse Admin dan Superadmin"""

    # Get next parameter
    next_url = request.GET.get('next') or request.POST.get('next')

    # Check if already authenticated
    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('warehouse:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password=password)

        if user is not None:
            allowed_roles = ['warehouse_admin', 'superadmin', 'admin',
                             'supervisor', 'keuangan', 'head_maintenance', 'manager', 'staff_produksi']
            if user.role in allowed_roles or user.is_superuser:
                login(request, user)

                # ✅ Validate and redirect to next URL
                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure()
                ):
                    messages.success(
                        request, f'Selamat datang, {user.full_name}!')
                    return redirect(next_url)

                messages.success(request, f'Selamat datang, {user.full_name}!')
                return redirect('warehouse:dashboard')
            else:
                messages.error(
                    request, 'Anda tidak memiliki akses ke Warehouse System')
        else:
            messages.error(request, 'Username atau password salah.')

        # ✅ FIXED: Build redirect URL properly
        if next_url:
            # Use reverse() to get URL path, then append query string
            login_url = reverse('accounts:login_warehouse_admin')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')

        return redirect('accounts:login_warehouse_admin')

    # Pass next_url to template
    context = {
        'next_url': next_url,
    }
    return render(request, 'accounts/login_warehouse_admin.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_supervisor(request):
    """Login untuk Supervisor"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('supervisor:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            allowed_roles = ['supervisor', 'superadmin', 'manager']
            if user.role in allowed_roles or user.is_superuser:
                login(request, user)

                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    messages.success(
                        request, f'Welcome back, {user.full_name}!')
                    return redirect(next_url)

                messages.success(request, f'Welcome back, {user.full_name}!')
                return redirect('supervisor:dashboard')
            else:
                messages.error(
                    request, 'Akun Anda tidak memiliki akses ke Supervisor System.')
        else:
            messages.error(request, 'Username atau password salah.')

        # ✅ FIXED: Proper URL building
        if next_url:
            login_url = reverse('accounts:login_supervisor')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_supervisor')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_supervisor.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_keuangan(request):
    """Login untuk Admin Keuangan"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if request.user.role in ['keuangan', 'staff_keuangan', 'superadmin']:
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect('keuangan:dashboard')
        else:
            messages.warning(
                request, 'Anda sudah login dengan role yang berbeda.')
            return redirect('accounts:logout')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            allowed_roles = ['keuangan', 'staff_keuangan', 'superadmin']
            if user.role in allowed_roles and user.status == 'active':
                login(request, user)

                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    messages.success(
                        request, f'Selamat datang, {user.full_name}!')
                    return redirect(next_url)

                messages.success(request, f'Selamat datang, {user.full_name}!')
                return redirect('keuangan:dashboard')
            else:
                messages.error(
                    request, 'Akses ditolak. Anda bukan Admin Keuangan atau akun tidak aktif.')
        else:
            messages.error(request, 'Username atau password salah.')

        # ✅ FIXED
        if next_url:
            login_url = reverse('accounts:login_keuangan')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_keuangan')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_keuangan.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_maintenance(request):
    """Login untuk Maintenance Staff"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('maintenance:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            allowed_roles = ['maintenance', 'head_maintenance',
                             'supervisor', 'superadmin', 'ground']
            if user.role in allowed_roles:
                login(request, user)

                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    messages.success(
                        request, f'Selamat datang, {user.full_name}!')
                    return redirect(next_url)

                messages.success(request, f'Selamat datang, {user.full_name}!')
                return redirect('maintenance:dashboard')
            else:
                messages.error(
                    request, 'Akses ditolak. Anda tidak memiliki akses ke Maintenance System.')
        else:
            messages.error(request, 'Username atau password salah.')

        # ✅ FIXED
        if next_url:
            login_url = reverse('accounts:login_maintenance')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_maintenance')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_maintenance.html', context)


@never_cache
@require_http_methods(["GET", "POST"])
def login_editorial(request):
    """Login untuk Editorial Team"""
    next_url = request.GET.get('next') or request.POST.get('next')

    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('editorial:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            allowed_roles = ['chief_editorial',
                             'team_editorial', 'manager', 'superadmin']
            if user.role in allowed_roles or user.is_superuser:
                login(request, user)

                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    messages.success(request, f'Welcome, {user.full_name}!')
                    return redirect(next_url)

                messages.success(request, f'Welcome, {user.full_name}!')
                return redirect('editorial:dashboard')
            else:
                messages.error(
                    request, 'Access denied. You do not have access to Editorial System.')
        else:
            messages.error(request, 'Username or password is incorrect.')

        # ✅ FIXED
        if next_url:
            login_url = reverse('accounts:login_editorial')
            params = urlencode({'next': next_url})
            return redirect(f'{login_url}?{params}')
        return redirect('accounts:login_editorial')

    context = {'next_url': next_url}
    return render(request, 'accounts/login_editorial.html', context)


@never_cache
def logout_view(request):
    """Logout user"""
    logout(request)
    messages.success(request, 'Anda berhasil logout.')
    return redirect('landing:home')
